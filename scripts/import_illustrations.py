"""Populate real public-domain illustrations for Project Gutenberg books in data/fog_library.db.

Usage (from the project root):
    .\\.venv\\Scripts\\python.exe scripts\\import_illustrations.py
    .\\.venv\\Scripts\\python.exe scripts\\import_illustrations.py --only 120,236,164,829
    .\\.venv\\Scripts\\python.exe scripts\\import_illustrations.py --force
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from backend.app.config import DATA_DIR  # noqa: E402
from backend.app.db import db_session, init_db  # noqa: E402
from backend.app.gutenberg_images import UA, extract_gutenberg_html_images, import_illustrations_for_book  # noqa: E402

CACHE_DIR = DATA_DIR / "gutenberg_cache"
MEDIA_DIR = DATA_DIR / "media"


def _extract_gid(book_id: str, source_url: str, cover_url: str) -> int | None:
    for pattern, text in (
        (r"/ebooks/(\d+)", source_url or ""),
        (r"pg(\d+)\.jpg", cover_url or ""),
        (r"book_pg(\d+)", book_id or ""),
    ):
        m = re.search(pattern, text)
        if m:
            return int(m.group(1))
    return None


def _prefetch_html(item: tuple[str, str, int]) -> tuple[str, str, int, bool]:
    book_id, title, gid = item
    html_cache = CACHE_DIR / f"pg{gid}-images.html"
    html_text = ""
    if html_cache.exists() and html_cache.stat().st_size > 1000:
        html_text = html_cache.read_text(encoding="utf-8", errors="replace")
    else:
        with httpx.Client(timeout=httpx.Timeout(18.0, connect=6.0), follow_redirects=True, headers=UA) as client:
            for url in (
                f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}-images.html",
                f"https://www.gutenberg.org/files/{gid}/{gid}-h/{gid}-h.htm",
            ):
                try:
                    r = client.get(url)
                    if r.status_code == 200 and len(r.text) > 1000:
                        html_text = r.text
                        html_cache.parent.mkdir(parents=True, exist_ok=True)
                        html_cache.write_text(html_text, encoding="utf-8")
                        break
                except httpx.HTTPError:
                    continue
    if not html_text:
        return book_id, title, gid, False
    _total, imgs = extract_gutenberg_html_images(html_text)
    return book_id, title, gid, len(imgs) > 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="Comma-separated Gutenberg IDs")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    init_db()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    only = {int(x) for x in args.only.split(",") if x.strip()}

    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, title, source_url, cover_url FROM books ORDER BY title ASC"
        ).fetchall()

    targets: list[tuple[str, str, int]] = []
    for r in rows:
        gid = _extract_gid(r["id"], r["source_url"], r["cover_url"])
        if gid and (not only or gid in only):
            targets.append((r["id"], r["title"], gid))

    t0 = time.time()
    print(f"Scanning {len(targets)} Project Gutenberg books for illustrations...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        scanned = list(pool.map(_prefetch_html, targets))

    illustrated = [(bid, title, gid) for bid, title, gid, has_imgs in scanned if has_imgs]
    print(f"Found {len(illustrated)} HTML editions with non-cover <img> candidates ({time.time() - t0:.1f}s)", flush=True)

    total_saved = 0
    books_updated = 0
    for bid, title, gid in illustrated:
        with db_session() as conn:
            count = import_illustrations_for_book(
                conn,
                book_id=bid,
                gid=gid,
                media_root=MEDIA_DIR,
                cache_dir=CACHE_DIR,
                force=args.force,
            )
        if count > 0:
            books_updated += 1
            total_saved += count
            print(f"  + pg{gid:<5} {bid:<18} {count:3} pictures  ({title[:48]})", flush=True)

    print(f"Finished in {time.time() - t0:.1f}s: {books_updated} books now have {total_saved} chapter pictures.")


if __name__ == "__main__":
    main()
