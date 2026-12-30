"""FastAPI backend for The Fog Library — Spoiler-Safe Hybrid-RAG Searchable AI Library."""

from __future__ import annotations

import asyncio
import json
import math
import mimetypes
import re
import shutil
import sqlite3
import time
import uuid

# Windows Python omits .webp by default, which causes Starlette to emit octet-stream
mimetypes.add_type("image/webp", ".webp")
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import httpx
from pydantic import BaseModel, Field

from . import config
from .auth import (
    create_guest_session,
    extract_bearer_token,
    login_user,
    prune_expired_sessions,
    register_user,
    resolve_user_from_token,
    utc_now_iso,
)
from .config import settings, FRONTEND_DIR, DATA_DIR
from .db import db_session, init_db
from .gutenberg import parse_metadata, split_gutenberg_book
from .gutenberg_images import import_illustrations_for_book
from .jobs import ingest_uploaded_book_bytes, job_manager
from .rag.chatbot import _extract_books_from_text, classify_user_intent, prepare_chat_turn, stream_chat_turn
from .rag.chunker import detect_image_ext, make_summary
from .rag.embeddings import embedding_engine
from .rag.eval_bench import run_rag_benchmark
from .rag.generator import detect_ollama, generate_answer, stream_answer
from .rag.recap import generate_book_recap, prepare_recap_context
from .rag.retriever import get_user_progress_map, search_library
from .seed import index_chapter_chunks, seed_database

MAX_BOOK_UPLOAD_BYTES = 50 * 1024 * 1024
ALLOWED_BOOK_EXTENSIONS = (".pdf", ".epub", ".txt", ".md", ".markdown")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with db_session() as conn:
        prune_expired_sessions(conn)
        seed_database(conn)
        embedding_engine.ensure_corpus_embeddings(conn)
    yield


app = FastAPI(
    title="The Fog Library",
    description="Spoiler-safe Hybrid-RAG Searchable AI Library",
    version="0.1.0",
    lifespan=lifespan,
)


def get_db():
    with db_session() as conn:
        yield conn


def get_optional_user(
    conn: sqlite3.Connection = Depends(get_db),
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict | None:
    token = extract_bearer_token(x_session_token, authorization)
    return resolve_user_from_token(conn, token)


def get_required_user(
    conn: sqlite3.Connection = Depends(get_db),
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict:
    token = extract_bearer_token(x_session_token, authorization)
    user = resolve_user_from_token(conn, token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


# --- Pydantic Schemas ---

class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class ChapterInput(BaseModel):
    chapter_number: int | None = None
    title: str = Field(..., min_length=1, max_length=140)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1)


class CreateBookRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    author: str = Field(default="Unknown Author", max_length=120)
    subtitle: str = Field(default="", max_length=180)
    genre: str = Field(default="User Library", max_length=80)
    cover_accent: str = Field(default="#8c1f33", max_length=20)
    description: str = Field(default="", max_length=1000)
    chapters: list[ChapterInput] = Field(default_factory=list)


class ProgressUpdateRequest(BaseModel):
    current_chapter: int = Field(..., ge=0)
    spoiler_shield_enabled: bool = True


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    book_id: str | None = None
    chapter_id: str | None = None
    language: str = Field(default="English")
    mode: str = Field(default="hybrid")
    respect_spoilers: bool = True
    top_k: int = Field(default=6, ge=1, le=12)
    provider: str = Field(default="auto")
    ollama_model: str | None = None
    ollama_base_url: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New chat", max_length=140)
    book_id: str | None = None
    chapter_id: str | None = None


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=3000)
    book_id: str | None = None
    chapter_id: str | None = None
    language: str = Field(default="English")
    mode: str = Field(default="hybrid")
    top_k: int = Field(default=6, ge=1, le=12)
    provider: str = Field(default="auto")
    ollama_model: str | None = None
    ollama_base_url: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None


class GutenbergImportRequest(BaseModel):
    gutenberg_id: int = Field(..., ge=1, le=200000)
    title: str = Field(default="", max_length=180)
    author: str = Field(default="Project Gutenberg Author", max_length=120)
    genre: str = Field(default="Classic Literature", max_length=80)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:64] or "book") + "-" + uuid.uuid4().hex[:6]


def _scope_label(conn: sqlite3.Connection, book_id: str | None, chapter_id: str | None) -> str:
    if chapter_id:
        row = conn.execute(
            """
            SELECT b.title AS book_title, c.chapter_number, c.title AS chapter_title
            FROM chapters c JOIN books b ON b.id = c.book_id
            WHERE c.id = ?
            """,
            (chapter_id,),
        ).fetchone()
        if row:
            return f"{row['book_title']} — Ch. {row['chapter_number']}: {row['chapter_title']}"
    if book_id:
        row = conn.execute("SELECT title FROM books WHERE id = ?", (book_id,)).fetchone()
        if row:
            return row["title"]
    return "Entire Library"


def _get_media_dir() -> Path:
    media_dir = Path(config.settings.db_path).parent / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    return media_dir


def _serialize_book_list(conn: sqlite3.Connection, user_id: str | None) -> list[dict]:
    progress_map = get_user_progress_map(conn, user_id)
    rows = conn.execute(
        """
        SELECT b.*,
               COUNT(DISTINCT c.id) AS chapter_count,
               COALESCE(SUM(c.word_count), 0) AS word_count,
               (SELECT COUNT(*) FROM chunks ch WHERE ch.book_id = b.id) AS chunk_count,
               (SELECT COUNT(*) FROM chapter_images ci WHERE ci.book_id = b.id) AS image_count
        FROM books b
        LEFT JOIN chapters c ON c.book_id = b.id
        GROUP BY b.id
        ORDER BY b.is_seed DESC, b.created_at ASC
        """
    ).fetchall()
    out = []
    for r in rows:
        chap_count = int(r["chapter_count"])
        cur_chap, shield_on = progress_map.get(r["id"], (0, False))
        out.append(
            {
                "id": r["id"],
                "slug": r["slug"],
                "title": r["title"],
                "author": r["author"],
                "subtitle": r["subtitle"],
                "genre": r["genre"],
                "cover_accent": r["cover_accent"],
                "cover_url": r["cover_url"] or "",
                "description": r["description"],
                "is_seed": bool(r["is_seed"]),
                "has_pathway": bool(r["has_pathway"]),
                "chapter_count": chap_count,
                "chunk_count": int(r["chunk_count"]),
                "image_count": int(r["image_count"]),
                "word_count": int(r["word_count"]),
                "current_chapter": min(cur_chap, chap_count),
                "spoiler_shield_enabled": shield_on,
                "suggested_questions": json.loads(r["suggested_questions_json"] or "[]"),
                "created_at": r["created_at"],
            }
        )
    return out


# --- Health & Settings ---

@app.get("/api/health")
def health(conn: sqlite3.Connection = Depends(get_db)):
    book_count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    chap_count = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
    chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    return {
        "status": "ok",
        "books": book_count,
        "chapters": chap_count,
        "chunks": chunk_count,
        "embedding_model": embedding_engine.model_name,
        "embedding_backend": embedding_engine.backend_kind,
        "embedding_dim": embedding_engine.dimension,
    }


@app.get("/api/settings/providers")
async def providers(ollama_base_url: str | None = Query(default=None)):
    ollama = await detect_ollama(ollama_base_url)
    return {
        "ollama": ollama,
        "gemini_env_configured": bool(settings.gemini_api_key),
        "openai_env_configured": bool(settings.openai_api_key),
        "embedding_model": embedding_engine.model_name,
        "embedding_backend": embedding_engine.backend_kind,
        "embedding_dim": embedding_engine.dimension,
    }


# --- Auth Endpoints ---

