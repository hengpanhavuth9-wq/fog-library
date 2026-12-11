# The Fog Library — Spoiler-Safe Hybrid-RAG AI Library & Chatbot

**The Fog Library** is a full-stack searchable AI library and multi-turn Transformer librarian built with FastAPI, SQLite + FTS5, Hybrid RAG (BM25 + dense vector embeddings fused via Reciprocal Rank Fusion), and a zero-build ES module frontend.

## Key Features

- **Multi-Turn Transformer Librarian**: Chat naturally about what to read next or ask questions scoped to all books, a single book, or a specific chapter, with clickable `[C1]` passage citations.
- **Spoiler Shield**: Set your reading bookmark per book (`chapter_number`). Chunks past your bookmark are excluded via SQL pre-filtering **before** lexical or vector scoring runs.
- **Hybrid RAG Retrieval**:
  - **Lexical (BM25)**: SQLite FTS5 (`unicode61 remove_diacritics 2`) with safe query sanitization.
  - **Semantic (Dense Vectors)**: Local TF-IDF + `TruncatedSVD` dense embeddings (`scikit-learn`), with automatic upgrade to multilingual ONNX models when `fastembed` is installed.
  - **Reciprocal Rank Fusion (RRF)**: $\text{score}(d) = \frac{0.60}{60 + r_{\text{vec}}(d)} + \frac{0.40}{60 + r_{\text{bm25}}(d)}$.
- **Pluggable LLM Generation (Works Offline)**:
  - `auto` connects to local **Ollama** (`http://localhost:11434`, e.g. `llama3` / `mistral`), optional **Gemini** or **OpenAI-compatible** APIs, and falls back cleanly to a built-in extractive search reply when offline.
- **Book & Chapter Ingestion**: Preloads 12 multi-chapter books on startup, supports `.pdf` / `.txt` / `.md` uploads, manual chapter authoring, and Project Gutenberg imports (`scripts/import_books.py` or in-app UI).

## Setup & Run (Teammates)

Requires **Python 3.11–3.13**:

```powershell
git clone <repo-url>
cd fog-library
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" python-multipart pydantic httpx numpy scikit-learn pypdf pytest
```

Optional environment variables: copy `.env.example` to `.env` (never commit `.env`) if you want to pass cloud API keys (`GEMINI_API_KEY` or `OPENAI_API_KEY`), or simply run local **Ollama**.

Launch the app:

```powershell
.\start.ps1
```

Then open `http://127.0.0.1:8000` in your browser. On first launch, `data/fog_library.db` is created automatically and seeded with the starter library.

*(Optional)* Download full public-domain Project Gutenberg editions and covers locally:

```powershell
.\.venv\Scripts\python.exe scripts\import_books.py
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
