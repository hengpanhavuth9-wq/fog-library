"""Shared book ingestion pipelines & thread-safe background import jobs with SSE progress."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from . import config
from .auth import utc_now_iso
from .db import db_session
from .gutenberg import parse_metadata, split_gutenberg_book
from .gutenberg_images import import_illustrations_for_book
from .rag.chunker import make_summary, parse_uploaded_book
from .rag.embeddings import embedding_engine
from .seed import index_chapter_chunks

logger = logging.getLogger("fog_library.jobs")

ProgressCallback = Callable[[str, float, str], None]


def _slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:50] or "book"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _notify(cb: ProgressCallback | None, stage: str, percent: float, message: str) -> None:
    if cb is not None:
        cb(stage, round(max(0.0, min(100.0, percent)), 1), message)


def ingest_uploaded_book_bytes(
    conn,
    filename: str,
    raw_bytes: bytes,
    title: str = "",
    author: str = "Uploaded Author",
    genre: str = "Uploaded Book",
    description: str = "",
    media_dir: Path | None = None,
    on_progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Parse, store, chunk, embed, and save illustrations for an uploaded .pdf/.epub/.txt/.md book."""
    _notify(on_progress, "extracting", 10.0, f"Extracting text and pictures from {filename}…")
    default_title = re.sub(r"\.[^.]+$", "", filename or "Uploaded Book")
    parsed_chapters, extracted_images, meta, normalized_text = parse_uploaded_book(
        filename or "book.txt", raw_bytes, fallback_title=title.strip() or default_title
    )
    if not parsed_chapters:
        raise ValueError("No readable text could be extracted from file.")

    clean_title = title.strip() or meta.get("title") or default_title
    clean_author = author.strip()
    if not clean_author or clean_author == "Uploaded Author":
        clean_author = meta.get("author") or "Uploaded Author"
    clean_desc = description.strip() or meta.get("description") or make_summary(parsed_chapters[0].content, max_chars=260)

    _notify(on_progress, "chunking", 28.0, f"Splitting into {len(parsed_chapters)} chapters & indexing chunks…")
    book_id = f"book_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    suggested = [
        f"What happens in Chapter 1 of {clean_title}?",
        f"Summarize the main ideas in {clean_title}.",
    ]
    conn.execute(
        """
        INSERT INTO books (
            id, slug, title, author, subtitle, genre, cover_accent, description,
            is_seed, has_pathway, pathway_json, suggested_questions_json,
            default_bookmark, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, '#4b3b6b', ?, 0, 1, '[]', ?, ?, ?)
        """,
        (
            book_id,
            _slugify(clean_title),
            clean_title,
            clean_author,
            f"Imported from {filename}",
            genre.strip() or "Uploaded Book",
            clean_desc,
            _json_dumps(suggested),
            None,
            now,
        ),
    )

    search_cursor = 0
    chap_records: list[tuple[str, int, int, int]] = []
    total_chunks = 0
    for ch in parsed_chapters:
        chap_id = f"{book_id}_ch{ch.chapter_number}_{uuid.uuid4().hex[:4]}"
        snippet = ch.content[:120].strip()
        pos = normalized_text.find(snippet, search_cursor) if snippet else -1
        if pos < 0:
            pos = search_cursor
        end_pos = pos + len(ch.content)
        search_cursor = min(len(normalized_text), max(search_cursor, end_pos))
        chap_records.append((chap_id, ch.chapter_number, pos, max(pos + 1, end_pos)))

        conn.execute(
            """
            INSERT INTO chapters (
                id, book_id, chapter_number, title, summary, content, word_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (chap_id, book_id, ch.chapter_number, ch.title, ch.summary, ch.content, ch.word_count, now),
        )
        total_chunks += index_chapter_chunks(
            conn,
            book_id=book_id,
            chapter_id=chap_id,
            chapter_number=ch.chapter_number,
            chapter_title=ch.title,
            content=ch.content,
            embed_now=False,
        )

    _notify(on_progress, "images", 44.0, f"Saving {len(extracted_images)} extracted illustrations…" if extracted_images else "Preparing embeddings…")
    saved_images = 0
    if extracted_images and chap_records:
        root_media = media_dir if media_dir is not None else (Path(config.settings.db_path).parent / "media")
        book_media_dir = root_media / book_id
        book_media_dir.mkdir(parents=True, exist_ok=True)
        first_cover_url = ""
        per_chap_sort: dict[str, int] = {}
        for img in extracted_images:
            target = chap_records[-1]
            for rec in chap_records:
                if img.text_offset <= rec[3]:
                    target = rec
                    break
            target_cid, _chnum, c_start, c_end = target
            span = max(1, c_end - c_start)
            placement = min(0.95, max(0.05, round((img.text_offset - c_start) / span, 3)))
            fname = f"p{img.page_number}_i{img.index_on_page}_{uuid.uuid4().hex[:6]}.{img.ext}"
            (book_media_dir / fname).write_bytes(img.data)
            url = f"/media/{book_id}/{fname}"
            if not first_cover_url:
                first_cover_url = url
            sort_idx = per_chap_sort.get(target_cid, 0)
            per_chap_sort[target_cid] = sort_idx + 1
            conn.execute(
                """
                INSERT INTO chapter_images (
                    id, book_id, chapter_id, image_url, caption, page_number, placement_ratio, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"img_{uuid.uuid4().hex[:12]}",
                    book_id,
                    target_cid,
                    url,
                    img.caption,
                    img.page_number,
                    placement,
                    sort_idx,
                    now,
                ),
            )
            saved_images += 1
        if first_cover_url:
            conn.execute("UPDATE books SET cover_url = ? WHERE id = ?", (first_cover_url, book_id))

    def _embed_cb(done: int, total: int) -> None:
        ratio = done / max(1, total)
        _notify(on_progress, "embedding", 50.0 + ratio * 45.0, f"Embedding passages ({done}/{total})…")

    _notify(on_progress, "embedding", 50.0, f"Embedding {total_chunks} passages…")
    embedding_engine.ensure_corpus_embeddings(conn, progress=_embed_cb)
    _notify(on_progress, "done", 100.0, f"Indexed {clean_title} ({len(parsed_chapters)} chapters).")

    return {
        "book_id": book_id,
        "title": clean_title,
        "author": clean_author,
        "chapters_created": len(parsed_chapters),
        "chunks_indexed": total_chunks,
        "images_extracted": saved_images,
    }


