"""Configuration settings for The Fog Library backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("FOG_DATA_DIR", BASE_DIR / "data"))
FRONTEND_DIR = BASE_DIR / "frontend"
DEFAULT_DB_PATH = DATA_DIR / "fog_library.db"


@dataclass(frozen=True)
class Settings:
    db_path: Path = Path(os.getenv("FOG_DB_PATH", str(DEFAULT_DB_PATH)))
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    embedding_model: str = os.getenv(
        "FOG_EMBEDDING_MODEL",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    )
    fallback_embedding_model: str = os.getenv(
        "FOG_FALLBACK_EMBEDDING_MODEL",
        "BAAI/bge-small-en-v1.5",
    )
    ollama_embedding_model: str = os.getenv("FOG_OLLAMA_EMBEDDING_MODEL", "embeddinggemma-2")
    embedding_dim: int = int(os.getenv("FOG_EMBEDDING_DIM", "768"))
    disable_ollama_embed: bool = os.getenv("FOG_DISABLE_OLLAMA_EMBED", "0") == "1"
    disable_fastembed: bool = os.getenv("FOG_DISABLE_FASTEMBED", "0") == "1"
    session_ttl_days: int = 30
    chunk_target_words: int = 180
    chunk_overlap_words: int = 35


settings = Settings()