@app.post("/api/auth/register")
def api_register(payload: RegisterRequest, conn: sqlite3.Connection = Depends(get_db)):
    return register_user(conn, payload.name, payload.email, payload.password)


@app.post("/api/auth/login")
def api_login(payload: LoginRequest, conn: sqlite3.Connection = Depends(get_db)):
    return login_user(conn, payload.email, payload.password)


@app.post("/api/auth/guest")
def api_guest(conn: sqlite3.Connection = Depends(get_db)):
    return create_guest_session(conn)


@app.post("/api/auth/logout")
def api_logout(
    conn: sqlite3.Connection = Depends(get_db),
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(x_session_token, authorization)
    if token:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"ok": True}


@app.get("/api/auth/me")
def api_me(user: dict = Depends(get_required_user)):
    return {"user": user}


# --- Book & Chapter CRUD + Ingestion ---

@app.get("/api/books")
def list_books(
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    return {"books": _serialize_book_list(conn, user["id"] if user else None)}


@app.get("/api/books/{book_id}")
def get_book(
    book_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Book not found.")

    progress_map = get_user_progress_map(conn, user["id"] if user else None)
    chapters = conn.execute(
        """
        SELECT c.id, c.book_id, c.chapter_number, c.title, c.summary, c.word_count, c.created_at,
               (SELECT COUNT(*) FROM chunks ch WHERE ch.chapter_id = c.id) AS chunk_count,
               (SELECT COUNT(*) FROM chapter_images ci WHERE ci.chapter_id = c.id) AS image_count
        FROM chapters c
        WHERE c.book_id = ?
        ORDER BY c.chapter_number ASC
        """,
        (book_id,),
    ).fetchall()

    cur_chap, shield_on = progress_map.get(book_id, (0, False))
    cur_chap = min(cur_chap, len(chapters)) if chapters else 0

    catalog_rows = conn.execute(
        """
        SELECT id, code, book_id, unlock_chapter, entry_type, title, description, keywords
        FROM catalog_entries
        WHERE book_id = ?
        ORDER BY unlock_chapter ASC, code ASC
        """,
        (book_id,),
    ).fetchall()

    catalog = []
    for c in catalog_rows:
        unlocked = (not shield_on) or (c["unlock_chapter"] <= cur_chap)
        catalog.append(
            {
                "id": c["id"],
                "code": c["code"],
                "unlock_chapter": c["unlock_chapter"],
                "unlocked": unlocked,
                "entry_type": c["entry_type"] if unlocked else "LOCKED",
                "title": c["title"] if unlocked else None,
                "description": c["description"] if unlocked else None,
            }
        )

    pathway = json.loads(row["pathway_json"] or "[]")
    if not pathway and chapters:
        pathway = [
            {
                "rank": f"Ch. {ch['chapter_number']}",
                "name": ch["title"],
                "unlock_chapter": ch["chapter_number"],
                "note": ch["summary"],
            }
            for ch in chapters
        ]

    return {
        "book": {
            "id": row["id"],
            "slug": row["slug"],
            "title": row["title"],
            "author": row["author"],
            "subtitle": row["subtitle"],
            "genre": row["genre"],
            "cover_accent": row["cover_accent"],
            "cover_url": row["cover_url"] or "",
            "description": row["description"],
            "is_seed": bool(row["is_seed"]),
            "has_pathway": bool(row["has_pathway"]) or bool(pathway),
            "pathway": pathway,
            "suggested_questions": json.loads(row["suggested_questions_json"] or "[]"),
            "current_chapter": cur_chap,
            "spoiler_shield_enabled": shield_on,
            "chapter_count": len(chapters),
            "image_count": sum(int(ch["image_count"]) for ch in chapters),
        },
        "chapters": [
            {
                "id": ch["id"],
                "book_id": ch["book_id"],
                "chapter_number": ch["chapter_number"],
                "title": ch["title"],
                "summary": ch["summary"] if (not shield_on or ch["chapter_number"] <= cur_chap) else "Locked behind your reading bookmark.",
                "word_count": ch["word_count"],
                "chunk_count": ch["chunk_count"],
                "image_count": int(ch["image_count"]) if (not shield_on or ch["chapter_number"] <= cur_chap) else 0,
                "unlocked": (not shield_on) or (ch["chapter_number"] <= cur_chap),
            }
            for ch in chapters
        ],
        "catalog": catalog,
    }


@app.post("/api/books", status_code=201)
def create_book(
    payload: CreateBookRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    book_id = f"book_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    suggested = [
        f"What are the main themes in {payload.title}?",
        f"Summarize the opening chapter of {payload.title}.",
    ]
    conn.execute(
        """
        INSERT INTO books (
            id, slug, title, author, subtitle, genre, cover_accent, description,
            is_seed, has_pathway, pathway_json, suggested_questions_json,
            default_bookmark, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1, '[]', ?, ?, ?)
        """,
        (
            book_id,
            _slugify(payload.title),
            payload.title.strip(),
            payload.author.strip() or "Unknown Author",
            payload.subtitle.strip(),
            payload.genre.strip() or "User Library",
            payload.cover_accent.strip() or "#8c1f33",
            payload.description.strip(),
            json.dumps(suggested),
            None,
            now,
        ),
    )

    total_chunks = 0
    for idx, ch in enumerate(payload.chapters, start=1):
        chap_num = ch.chapter_number if ch.chapter_number is not None else idx
        chap_id = f"{book_id}_ch{chap_num}_{uuid.uuid4().hex[:4]}"
        summary = ch.summary.strip() or make_summary(ch.content)
        words = len(ch.content.split())
        conn.execute(
            """
            INSERT INTO chapters (
                id, book_id, chapter_number, title, summary, content, word_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (chap_id, book_id, chap_num, ch.title.strip(), summary, ch.content.strip(), words, now),
        )
        total_chunks += index_chapter_chunks(
            conn,
            book_id=book_id,
            chapter_id=chap_id,
            chapter_number=chap_num,
            chapter_title=ch.title.strip(),
            content=ch.content.strip(),
            embed_now=False,
        )

    embedding_engine.ensure_corpus_embeddings(conn)

    return {
        "book_id": book_id,
        "title": payload.title.strip(),
        "chapters_created": len(payload.chapters),
        "chunks_indexed": total_chunks,
    }


@app.post("/api/books/upload", status_code=201)
async def upload_book(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    author: str = Form(default="Uploaded Author"),
    genre: str = Form(default="Uploaded Book"),
    description: str = Form(default=""),
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > MAX_BOOK_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds the 50 MB limit.")
    try:
        return ingest_uploaded_book_bytes(
            conn=conn,
            filename=file.filename or "book.txt",
            raw_bytes=raw_bytes,
            title=title,
            author=author,
            genre=genre,
            description=description,
            media_dir=_get_media_dir(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read uploaded file: {exc}") from exc


@app.delete("/api/books/{book_id}")
def delete_book(book_id: str, conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT id, title FROM books WHERE id = ?", (book_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Book not found.")
    conn.execute("DELETE FROM chunks_fts WHERE book_id = ?", (book_id,))
    conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
    shutil.rmtree(_get_media_dir() / book_id, ignore_errors=True)
    embedding_engine.invalidate_cache()
    return {"deleted": True, "book_id": book_id}


@app.get("/api/books/{book_id}/chapters")
def list_chapters(
    book_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    book = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    progress_map = get_user_progress_map(conn, user["id"] if user else None)
    rows = conn.execute(
        """
        SELECT id, book_id, chapter_number, title, summary, word_count, created_at
        FROM chapters WHERE book_id = ? ORDER BY chapter_number ASC
        """,
        (book_id,),
    ).fetchall()
    cur_chap, shield_on = progress_map.get(book_id, (0, False))
    chapters_out = []
    for r in rows:
        unlocked = (not shield_on) or (r["chapter_number"] <= cur_chap)
        chapters_out.append(
            {
                "id": r["id"],
                "book_id": r["book_id"],
                "chapter_number": r["chapter_number"],
                "title": r["title"],
                "summary": r["summary"] if unlocked else "Locked behind your reading bookmark.",
                "word_count": r["word_count"],
                "unlocked": unlocked,
            }
        )
    return {"chapters": chapters_out}


@app.get("/api/books/{book_id}/chapters/{chapter_id}")
def get_chapter(
    book_id: str,
    chapter_id: str,
    peek: bool = Query(default=False),
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    row = conn.execute(
        """
        SELECT c.*, b.title AS book_title, b.author AS book_author, b.cover_url AS book_cover_url
        FROM chapters c JOIN books b ON b.id = c.book_id
        WHERE c.book_id = ? AND c.id = ?
        """,
        (book_id, chapter_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Chapter not found.")

    progress_map = get_user_progress_map(conn, user["id"] if user else None)
    cur_chap, shield_on = progress_map.get(book_id, (0, False))
    locked = shield_on and (row["chapter_number"] > cur_chap)

    siblings = conn.execute(
        "SELECT id, chapter_number, title FROM chapters WHERE book_id = ? ORDER BY chapter_number ASC",
        (book_id,),
    ).fetchall()
    prev_chap = None
    next_chap = None
    for idx, s in enumerate(siblings):
        if s["id"] == chapter_id:
            if idx > 0:
                prev_chap = {"id": siblings[idx - 1]["id"], "chapter_number": siblings[idx - 1]["chapter_number"], "title": siblings[idx - 1]["title"]}
            if idx + 1 < len(siblings):
                next_chap = {"id": siblings[idx + 1]["id"], "chapter_number": siblings[idx + 1]["chapter_number"], "title": siblings[idx + 1]["title"]}
            break

    can_read = (not locked) or peek
    if user and can_read and not (locked and peek):
        now = utc_now_iso()
        advanced_chap = max(cur_chap, int(row["chapter_number"]))
        conn.execute(
            """
            INSERT INTO reading_progress (
                user_id, book_id, current_chapter, spoiler_shield_enabled,
                last_chapter_id, last_read_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, book_id) DO UPDATE SET
                current_chapter = MAX(reading_progress.current_chapter, excluded.current_chapter),
                last_chapter_id = excluded.last_chapter_id,
                last_read_at = excluded.last_read_at,
                updated_at = excluded.updated_at
            """,
            (user["id"], book_id, advanced_chap, 1 if shield_on else 0, chapter_id, now, now),
        )
        cur_chap = advanced_chap

    chapter_images: list[dict] = []
    if can_read:
        img_rows = conn.execute(
            """
            SELECT id, image_url, caption, page_number, placement_ratio, sort_order
            FROM chapter_images
            WHERE book_id = ? AND chapter_id = ?
            ORDER BY placement_ratio ASC, sort_order ASC, created_at ASC
            """,
            (book_id, chapter_id),
        ).fetchall()
        chapter_images = [
            {
                "id": ir["id"],
                "image_url": ir["image_url"],
                "caption": ir["caption"],
                "page_number": ir["page_number"],
                "placement_ratio": float(ir["placement_ratio"]),
            }
            for ir in img_rows
        ]

    return {
        "chapter": {
            "id": row["id"],
            "book_id": row["book_id"],
            "book_title": row["book_title"],
            "book_author": row["book_author"],
            "book_cover_url": row["book_cover_url"] or "",
            "chapter_number": row["chapter_number"],
            "title": row["title"],
            "summary": row["summary"] if can_read else "",
            "content": row["content"] if can_read else "",
            "images": chapter_images,
            "word_count": row["word_count"],
            "locked": locked,
            "peeking": locked and peek,
            "current_bookmark": cur_chap,
            "prev_chapter": prev_chap,
            "next_chapter": next_chap,
        }
    }


@app.post("/api/books/{book_id}/chapters", status_code=201)
def add_chapter(
    book_id: str,
    payload: ChapterInput,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    book = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    max_row = conn.execute(
        "SELECT COALESCE(MAX(chapter_number), 0) AS mx FROM chapters WHERE book_id = ?",
        (book_id,),
    ).fetchone()
    chap_num = payload.chapter_number if payload.chapter_number is not None else int(max_row["mx"]) + 1
    dup = conn.execute(
        "SELECT id FROM chapters WHERE book_id = ? AND chapter_number = ?",
        (book_id, chap_num),
    ).fetchone()
    if dup:
        raise HTTPException(status_code=409, detail=f"Chapter {chap_num} already exists in this book.")

    chap_id = f"{book_id}_ch{chap_num}_{uuid.uuid4().hex[:4]}"
    now = utc_now_iso()
    summary = payload.summary.strip() or make_summary(payload.content)
    words = len(payload.content.split())
    conn.execute(
        """
        INSERT INTO chapters (
            id, book_id, chapter_number, title, summary, content, word_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (chap_id, book_id, chap_num, payload.title.strip(), summary, payload.content.strip(), words, now),
    )
    chunks_count = index_chapter_chunks(
        conn,
        book_id=book_id,
        chapter_id=chap_id,
        chapter_number=chap_num,
        chapter_title=payload.title.strip(),
        content=payload.content.strip(),
        embed_now=False,
    )
    embedding_engine.ensure_corpus_embeddings(conn)

    if user:
        prog = conn.execute(
            "SELECT current_chapter FROM reading_progress WHERE user_id = ? AND book_id = ?",
            (user["id"], book_id),
        ).fetchone()
        if prog and prog["current_chapter"] == int(max_row["mx"]):
            conn.execute(
                "UPDATE reading_progress SET current_chapter = ?, updated_at = ? WHERE user_id = ? AND book_id = ?",
                (chap_num, now, user["id"], book_id),
            )

    return {
        "chapter_id": chap_id,
        "book_id": book_id,
        "chapter_number": chap_num,
        "title": payload.title.strip(),
        "chunks_indexed": chunks_count,
    }


@app.delete("/api/books/{book_id}/chapters/{chapter_id}")
def delete_chapter(book_id: str, chapter_id: str, conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute(
        "SELECT id FROM chapters WHERE id = ? AND book_id = ?",
        (chapter_id, book_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Chapter not found.")
    img_rows = conn.execute(
        "SELECT image_url FROM chapter_images WHERE book_id = ? AND chapter_id = ?",
        (book_id, chapter_id),
    ).fetchall()
    conn.execute("DELETE FROM chunks_fts WHERE chapter_id = ?", (chapter_id,))
    conn.execute("DELETE FROM chapters WHERE id = ?", (chapter_id,))
    media_root = _get_media_dir().resolve()
    for ir in img_rows:
        rel = str(ir["image_url"] or "")
        if rel.startswith("/media/"):
            candidate = (media_root / rel[len("/media/") :]).resolve()
            if candidate.is_relative_to(media_root) and candidate.is_file():
                candidate.unlink(missing_ok=True)
    embedding_engine.invalidate_cache()
    return {"deleted": True, "chapter_id": chapter_id}


@app.post("/api/books/{book_id}/chapters/{chapter_id}/images", status_code=201)
async def upload_chapter_image(
    book_id: str,
    chapter_id: str,
    file: UploadFile = File(...),
    caption: str = Form(default=""),
    placement_ratio: float = Form(default=1.0),
    conn: sqlite3.Connection = Depends(get_db),
    _user: dict | None = Depends(get_optional_user),
):
    ch_row = conn.execute(
        "SELECT id FROM chapters WHERE id = ? AND book_id = ?",
        (chapter_id, book_id),
    ).fetchone()
    if not ch_row:
        raise HTTPException(status_code=404, detail="Chapter not found.")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 10 MB limit.")

    ext = detect_image_ext(raw_bytes)
    if not ext:
        raise HTTPException(status_code=400, detail="Unsupported image format. Upload PNG, JPG, GIF, or WebP.")

    book_media_dir = _get_media_dir() / book_id
    book_media_dir.mkdir(parents=True, exist_ok=True)
    img_id = f"img_{uuid.uuid4().hex[:12]}"
    fname = f"{img_id}.{ext}"
    (book_media_dir / fname).write_bytes(raw_bytes)
    image_url = f"/media/{book_id}/{fname}"
    raw_ratio = float(placement_ratio)
    clamped_ratio = 1.0 if not math.isfinite(raw_ratio) else max(0.0, min(1.0, raw_ratio))
    max_sort = conn.execute(
        "SELECT COALESCE(MAX(sort_order), -1) FROM chapter_images WHERE chapter_id = ?",
        (chapter_id,),
    ).fetchone()[0]
    now = utc_now_iso()
    clean_cap = caption.strip()[:240]

    conn.execute(
        """
        INSERT INTO chapter_images (
            id, book_id, chapter_id, image_url, caption, page_number, placement_ratio, sort_order, created_at
        ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?)
        """,
        (img_id, book_id, chapter_id, image_url, clean_cap, clamped_ratio, int(max_sort) + 1, now),
    )
    book_row = conn.execute("SELECT cover_url FROM books WHERE id = ?", (book_id,)).fetchone()
    if book_row and not (book_row["cover_url"] or "").strip():
        conn.execute("UPDATE books SET cover_url = ? WHERE id = ?", (image_url, book_id))

    return {
        "image": {
            "id": img_id,
            "image_url": image_url,
            "caption": clean_cap,
            "page_number": None,
            "placement_ratio": clamped_ratio,
        }
    }


@app.delete("/api/books/{book_id}/chapters/{chapter_id}/images/{image_id}")
def delete_chapter_image(
    book_id: str,
    chapter_id: str,
    image_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    _user: dict | None = Depends(get_optional_user),
):
    row = conn.execute(
        "SELECT id, image_url FROM chapter_images WHERE id = ? AND book_id = ? AND chapter_id = ?",
        (image_id, book_id, chapter_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Chapter image not found.")
    conn.execute("DELETE FROM chapter_images WHERE id = ?", (image_id,))

    rel = str(row["image_url"] or "")
    if rel.startswith("/media/"):
        media_root = _get_media_dir().resolve()
        candidate = (media_root / rel[len("/media/") :]).resolve()
        if candidate.is_relative_to(media_root) and candidate.is_file():
            candidate.unlink(missing_ok=True)
    return {"deleted": True, "image_id": image_id}


# --- Reading Progress (Spoiler Shield) ---

@app.put("/api/books/{book_id}/progress")
def update_progress(
    book_id: str,
    payload: ProgressUpdateRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    book = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    max_chap = conn.execute(
        "SELECT COALESCE(MAX(chapter_number), 0) FROM chapters WHERE book_id = ?",
        (book_id,),
    ).fetchone()[0]
    clamped = max(0, min(int(payload.current_chapter), int(max_chap)))
    chap_row = conn.execute(
        "SELECT id FROM chapters WHERE book_id = ? AND chapter_number = ?",
        (book_id, clamped),
    ).fetchone()
    last_chap_id = chap_row["id"] if chap_row else None
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reading_progress (
            user_id, book_id, current_chapter, spoiler_shield_enabled,
            last_chapter_id, last_read_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, book_id) DO UPDATE SET
            current_chapter = excluded.current_chapter,
            spoiler_shield_enabled = excluded.spoiler_shield_enabled,
            last_chapter_id = COALESCE(excluded.last_chapter_id, reading_progress.last_chapter_id),
            last_read_at = excluded.last_read_at,
            updated_at = excluded.updated_at
        """,
        (
            user["id"],
            book_id,
            clamped,
            1 if payload.spoiler_shield_enabled else 0,
            last_chap_id,
            now,
            now,
        ),
    )
    return {
        "book_id": book_id,
        "current_chapter": clamped,
        "spoiler_shield_enabled": payload.spoiler_shield_enabled,
        "last_chapter_id": last_chap_id,
    }


@app.get("/api/reading/recent")
def recent_reading(
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    uid = user["id"] if user else None
    progress_map = get_user_progress_map(conn, uid)
    prog_rows = {}
    if uid:
        for pr in conn.execute(
            "SELECT book_id, last_chapter_id, last_read_at FROM reading_progress WHERE user_id = ?",
            (uid,),
        ).fetchall():
            prog_rows[pr["book_id"]] = (pr["last_chapter_id"], pr["last_read_at"])

    books = conn.execute(
        """
        SELECT b.id, b.title, b.author, b.genre, b.cover_accent, b.cover_url, b.is_seed, b.created_at,
               COUNT(c.id) AS chapter_count
        FROM books b
        LEFT JOIN chapters c ON c.book_id = b.id
        GROUP BY b.id
        """
    ).fetchall()

    # Batch-fetch first chapter for every book (1 query instead of N)
    first_chapters: dict[str, sqlite3.Row] = {}
    for cr in conn.execute(
        """
        SELECT c.book_id, c.id, c.chapter_number, c.title
        FROM chapters c
        INNER JOIN (
            SELECT book_id, MIN(chapter_number) AS min_ch
            FROM chapters
            GROUP BY book_id
        ) m ON c.book_id = m.book_id AND c.chapter_number = m.min_ch
        """
    ).fetchall():
        first_chapters[cr["book_id"]] = cr

    # Batch-fetch last-read chapters (1 query instead of N)
    last_chap_ids = list({cid for cid, _ in prog_rows.values() if cid})
    last_chapters_by_id: dict[str, sqlite3.Row] = {}
    for s0 in range(0, len(last_chap_ids), 400):
        part = last_chap_ids[s0 : s0 + 400]
        marks = ",".join("?" * len(part))
        for cr in conn.execute(
            f"SELECT id, book_id, chapter_number, title FROM chapters WHERE id IN ({marks})",
            part,
        ).fetchall():
            last_chapters_by_id[cr["id"]] = cr

    items = []
    for b in books:
        bid = b["id"]
        chap_count = int(b["chapter_count"])
        cur_chap, shield_on = progress_map.get(bid, (0, False))
        cur_chap = min(cur_chap, chap_count)
        last_cid, last_at = prog_rows.get(bid, (None, None))

        target_chap = last_chapters_by_id.get(last_cid) if last_cid else None
        if target_chap is not None and target_chap["book_id"] != bid:
            target_chap = None
        if target_chap is None:
            # Unread books always start at Chapter 1
            target_chap = first_chapters.get(bid)

        items.append(
            {
                "book_id": bid,
                "title": b["title"],
                "author": b["author"],
                "genre": b["genre"],
                "cover_accent": b["cover_accent"],
                "cover_url": b["cover_url"] or "",
                "current_chapter": cur_chap,
                "chapter_count": chap_count,
                "spoiler_shield_enabled": shield_on,
                "last_chapter_id": target_chap["id"] if target_chap else None,
                "last_chapter_number": target_chap["chapter_number"] if target_chap else 1,
                "last_chapter_title": target_chap["title"] if target_chap else "",
                "last_read_at": last_at,
            }
        )

    items.sort(
        key=lambda x: (1 if x["last_read_at"] else 0, x["last_read_at"] or "", x["title"]),
        reverse=True,
    )
    return {"recent": items}


@app.post("/api/books/import-gutenberg", status_code=201)
async def import_gutenberg(
    payload: GutenbergImportRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    gid = payload.gutenberg_id
    urls = [
        f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
        f"https://www.gutenberg.org/files/{gid}/{gid}-0.txt",
    ]
    raw_text = ""
    source_url = urls[0]
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=True) as client:
        for url in urls:
            try:
                resp = await client.get(url)
                if resp.status_code == 200 and len(resp.text) > 200:
                    raw_text = resp.text
                    source_url = url
                    break
            except Exception:
                continue

    if not raw_text:
        raise HTTPException(
            status_code=502,
            detail=f"Could not download Project Gutenberg text for ID {gid}. Check your internet connection or ID.",
        )

    meta = parse_metadata(raw_text)
    clean_title = payload.title.strip() or meta.get("title") or f"Gutenberg Book #{gid}"
    clean_author = payload.author.strip()
    if clean_author == "Project Gutenberg Author":
        clean_author = meta.get("author") or clean_author

    parsed_chapters = await asyncio.to_thread(split_gutenberg_book, raw_text)
    if not parsed_chapters:
        raise HTTPException(status_code=400, detail="No chapters could be parsed from Gutenberg text.")

    book_id = f"book_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    desc = make_summary(parsed_chapters[0].content, max_chars=260)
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
            payload.genre.strip() or "Classic Literature",
            desc,
            json.dumps([f"Summarize Chapter 1 of {clean_title}.", f"Who are the main figures in {clean_title}?"]),
            None,
            source_url,
            now,
        ),
    )

    total_chunks = 0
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

    embedding_engine.ensure_corpus_embeddings(conn)

    # Best-effort async fetch cover + real illustrations for newly imported Gutenberg editions
    cover_path = COVERS_DIR / f"pg{gid}.jpg"
    try:
        if not cover_path.exists():
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=True) as c_client:
                cr = await c_client.get(f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.medium.jpg")
                if cr.status_code == 200 and len(cr.content) > 1000 and cr.headers.get("content-type", "").startswith("image"):
                    cover_path.write_bytes(cr.content)
        if cover_path.exists():
            conn.execute("UPDATE books SET cover_url = ? WHERE id = ?", (f"/covers/pg{gid}.jpg", book_id))
    except Exception:
        pass

    images_imported = 0
    try:
        conn.commit()
        cache_dir = Path(config.settings.db_path).parent / "gutenberg_cache"
        media_root = _get_media_dir()

        def _import_imgs() -> int:
            with db_session() as img_conn:
                return import_illustrations_for_book(
                    img_conn,
                    book_id=book_id,
                    gid=gid,
                    media_root=media_root,
                    cache_dir=cache_dir,
                )

        images_imported = await asyncio.to_thread(_import_imgs)
    except Exception:
        images_imported = 0

    return {
        "book_id": book_id,
        "title": clean_title,
        "author": clean_author,
        "chapters_created": len(parsed_chapters),
        "chunks_indexed": total_chunks,
        "images_imported": images_imported,
    }


# --- Search & RAG Q&A ---

@app.get("/api/search")
def api_search(
    q: str = Query(..., min_length=1),
    book_id: str | None = Query(default=None),
    chapter_id: str | None = Query(default=None),
    mode: str = Query(default="hybrid"),
    respect_spoilers: bool = Query(default=True),
    rerank: bool = Query(default=True),
    limit: int = Query(default=6, ge=1, le=20),
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    return search_library(
        conn=conn,
        user_id=user["id"] if user else None,
        query=q,
        book_id=book_id or None,
        chapter_id=chapter_id or None,
        mode=mode,
        respect_spoilers=respect_spoilers,
        top_k=limit,
        rerank=rerank,
    )


# --- Highlights & Personal Reading Notes ---

class CreateNoteRequest(BaseModel):
    quote: str = Field(default="", max_length=2000)
    note: str = Field(default="", max_length=4000)
    char_start: int = Field(default=0, ge=0)
    char_end: int = Field(default=0, ge=0)
    color: str = Field(default="amber", max_length=20)


class UpdateNoteRequest(BaseModel):
    note: str = Field(default="", max_length=4000)
    color: str = Field(default="amber", max_length=20)


class RecapRequest(BaseModel):
    language: str = Field(default="English", max_length=40)
    provider: str = Field(default="auto", max_length=40)
    ollama_base_url: str | None = Field(default=None, max_length=240)
    ollama_model: str | None = Field(default=None, max_length=120)
    gemini_api_key: str | None = Field(default=None, max_length=240)
    openai_api_key: str | None = Field(default=None, max_length=240)


_ALLOWED_NOTE_COLORS = {"amber", "blue", "green"}


@app.get("/api/notes")
def list_notes(
    book_id: str | None = Query(default=None),
    chapter_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    clauses = ["n.user_id = ?"]
    params: list[object] = [user["id"]]
    if book_id:
        clauses.append("n.book_id = ?")
        params.append(book_id)
    if chapter_id:
        clauses.append("n.chapter_id = ?")
        params.append(chapter_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(n.quote LIKE ? OR n.note LIKE ?)")
        params.extend([like, like])

    rows = conn.execute(
        f"""
        SELECT n.id, n.book_id, n.chapter_id, n.chapter_number, n.quote, n.note,
               n.char_start, n.char_end, n.color, n.created_at, n.updated_at,
               b.title AS book_title, c.title AS chapter_title
        FROM reading_notes n
        JOIN books b ON b.id = n.book_id
        JOIN chapters c ON c.id = n.chapter_id
        WHERE {' AND '.join(clauses)}
        ORDER BY n.chapter_number ASC, n.char_start ASC, n.created_at DESC
        """,
        params,
    ).fetchall()
    return {"notes": [dict(r) for r in rows]}


@app.post("/api/books/{book_id}/chapters/{chapter_id}/notes", status_code=201)
def create_note(
    book_id: str,
    chapter_id: str,
    payload: CreateNoteRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    if not payload.quote.strip() and not payload.note.strip():
        raise HTTPException(status_code=400, detail="Provide either a highlighted quote or a note.")
    ch = conn.execute(
        "SELECT id, chapter_number, title FROM chapters WHERE id = ? AND book_id = ?",
        (chapter_id, book_id),
    ).fetchone()
    if not ch:
        raise HTTPException(status_code=404, detail="Chapter not found.")
    color = payload.color.strip().lower()
    if color not in _ALLOWED_NOTE_COLORS:
        color = "amber"
    note_id = f"note_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    start = int(payload.char_start)
    end = max(start, int(payload.char_end))
    conn.execute(
        """
        INSERT INTO reading_notes (
            id, user_id, book_id, chapter_id, chapter_number,
            quote, note, char_start, char_end, color, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id,
            user["id"],
            book_id,
            chapter_id,
            int(ch["chapter_number"]),
            payload.quote.strip(),
            payload.note.strip(),
            start,
            end,
            color,
            now,
            now,
        ),
    )
    book = conn.execute("SELECT title FROM books WHERE id = ?", (book_id,)).fetchone()
    return {
        "note": {
            "id": note_id,
            "book_id": book_id,
            "book_title": book["title"] if book else "",
            "chapter_id": chapter_id,
            "chapter_number": int(ch["chapter_number"]),
            "chapter_title": ch["title"],
            "quote": payload.quote.strip(),
            "note": payload.note.strip(),
            "char_start": start,
            "char_end": end,
            "color": color,
            "created_at": now,
            "updated_at": now,
        }
    }


@app.put("/api/notes/{note_id}")
def update_note(
    note_id: str,
    payload: UpdateNoteRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    existing = conn.execute(
        "SELECT id FROM reading_notes WHERE id = ? AND user_id = ?",
        (note_id, user["id"]),
    ).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Note not found.")
    color = payload.color.strip().lower()
    if color not in _ALLOWED_NOTE_COLORS:
        color = "amber"
    now = utc_now_iso()
    conn.execute(
        "UPDATE reading_notes SET note = ?, color = ?, updated_at = ? WHERE id = ? AND user_id = ?",
        (payload.note.strip(), color, now, note_id, user["id"]),
    )
    return {"updated": True, "id": note_id, "note": payload.note.strip(), "color": color, "updated_at": now}


@app.delete("/api/notes/{note_id}")
def delete_note(
    note_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    res = conn.execute(
        "DELETE FROM reading_notes WHERE id = ? AND user_id = ?",
        (note_id, user["id"]),
    )
    if res.rowcount == 0:
        raise HTTPException(status_code=404, detail="Note not found.")
    return {"deleted": True, "id": note_id}


# --- Spoiler-Safe Book Recap & Character Tracker ---

@app.post("/api/books/{book_id}/recap")
async def api_book_recap(
    book_id: str,
    payload: RecapRequest = RecapRequest(),
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(x_session_token, authorization)
    with db_session() as conn:
        user = resolve_user_from_token(conn, token)
        try:
            ctx = prepare_recap_context(conn, user["id"] if user else None, book_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return await generate_book_recap(
        ctx=ctx,
        language=payload.language,
        requested_provider=payload.provider,
        ollama_base_url=payload.ollama_base_url,
        ollama_model=payload.ollama_model,
        gemini_api_key=payload.gemini_api_key,
        openai_api_key=payload.openai_api_key,
    )


# --- Background Import Jobs with Live SSE Progress ---

@app.post("/api/jobs/upload-book", status_code=202)
async def start_upload_book_job(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    author: str = Form(default="Uploaded Author"),
    genre: str = Form(default="Uploaded Book"),
    description: str = Form(default=""),
    user: dict | None = Depends(get_optional_user),
):
    filename = file.filename or "book.txt"
    if not filename.lower().endswith(ALLOWED_BOOK_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload a .pdf, .epub, .txt, or .md file.",
        )
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > MAX_BOOK_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds the 50 MB limit.")

    job_id = job_manager.start_upload_job(
        user_id=user["id"] if user else None,
        filename=filename,
        raw_bytes=raw_bytes,
        title=title,
        author=author,
        genre=genre,
        description=description,
        media_dir=_get_media_dir(),
    )
    return {"job_id": job_id}


@app.post("/api/jobs/import-gutenberg", status_code=202)
async def start_gutenberg_job(
    payload: GutenbergImportRequest,
    user: dict | None = Depends(get_optional_user),
):
    job_id = job_manager.start_gutenberg_job(
        user_id=user["id"] if user else None,
        gid=payload.gutenberg_id,
        title=payload.title,
        author=payload.author,
        genre=payload.genre,
        covers_dir=COVERS_DIR,
        media_dir=_get_media_dir(),
    )
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.get("/api/jobs/{job_id}/stream")
async def stream_job_status(job_id: str):
    if not job_manager.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found.")

    async def _gen():
        last_sig: tuple | None = None
        for _ in range(1200):  # max ~3 minutes
            job = job_manager.get_job(job_id)
            if not job:
                yield f"event: error\ndata: {json.dumps({'error': 'Job expired'})}\n\n"
                return
            sig = (job["status"], job["stage"], job["percent"], job["message"])
            if sig != last_sig:
                last_sig = sig
                if job["status"] == "done":
                    yield f"event: done\ndata: {json.dumps(job)}\n\n"
                    return
                if job["status"] == "error":
                    yield f"event: error\ndata: {json.dumps(job)}\n\n"
                    return
                yield f"event: progress\ndata: {json.dumps(job)}\n\n"
            await asyncio.sleep(0.15)
        yield f"event: error\ndata: {json.dumps({'error': 'Job stream timed out.'})}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- RAG Evaluation Benchmark ---

@app.get("/api/eval/benchmark")
async def api_rag_benchmark(top_k: int = Query(default=5, ge=1, le=10)):
    def _run() -> dict:
        with db_session() as conn:
            return run_rag_benchmark(conn, top_k=top_k)

    return await asyncio.to_thread(_run)


def _save_history(
    conn: sqlite3.Connection,
    user: dict | None,
    req: AskRequest,
    answer: str,
    provider: str,
    latency_ms: float,
    hits: list[dict],
) -> None:
    if not user:
        return
    citations = [
        {
            "citation": h["citation"],
            "book_id": h["book_id"],
            "book_title": h["book_title"],
            "chapter_id": h["chapter_id"],
            "chapter_number": h["chapter_number"],
            "chapter_title": h["chapter_title"],
            "char_start": h["char_start"],
            "char_end": h["char_end"],
        }
        for h in hits
    ]
    conn.execute(
        """
        INSERT INTO query_history (
            id, user_id, book_id, chapter_id, query, answer, language,
            retrieval_mode, provider, latency_ms, citations_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"qh_{uuid.uuid4().hex[:12]}",
            user["id"],
            req.book_id,
            req.chapter_id,
            req.query,
            answer,
            req.language,
            req.mode,
            provider,
            round(latency_ms, 2),
            json.dumps(citations),
            utc_now_iso(),
        ),
    )


@app.post("/api/rag/ask")
async def api_rag_ask(
    payload: AskRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict | None = Depends(get_optional_user),
):
    t0 = time.perf_counter()
    search_res = search_library(
        conn=conn,
        user_id=user["id"] if user else None,
        query=payload.query,
        book_id=payload.book_id or None,
        chapter_id=payload.chapter_id or None,
        mode=payload.mode,
        respect_spoilers=payload.respect_spoilers,
        top_k=payload.top_k,
    )
    scope = _scope_label(conn, payload.book_id, payload.chapter_id)
    answer, provider, model = await generate_answer(
        query=payload.query,
        search_result=search_res,
        language=payload.language,
        scope_label=scope,
        requested_provider=payload.provider,
        ollama_base_url=payload.ollama_base_url,
        ollama_model=payload.ollama_model,
        gemini_api_key=payload.gemini_api_key,
        openai_api_key=payload.openai_api_key,
    )
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    _save_history(conn, user, payload, answer, provider, total_ms, search_res["hits"])
    return {
        "query": payload.query,
        "scope_label": scope,
        "language": payload.language,
        "answer": answer,
        "provider": provider,
        "model": model,
        "total_ms": total_ms,
        "hits": search_res["hits"],
        "matching_books": search_res["matching_books"],
        "matching_chapters": search_res["matching_chapters"],
        "matching_catalog": search_res["matching_catalog"],
        "trace": search_res["trace"],
    }


@app.post("/api/rag/ask/stream")
async def api_rag_ask_stream(
    payload: AskRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(x_session_token, authorization)
    t0 = time.perf_counter()
    with db_session() as conn:
        user = resolve_user_from_token(conn, token)
        search_res = search_library(
            conn=conn,
            user_id=user["id"] if user else None,
            query=payload.query,
            book_id=payload.book_id or None,
            chapter_id=payload.chapter_id or None,
            mode=payload.mode,
            respect_spoilers=payload.respect_spoilers,
            top_k=payload.top_k,
        )
        scope = _scope_label(conn, payload.book_id, payload.chapter_id)

    async def event_stream():
        trace_payload = {
            "query": payload.query,
            "scope_label": scope,
            "hits": search_res["hits"],
            "matching_books": search_res["matching_books"],
            "matching_chapters": search_res["matching_chapters"],
            "matching_catalog": search_res["matching_catalog"],
            "trace": search_res["trace"],
        }
        yield f"event: trace\ndata: {json.dumps(trace_payload)}\n\n"

        chunks_text: list[str] = []
        used_provider = "extractive"
        used_model = None
        async for ev_type, ev_data in stream_answer(
            query=payload.query,
            search_result=search_res,
            language=payload.language,
            scope_label=scope,
            requested_provider=payload.provider,
            ollama_base_url=payload.ollama_base_url,
            ollama_model=payload.ollama_model,
            gemini_api_key=payload.gemini_api_key,
            openai_api_key=payload.openai_api_key,
        ):
            if ev_type == "meta":
                used_provider = ev_data.get("provider", "extractive")
                used_model = ev_data.get("model")
                yield f"event: meta\ndata: {json.dumps(ev_data)}\n\n"
            elif ev_type == "token":
                tok = ev_data.get("text", "")
                chunks_text.append(tok)
                yield f"event: token\ndata: {json.dumps({'text': tok})}\n\n"

        full_answer = "".join(chunks_text).strip()
        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        with db_session() as conn:
            user_obj = resolve_user_from_token(conn, token)
            _save_history(conn, user_obj, payload, full_answer, used_provider, total_ms, search_res["hits"])

        yield f"event: done\ndata: {json.dumps({'answer': full_answer, 'provider': used_provider, 'model': used_model, 'total_ms': total_ms})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/history")
def api_history(
    limit: int = Query(default=20, ge=1, le=50),
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    rows = conn.execute(
        """
        SELECT id, book_id, chapter_id, query, answer, language, retrieval_mode,
               provider, latency_ms, citations_json, created_at
        FROM query_history
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (user["id"], limit),
    ).fetchall()
    return {
        "history": [
            {
                "id": r["id"],
                "book_id": r["book_id"],
                "chapter_id": r["chapter_id"],
                "query": r["query"],
                "answer": r["answer"],
                "language": r["language"],
                "retrieval_mode": r["retrieval_mode"],
                "provider": r["provider"],
                "latency_ms": r["latency_ms"],
                "citations": json.loads(r["citations_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


# --- Multi-Turn Transformer Chat Endpoints ---

_TITLE_FILLER_RE = re.compile(
    r"^(?:"
    r"(?:hi|hello|hey|ok|okay|yo)[,\s]+|"
    r"can you (?:please )?(?:find|tell|show|give|recommend|suggest|explain|summarize)|"
    r"could you (?:please )?(?:find|tell|show|give|recommend|suggest|explain|summarize)|"
    r"please |tell me |recommend me |recommend |suggest me |suggest |"
    r"i want to (?:read|know)(?: about)? |i feel like reading |looking for |"
    r"is there |are there |what books? (?:do you have)?|"
    r"what books? (?:in this library )?(?:are |deal with |is |do you recommend )?|"
    r"which books? (?:in this library )?(?:are |deal with |about )?|"
    r"what about |how about |what is |what's |who are |who is |why does |why did |how does |how did |"
    r"some book(?:s)? |a book(?:s)? |about |for me"
    r")+[\s,]*",
    re.IGNORECASE,
)


def _make_short_chat_title(
    message: str,
    books: list[dict],
    book_id: str | None = None,
    intent: str = "",
) -> str:
    """Distill a user message + context into a concise <=26-char sidebar chat title."""
    clean = re.sub(r"[\r\n\\/?!\"']+", " ", (message or "").strip())
    clean = re.sub(r"\s+", " ", clean).strip(" .,-:;")
    low = clean.lower()

    if not clean or low in {"hi", "hello", "hey", "yo", "sup", "good morning", "good evening", "good afternoon"}:
        return "Quick Chat"
    eff_intent = intent
    if not eff_intent:
        eff_intent, det_bid = classify_user_intent(clean, books, book_id)
        if not book_id:
            book_id = det_bid
    if eff_intent == "reading_progress":
        return "Reading Progress"

    # Prefer the detected library book title (shortened cleanly)
    target = next((b for b in books if b["id"] == book_id), None) if book_id else None
    if target is None:
        mentioned = _extract_books_from_text(clean, books)
        if mentioned:
            target = mentioned[0]
    if target is not None:
        short_book = re.sub(r"\s*[\[\(:;].*$", "", target["title"]).strip()
        short_book = re.sub(r"^(?:The|A|An)\s+", "", short_book).strip()
        if len(short_book) <= 26:
            return short_book
        words = short_book.split()
        out = ""
        for w in words:
            cand = f"{out} {w}".strip()
            if len(cand) > 25:
                break
            out = cand
        return out or short_book[:26].rstrip()

    # Strip conversational fluff to extract the 2-4 topic words
    topic = clean
    for _ in range(5):
        updated = _TITLE_FILLER_RE.sub("", topic).strip(" .,-:;")
        if updated == topic or len(updated) < 3:
            break
        topic = updated
    topic = re.sub(r"\s+(?:for me|in this library|in the library|please|so far)\s*$", "", topic, flags=re.I).strip()

    skip_small = {
        "a", "an", "the", "me", "my", "i", "you", "we", "they", "he", "she", "his", "her", "their",
        "some", "to", "of", "in", "on", "for", "with", "is", "are", "was", "were", "it",
        "do", "does", "did", "can", "could", "would", "should", "have", "has", "want", "know",
        "about", "there", "that", "this", "these", "those", "or",
    }
    lower_words = {"and", "of", "in", "on", "to", "with"}
    raw_words = [w.strip(",.:;") for w in topic.split() if w.strip(",.:;")]
    filtered = [w for i, w in enumerate(raw_words) if w.lower() not in skip_small or (i > 0 and w.lower() in lower_words)]
    if not filtered:
        filtered = [w for w in raw_words if w.lower() not in {"a", "an", "the"}] or clean.split()

    title_words: list[str] = []
    for i, w in enumerate(filtered[:4]):
        wl = w.lower()
        if i > 0 and wl in lower_words:
            title_words.append(wl)
        elif w.isupper() and len(w) <= 5:
            title_words.append(w)
        else:
            title_words.append(wl.capitalize())

    res = ""
    for w in title_words:
        cand = f"{res} {w}".strip()
        if len(cand) > 26:
            break
        res = cand
    if res.lower() in {"book", "books", "read", "library"}:
        return "Book Recommendations"
    return res or clean[:26].rstrip()


@app.get("/api/chat/conversations")
def list_conversations(
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    rows = conn.execute(
        """
        SELECT c.id, c.title, c.book_id, c.chapter_id, c.created_at, c.updated_at,
               (SELECT COUNT(*) FROM chat_messages m WHERE m.conversation_id = c.id) AS message_count
        FROM chat_conversations c
        WHERE c.user_id = ?
        ORDER BY c.updated_at DESC
        LIMIT 40
        """,
        (user["id"],),
    ).fetchall()
    return {
        "conversations": [
            {
                "id": r["id"],
                "title": r["title"],
                "book_id": r["book_id"],
                "chapter_id": r["chapter_id"],
                "message_count": int(r["message_count"]),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
    }


@app.post("/api/chat/conversations", status_code=201)
def create_conversation(
    payload: CreateConversationRequest,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    conv_id = f"conv_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    title = (payload.title or "New chat").strip()[:120] or "New chat"
    conn.execute(
        """
        INSERT INTO chat_conversations (id, user_id, title, book_id, chapter_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (conv_id, user["id"], title, payload.book_id, payload.chapter_id, now, now),
    )
    return {
        "conversation": {
            "id": conv_id,
            "title": title,
            "book_id": payload.book_id,
            "chapter_id": payload.chapter_id,
            "message_count": 0,
            "created_at": now,
            "updated_at": now,
        }
    }


@app.get("/api/chat/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    conv = conn.execute(
        "SELECT * FROM chat_conversations WHERE id = ? AND user_id = ?",
        (conversation_id, user["id"]),
    ).fetchone()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    msgs = conn.execute(
        """
        SELECT id, role, content, intent, provider, model, scope_label,
               hits_json, trace_json, latency_ms, created_at
        FROM chat_messages
        WHERE conversation_id = ?
        ORDER BY created_at ASC
        """,
        (conversation_id,),
    ).fetchall()
    return {
        "conversation": {
            "id": conv["id"],
            "title": conv["title"],
            "book_id": conv["book_id"],
            "chapter_id": conv["chapter_id"],
            "created_at": conv["created_at"],
            "updated_at": conv["updated_at"],
        },
        "messages": [
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"],
                "intent": m["intent"],
                "provider": m["provider"],
                "model": m["model"],
                "scope_label": m["scope_label"],
                "hits": json.loads(m["hits_json"] or "[]"),
                "trace": json.loads(m["trace_json"] or "{}"),
                "latency_ms": m["latency_ms"],
                "created_at": m["created_at"],
            }
            for m in msgs
        ],
    }


@app.delete("/api/chat/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(get_required_user),
):
    res = conn.execute(
        "DELETE FROM chat_conversations WHERE id = ? AND user_id = ?",
        (conversation_id, user["id"]),
    )
    if res.rowcount == 0:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": True, "conversation_id": conversation_id}


@app.post("/api/chat/conversations/{conversation_id}/messages/stream")
async def stream_conversation_message(
    conversation_id: str,
    payload: ChatMessageRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(x_session_token, authorization)
    with db_session() as conn:
        user = resolve_user_from_token(conn, token)
        if not user:
            raise HTTPException(status_code=401, detail="Authentication required.")

        conv = conn.execute(
            "SELECT * FROM chat_conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user["id"]),
        ).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        history_rows = conn.execute(
            "SELECT role, content FROM chat_messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conversation_id,),
        ).fetchall()
        history = [{"role": r["role"], "content": r["content"]} for r in history_rows]

        now = utc_now_iso()
        user_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        scope_lbl = _scope_label(conn, payload.book_id, payload.chapter_id)
        conn.execute(
            """
            INSERT INTO chat_messages (
                id, conversation_id, role, content, intent, scope_label, created_at
            ) VALUES (?, ?, 'user', ?, 'user', ?, ?)
            """,
            (user_msg_id, conversation_id, payload.message.strip(), scope_lbl, now),
        )

        # Auto-title conversation concisely from topic/book on initial turn or after a greeting
        books_list = _serialize_book_list(conn, user["id"])
        intent_preview, det_book = classify_user_intent(payload.message.strip(), books_list, payload.book_id)
        new_title = conv["title"]
        if not history_rows or conv["title"].lower() in ("new chat", "quick chat"):
            new_title = _make_short_chat_title(
                payload.message.strip(),
                books_list,
                book_id=payload.book_id or det_book,
                intent=intent_preview,
            )
        conn.execute(
            "UPDATE chat_conversations SET title = ?, book_id = ?, chapter_id = ?, updated_at = ? WHERE id = ?",
            (new_title, payload.book_id, payload.chapter_id, now, conversation_id),
        )

    async def event_stream():
        captured_hits: list[dict] = []
        captured_trace: dict = {}
        effective_scope_lbl = scope_lbl
        used_provider = "extractive"
        used_model = None
        used_intent = "book_rag"
        total_ms = 0.0
        tokens: list[str] = []

        # Run all SQLite / RAG retrieval in a short-lived session and close it before LLM streaming
        with db_session() as prep_conn:
            prepared = prepare_chat_turn(
                conn=prep_conn,
                user_id=user["id"],
                user_message=payload.message.strip(),
                history=history,
                books=books_list,
                book_id=payload.book_id or None,
                chapter_id=payload.chapter_id or None,
                scope_label=scope_lbl,
                mode=payload.mode,
                top_k=payload.top_k,
            )

        async for ev_type, ev_data in stream_chat_turn(
            conn=None,
            user_id=user["id"],
            user_message=payload.message.strip(),
            history=history,
            books=books_list,
            book_id=payload.book_id or None,
            chapter_id=payload.chapter_id or None,
            scope_label=scope_lbl,
            language=payload.language,
            mode=payload.mode,
            top_k=payload.top_k,
            requested_provider=payload.provider,
            ollama_base_url=payload.ollama_base_url,
            ollama_model=payload.ollama_model,
            gemini_api_key=payload.gemini_api_key,
            openai_api_key=payload.openai_api_key,
            prepared=prepared,
        ):
            if ev_type == "trace":
                captured_hits = ev_data.get("hits") or []
                captured_trace = ev_data.get("trace") or {}
                used_intent = ev_data.get("intent", "book_rag")
                effective_scope_lbl = ev_data.get("scope_label") or scope_lbl
                ev_data["conversation_title"] = new_title
                yield f"event: trace\ndata: {json.dumps(ev_data)}\n\n"
            elif ev_type == "meta":
                used_provider = ev_data.get("provider", "extractive")
                used_model = ev_data.get("model")
                used_intent = ev_data.get("intent", used_intent)
                yield f"event: meta\ndata: {json.dumps(ev_data)}\n\n"
            elif ev_type == "token":
                tok = ev_data.get("text", "")
                tokens.append(tok)
                yield f"event: token\ndata: {json.dumps({'text': tok})}\n\n"
            elif ev_type == "done":
                total_ms = float(ev_data.get("total_ms", 0.0))
                used_provider = ev_data.get("provider", used_provider)
                used_model = ev_data.get("model", used_model)
                used_intent = ev_data.get("intent", used_intent)

        full_answer = "".join(tokens).strip()
        done_ts = utc_now_iso()
        assistant_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        with db_session() as save_conn:
            save_conn.execute(
                """
                INSERT INTO chat_messages (
                    id, conversation_id, role, content, intent, provider, model,
                    scope_label, hits_json, trace_json, latency_ms, created_at
                ) VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assistant_msg_id,
                    conversation_id,
                    full_answer,
                    used_intent,
                    used_provider,
                    used_model,
                    effective_scope_lbl,
                    json.dumps(captured_hits),
                    json.dumps(captured_trace),
                    round(total_ms, 2),
                    done_ts,
                ),
            )
            save_conn.execute(
                "UPDATE chat_conversations SET updated_at = ? WHERE id = ?",
                (done_ts, conversation_id),
            )

        yield f"event: done\ndata: {json.dumps({'message_id': assistant_msg_id, 'conversation_id': conversation_id, 'conversation_title': new_title, 'answer': full_answer, 'provider': used_provider, 'model': used_model, 'intent': used_intent, 'total_ms': total_ms})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Static Frontend ---

if FRONTEND_DIR.exists():
    css_dir = FRONTEND_DIR / "css"
    js_dir = FRONTEND_DIR / "js"
    assets_dir = FRONTEND_DIR / "assets"
    if css_dir.exists():
        app.mount("/css", StaticFiles(directory=str(css_dir)), name="css")
    if js_dir.exists():
        app.mount("/js", StaticFiles(directory=str(js_dir)), name="js")
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


@app.middleware("http")
async def _no_cache_frontend(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith(("/js/", "/css/", "/assets/")):
        response.headers["Cache-Control"] = "no-cache"
    return response

COVERS_DIR = DATA_DIR / "covers"
COVERS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/covers", StaticFiles(directory=str(COVERS_DIR)), name="covers")


@app.get("/media/{filepath:path}")
def serve_media(filepath: str):
    media_root = _get_media_dir().resolve()
    target = (media_root / filepath).resolve()
    if not target.is_relative_to(media_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    return FileResponse(str(target), headers={"Cache-Control": "public, max-age=86400"})


@app.get("/")
def serve_index():
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"message": "The Fog Library API is running. Frontend not yet mounted."})
    return FileResponse(str(index_path))
