"""SQLite + FTS5 persistence layer for The Fog Library."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import settings

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    is_guest INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    author TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    genre TEXT NOT NULL DEFAULT 'Library',
    cover_accent TEXT NOT NULL DEFAULT '#8c1f33',
    description TEXT NOT NULL DEFAULT '',
    is_seed INTEGER NOT NULL DEFAULT 0,
    has_pathway INTEGER NOT NULL DEFAULT 0,
    pathway_json TEXT NOT NULL DEFAULT '[]',
    suggested_questions_json TEXT NOT NULL DEFAULT '[]',
    default_bookmark INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chapters (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    chapter_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    word_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(book_id, chapter_number),
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chapter_images (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    chapter_id TEXT NOT NULL,
    image_url TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT '',
    page_number INTEGER,
    placement_ratio REAL NOT NULL DEFAULT 1.0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chapter_images_chapter ON chapter_images(chapter_id, placement_ratio, sort_order);
CREATE INDEX IF NOT EXISTS idx_chapter_images_book ON chapter_images(book_id);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    chapter_id TEXT NOT NULL,
    chapter_number INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    token_count INTEGER NOT NULL,
    embedding BLOB,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_book_chap ON chunks(book_id, chapter_number);
CREATE INDEX IF NOT EXISTS idx_chunks_chapter ON chunks(chapter_id, chunk_index);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    book_id UNINDEXED,
    chapter_id UNINDEXED,
    chapter_number UNINDEXED,
    title,
    content,
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS catalog_entries (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    book_id TEXT NOT NULL,
    unlock_chapter INTEGER NOT NULL DEFAULT 1,
    entry_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    keywords TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_catalog_book ON catalog_entries(book_id, unlock_chapter);

CREATE TABLE IF NOT EXISTS reading_progress (
    user_id TEXT NOT NULL,
    book_id TEXT NOT NULL,
    current_chapter INTEGER NOT NULL,
    spoiler_shield_enabled INTEGER NOT NULL DEFAULT 1,
    last_chapter_id TEXT,
    last_read_at TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, book_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS query_history (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    book_id TEXT,
    chapter_id TEXT,
    query TEXT NOT NULL,
    answer TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'English',
    retrieval_mode TEXT NOT NULL DEFAULT 'hybrid',
    provider TEXT NOT NULL DEFAULT 'extractive',
    latency_ms REAL NOT NULL DEFAULT 0.0,
    citations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_history_user_created ON query_history(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    book_id TEXT,
    chapter_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    intent TEXT NOT NULL DEFAULT 'rag',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT,
    scope_label TEXT NOT NULL DEFAULT '',
    hits_json TEXT NOT NULL DEFAULT '[]',
    trace_json TEXT NOT NULL DEFAULT '{}',
    latency_ms REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES chat_conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_conv_user_updated ON chat_conversations(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_msg_conv_created ON chat_messages(conversation_id, created_at ASC);

CREATE TABLE IF NOT EXISTS reading_notes (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    book_id TEXT NOT NULL,
    chapter_id TEXT NOT NULL,
    chapter_number INTEGER NOT NULL,
    quote TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    char_start INTEGER NOT NULL DEFAULT 0,
    char_end INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT 'amber',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_notes_user_book ON reading_notes(user_id, book_id, chapter_number);
CREATE INDEX IF NOT EXISTS idx_notes_user_chapter ON reading_notes(user_id, chapter_id);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path or settings.db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Idempotent column migration for existing databases
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(reading_progress)").fetchall()}
        if "last_chapter_id" not in cols:
            conn.execute("ALTER TABLE reading_progress ADD COLUMN last_chapter_id TEXT")
        if "last_read_at" not in cols:
            conn.execute("ALTER TABLE reading_progress ADD COLUMN last_read_at TEXT")
        book_cols = {row["name"] for row in conn.execute("PRAGMA table_info(books)").fetchall()}
        for col, ddl in (
            ("cover_url", "ALTER TABLE books ADD COLUMN cover_url TEXT NOT NULL DEFAULT ''"),
            ("source_url", "ALTER TABLE books ADD COLUMN source_url TEXT NOT NULL DEFAULT ''"),
            ("source_hash", "ALTER TABLE books ADD COLUMN source_hash TEXT NOT NULL DEFAULT ''"),
        ):
            if col not in book_cols:
                conn.execute(ddl)
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_progress_last_read ON reading_progress(user_id, last_read_at DESC)"
        )