def ingest_gutenberg_book(
    gid: int,
    title: str = "",
    author: str = "Project Gutenberg Author",
    genre: str = "Classic Literature",
    covers_dir: Path | None = None,
    media_dir: Path | None = None,
    on_progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Download, parse, store, embed, and fetch cover/illustrations for a Gutenberg book."""
    _notify(on_progress, "downloading", 10.0, f"Downloading Project Gutenberg #{gid}…")
    urls = [
        f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
        f"https://www.gutenberg.org/files/{gid}/{gid}-0.txt",
    ]
    raw_text = ""
    source_url = urls[0]
    with httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0), follow_redirects=True) as client:
        for url in urls:
            try:
                resp = client.get(url)
                if resp.status_code == 200 and len(resp.text) > 200:
                    raw_text = resp.text
                    source_url = url
                    break
            except Exception:
                continue

    if not raw_text:
        raise RuntimeError(
            f"Could not download Project Gutenberg text for ID {gid}. Check your internet connection or ID."
        )

    _notify(on_progress, "chunking", 25.0, "Parsing metadata and splitting chapters…")
    meta = parse_metadata(raw_text)
    clean_title = title.strip() or meta.get("title") or f"Gutenberg Book #{gid}"
    clean_author = author.strip()
    if not clean_author or clean_author == "Project Gutenberg Author":
        clean_author = meta.get("author") or "Project Gutenberg Author"

    parsed_chapters = split_gutenberg_book(raw_text)
    if not parsed_chapters:
        raise ValueError("No chapters could be parsed from Gutenberg text.")

    book_id = f"book_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    desc = make_summary(parsed_chapters[0].content, max_chars=260)
    total_chunks = 0

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO books (
                id, slug, title, author, subtitle, genre, cover_accent, description,
                is_seed, has_pathway, pathway_json, suggested_questions_json,
                default_bookmark, source_url, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, '#3b5998', ?, 0, 1, '[]', ?, ?, ?, ?)
            """,
            (
                book_id,
                _slugify(clean_title),
                clean_title,
                clean_author,
                f"Imported from Project Gutenberg (#{gid})",
                genre.strip() or "Classic Literature",
                desc,
                _json_dumps([
                    f"Summarize Chapter 1 of {clean_title}.",
                    f"Who are the main figures in {clean_title}?",
                ]),
                None,
                source_url,
                now,
            ),
        )
        for ch in parsed_chapters:
            chap_id = f"{book_id}_ch{ch.chapter_number}_{uuid.uuid4().hex[:4]}"
            chap_summary = make_summary(ch.content)
            conn.execute(
                """
                INSERT INTO chapters (
                    id, book_id, chapter_number, title, summary, content, word_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (chap_id, book_id, ch.chapter_number, ch.title, chap_summary, ch.content, ch.word_count, now),
            )
            total_chunks += index_chapter_chunks(
                conn,
                book_id=book_id,
                chapter_id=chap_id,
                chapter_number=ch.chapter_number,
                chapter_title=ch.title,
                content=ch.content,
                embed_now=False,
            )

        def _embed_cb(done: int, total: int) -> None:
            ratio = done / max(1, total)
            _notify(on_progress, "embedding", 40.0 + ratio * 45.0, f"Embedding passages ({done}/{total})…")

        _notify(on_progress, "embedding", 40.0, f"Embedding {total_chunks} passages…")
        embedding_engine.ensure_corpus_embeddings(conn, progress=_embed_cb)

        _notify(on_progress, "images", 88.0, "Fetching book cover and illustrations…")
        target_covers = covers_dir if covers_dir is not None else (Path(config.settings.db_path).parent / "covers")
        target_covers.mkdir(parents=True, exist_ok=True)
        cover_path = target_covers / f"pg{gid}.jpg"
        try:
            if not cover_path.exists():
                with httpx.Client(timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=True) as c_client:
                    cr = c_client.get(f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.medium.jpg")
                    if cr.status_code == 200 and len(cr.content) > 1000 and cr.headers.get("content-type", "").startswith("image"):
                        cover_path.write_bytes(cr.content)
            if cover_path.exists():
                conn.execute("UPDATE books SET cover_url = ? WHERE id = ?", (f"/covers/pg{gid}.jpg", book_id))
        except Exception:
            pass

        images_imported = 0
        try:
            root_media = media_dir if media_dir is not None else (Path(config.settings.db_path).parent / "media")
            cache_dir = Path(config.settings.db_path).parent / "gutenberg_cache"
            images_imported = import_illustrations_for_book(
                conn,
                book_id=book_id,
                gid=gid,
                media_root=root_media,
                cache_dir=cache_dir,
            )
        except Exception:
            images_imported = 0

    _notify(on_progress, "done", 100.0, f"Imported {clean_title} ({len(parsed_chapters)} chapters).")
    return {
        "book_id": book_id,
        "title": clean_title,
        "author": clean_author,
        "chapters_created": len(parsed_chapters),
        "chunks_indexed": total_chunks,
        "images_imported": images_imported,
    }


def _json_dumps(obj: Any) -> str:
    import json

    return json.dumps(obj)


class ImportJobManager:
    """In-memory tracker for background book upload and Gutenberg import jobs."""

    JOB_TTL_SECONDS = 3600

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def _prune_locked(self) -> None:
        cutoff = time.time() - self.JOB_TTL_SECONDS
        stale = [
            jid
            for jid, job in self._jobs.items()
            if job["status"] in ("done", "error") and job["updated_epoch"] < cutoff
        ]
        for jid in stale:
            self._jobs.pop(jid, None)

    def create_job(self, kind: str, user_id: str | None = None) -> str:
        jid = f"job_{uuid.uuid4().hex[:12]}"
        now = time.time()
        with self._lock:
            self._prune_locked()
            self._jobs[jid] = {
                "job_id": jid,
                "kind": kind,
                "user_id": user_id,
                "status": "queued",
                "stage": "queued",
                "percent": 0.0,
                "message": "Queued…",
                "result": None,
                "error": None,
                "created_epoch": now,
                "updated_epoch": now,
            }
        return jid

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        percent: float | None = None,
        message: str | None = None,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            if status is not None:
                job["status"] = status
            if stage is not None:
                job["stage"] = stage
            if percent is not None:
                job["percent"] = round(max(0.0, min(100.0, float(percent))), 1)
            if message is not None:
                job["message"] = message
            if result is not None:
                job["result"] = result
            if error is not None:
                job["error"] = error
            job["updated_epoch"] = time.time()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            return {
                "job_id": job["job_id"],
                "kind": job["kind"],
                "status": job["status"],
                "stage": job["stage"],
                "percent": job["percent"],
                "message": job["message"],
                "result": job["result"],
                "error": job["error"],
            }

    def start_upload_job(
        self,
        *,
        user_id: str | None,
        filename: str,
        raw_bytes: bytes,
        title: str,
        author: str,
        genre: str,
        description: str,
        media_dir: Path,
    ) -> str:
        jid = self.create_job("upload", user_id=user_id)

        def _worker() -> None:
            self.update_job(jid, status="running", stage="extracting", percent=5.0, message="Starting upload…")
            try:
                def _cb(stage: str, pct: float, msg: str) -> None:
                    self.update_job(jid, status="running", stage=stage, percent=pct, message=msg)

                with db_session() as conn:
                    res = ingest_uploaded_book_bytes(
                        conn=conn,
                        filename=filename,
                        raw_bytes=raw_bytes,
                        title=title,
                        author=author,
                        genre=genre,
                        description=description,
                        media_dir=media_dir,
                        on_progress=_cb,
                    )
                self.update_job(
                    jid,
                    status="done",
                    stage="done",
                    percent=100.0,
                    message=f"Added {res['title']} ({res['chapters_created']} chapters).",
                    result=res,
                )
            except Exception as exc:
                logger.warning("Upload job %s failed: %s", jid, exc)
                self.update_job(jid, status="error", stage="error", error=str(exc), message=str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return jid

    def start_gutenberg_job(
        self,
        *,
        user_id: str | None,
        gid: int,
        title: str,
        author: str,
        genre: str,
        covers_dir: Path,
        media_dir: Path,
    ) -> str:
        jid = self.create_job("gutenberg", user_id=user_id)

        def _worker() -> None:
            self.update_job(jid, status="running", stage="downloading", percent=5.0, message=f"Starting Gutenberg #{gid}…")
            try:
                def _cb(stage: str, pct: float, msg: str) -> None:
                    self.update_job(jid, status="running", stage=stage, percent=pct, message=msg)

                res = ingest_gutenberg_book(
                    gid=gid,
                    title=title,
                    author=author,
                    genre=genre,
                    covers_dir=covers_dir,
                    media_dir=media_dir,
                    on_progress=_cb,
                )
                self.update_job(
                    jid,
                    status="done",
                    stage="done",
                    percent=100.0,
                    message=f"Imported {res['title']} ({res['chapters_created']} chapters).",
                    result=res,
                )
            except Exception as exc:
                logger.warning("Gutenberg job %s failed: %s", jid, exc)
                self.update_job(jid, status="error", stage="error", error=str(exc), message=str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return jid


job_manager = ImportJobManager()
