"""Import full-text public-domain books (Project Gutenberg) into The Fog Library.

Idempotent and resumable:
  * texts cached in data/gutenberg_cache/pg<ID>.txt, covers in data/covers/pg<ID>.jpg
  * downloads run concurrently; a book is only rewritten when its parsed text changed
  * chunks + FTS5 are rebuilt per book; embeddings are refit once at the end

Usage (from the project root):
    .\\.venv\\Scripts\\python.exe scripts\\import_books.py            # import everything
    .\\.venv\\Scripts\\python.exe scripts\\import_books.py --only 84,345
    .\\.venv\\Scripts\\python.exe scripts\\import_books.py --dry-run  # parse + stats only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from backend.app.auth import utc_now_iso  # noqa: E402
from backend.app.book_manifest import BOOKS  # noqa: E402
from backend.app.config import DATA_DIR  # noqa: E402
from backend.app.db import db_session, init_db  # noqa: E402
from backend.app.gutenberg import PARSER_VERSION, parse_metadata, split_gutenberg_book  # noqa: E402
from backend.app.rag.embeddings import embedding_engine  # noqa: E402
from backend.app.seed import index_chapter_chunks, seed_database  # noqa: E402

CACHE_DIR = DATA_DIR / "gutenberg_cache"
COVERS_DIR = DATA_DIR / "covers"
UA = {"User-Agent": "FogLibrary/1.0 (personal study project)"}


def _get(client: httpx.Client, url: str) -> httpx.Response | None:
    for attempt in range(3):
        try:
            r = client.get(url)
            if r.status_code == 200:
                return r
            if r.status_code == 404:
                return None
        except httpx.HTTPError:
            pass
        time.sleep(1.5 * (attempt + 1))
    return None


def fetch_book(gid: int) -> tuple[int, str | None, bool]:
    """Download (or reuse cached) text + cover. Returns (gid, text, has_cover)."""
    txt_path = CACHE_DIR / f"pg{gid}.txt"
    cover_path = COVERS_DIR / f"pg{gid}.jpg"
    with httpx.Client(timeout=httpx.Timeout(40.0, connect=10.0), follow_redirects=True, headers=UA) as client:
        if not txt_path.exists() or txt_path.stat().st_size < 5000:
            for url in (
                f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
                f"https://www.gutenberg.org/files/{gid}/{gid}-0.txt",
                f"https://www.gutenberg.org/ebooks/{gid}.txt.utf-8",
            ):
                r = _get(client, url)
                if r is not None and len(r.content) > 5000 and b"*** START OF" in r.content[:20000].upper():
                    txt_path.write_bytes(r.content)
                    break
        if not cover_path.exists() or cover_path.stat().st_size < 1000:
            for url in (
                f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.medium.jpg",
                f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.small.jpg",
            ):
                r = _get(client, url)
                if r is not None and len(r.content) > 1000 and r.headers.get("content-type", "").startswith("image"):
                    cover_path.write_bytes(r.content)
                    break
    text = txt_path.read_text(encoding="utf-8", errors="replace") if txt_path.exists() else None
    return gid, text, cover_path.exists()


def upsert_book(conn, entry, text: str, has_cover: bool) -> tuple[str, int, int, bool]:
    gid, existing_id, genre, description, question = entry
    book_id = existing_id or f"book_pg{gid}"
    chapters = split_gutenberg_book(text)
    meta = parse_metadata(text)
    digest = hashlib.sha256(
        (str(PARSER_VERSION) + json.dumps([(c.title, c.content) for c in chapters])).encode("utf-8")
    ).hexdigest()
    cover_url = f"/covers/pg{gid}.jpg" if has_cover else ""
    source_url = f"https://www.gutenberg.org/ebooks/{gid}"

    row = conn.execute("SELECT source_hash, suggested_questions_json FROM books WHERE id = ?", (book_id,)).fetchone()
    if row and row["source_hash"] == digest:
        conn.execute("UPDATE books SET cover_url = ? WHERE id = ?", (cover_url, book_id))
        return book_id, len(chapters), 0, False

    title = meta.get("title", f"Gutenberg #{gid}").split(" Or, ")[0]
    author = meta.get("author", "Unknown")
    subtitle = f"Full text · Project Gutenberg eBook #{gid} · Public domain"
    now = utc_now_iso()

    old_chapter_count = 0
    if row:
        old_chapter_count = conn.execute("SELECT COUNT(*) FROM chapters WHERE book_id = ?", (book_id,)).fetchone()[0]
        conn.execute("DELETE FROM chunks_fts WHERE book_id = ?", (book_id,))
        conn.execute("DELETE FROM chunks WHERE book_id = ?", (book_id,))
        conn.execute("DELETE FROM chapters WHERE book_id = ?", (book_id,))
        questions = json.loads(row["suggested_questions_json"] or "[]")
        if question not in questions:
            questions = [question] + questions
        updates = dict(
            subtitle=subtitle,
            description=description,
            cover_url=cover_url,
            source_url=source_url,
            source_hash=digest,
            default_bookmark=None,
            pathway_json="[]",
            has_pathway=0,
            suggested_questions_json=json.dumps(questions[:4]),
        )
        if not existing_id:
            updates.update(title=title, author=author, genre=genre)
        sets = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE books SET {sets} WHERE id = ?", (*updates.values(), book_id))
        # keep glossary entries roughly aligned with the new chapter numbering
        if old_chapter_count and chapters:
            ratio = len(chapters) / old_chapter_count
            conn.execute(
                "UPDATE catalog_entries SET unlock_chapter = MAX(1, CAST(unlock_chapter * ? AS INTEGER)) WHERE book_id = ?",
                (ratio, book_id),
            )
    else:
        conn.execute(
            """
            INSERT INTO books (
                id, slug, title, author, subtitle, genre, cover_accent, description,
                is_seed, has_pathway, pathway_json, suggested_questions_json,
                default_bookmark, created_at, cover_url, source_url, source_hash
            ) VALUES (?, ?, ?, ?, ?, ?, '#3b5998', ?, 0, 0, '[]', ?, NULL, ?, ?, ?, ?)
            """,
            (
                book_id, f"pg-{gid}", title, author, subtitle, genre, description,
                json.dumps([question, f"Summarize the first chapter of {title}."]),
                now, cover_url, source_url, digest,
            ),
        )

    total_chunks = 0
    credit = f"\n\n— Source: Project Gutenberg eBook #{gid} ({source_url}). Public domain in the USA."
    for idx, ch in enumerate(chapters):
        content = ch.content + (credit if idx == len(chapters) - 1 else "")
        chap_id = f"{book_id}_ch{ch.chapter_number}"
        summary = " ".join(content.split()[:45]) + "…"
        conn.execute(
            "INSERT INTO chapters (id, book_id, chapter_number, title, summary, content, word_count, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (chap_id, book_id, ch.chapter_number, ch.title, summary, content, ch.word_count, now),
        )
        total_chunks += index_chapter_chunks(
            conn, book_id=book_id, chapter_id=chap_id, chapter_number=ch.chapter_number,
            chapter_title=ch.title, content=content, embed_now=False,
        )
    return book_id, len(chapters), total_chunks, True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma-separated Gutenberg IDs")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-embed", action="store_true")
    args = ap.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    only = {int(x) for x in args.only.split(",") if x.strip()}
    entries = [b for b in BOOKS if not only or b[0] in only]

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        fetched = {gid: (text, cover) for gid, text, cover in pool.map(lambda e: fetch_book(e[0]), entries)}
    print(f"Downloaded/cached {sum(1 for t, _ in fetched.values() if t)}/{len(entries)} texts, "
          f"{sum(1 for _, c in fetched.values() if c)} covers in {time.time() - t0:.1f}s", flush=True)

    if args.dry_run:
        for e in entries:
            text = fetched[e[0]][0]
            chs = split_gutenberg_book(text) if text else []
            print(f"  {e[0]:>6} {len(chs):3} ch {sum(c.word_count for c in chs):7} words  {parse_metadata(text or '').get('title', '?')[:60]}")
        return

    init_db()
    changed_any = False
    failed = []
    with db_session() as conn:
        seed_database(conn)
    for e in entries:
        text, cover = fetched[e[0]]
        if not text:
            failed.append(e[0])
            print(f"  FAILED download {e[0]}", flush=True)
            continue
        with db_session() as conn:
            bid, nch, nchunks, changed = upsert_book(conn, e, text, cover)
        changed_any |= changed
        print(f"  {'imported' if changed else 'unchanged'} {bid:<20} {nch:3} chapters {nchunks:6} chunks", flush=True)

    with db_session() as conn:
        # covers for the non-public-domain seed books stay as generated fallbacks
        conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
        if not args.skip_embed:
            t1 = time.time()
            embedding_engine.ensure_corpus_embeddings(
                conn,
                force_reembed=changed_any,
                progress=lambda done, total: print(f"  embedded {done}/{total}", flush=True),
            )
            print(f"Embeddings ready ({embedding_engine.model_name}) in {time.time() - t1:.1f}s", flush=True)
        stats = {k: conn.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in ("books", "chapters", "chunks")}
    print(f"Done in {time.time() - t0:.1f}s: {stats}; failed: {failed or 'none'}")


if __name__ == "__main__":
    main()
