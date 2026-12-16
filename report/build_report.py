"""Build script for The Fog Library technical system & models report PDF.

Reads the live source files and SQLite database, asserts constants match,
writes report/report.html, prints to PDF via headless Chrome/Edge, checks
extracted text, and exports per-page PNGs via PyMuPDF for visual review.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pymupdf
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = Path(__file__).resolve().parent
HTML_OUT = REPORT_DIR / "report.html"
PDF_OUT = REPORT_DIR / "The_Fog_Library_System_and_Models_Report.pdf"
PNG_DIR = REPORT_DIR / "pages"

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "google-chrome",
    "msedge",
]

# --- Mirrored constants (asserted against live files below) ---
CHUNK_TARGET_WORDS = 180
CHUNK_OVERLAP_WORDS = 35
SESSION_TTL_DAYS = 30
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
RRF_K = 60
RRF_W_VEC = 0.60
RRF_W_BM25 = 0.40
RRF_TITLE_BOOST = 0.0025
CHAT_HISTORY_WINDOW = 8
OLLAMA_EMBED_MODEL = "embeddinggemma-2"
EMBED_DIM = 768
OLLAMA_BATCH_SIZE = 64
OLLAMA_MAX_CHARS = 6000
MAX_PDF_IMAGES = 200
GEMINI_MODEL = "gemini-2.5-flash"
OPENAI_MODEL = "gpt-4o-mini"

# Observed benchmarks (commit b2a4771 on data/fog_library.db, RTX 4050 GPU)
OBS_PYTEST_PASSED = 16
OBS_PYTEST_SECS = 12.52
OBS_REEMBED_SECS = 764.4
OBS_REEMBED_RATE = 42.9
OBS_VRAM_MB = 531
OBS_COSINE_PARA_TOP1 = 0.7569
OBS_COSINE_KHMER_TOP1 = 0.7065
OBS_COSINE_KHMER_TOP2 = 0.6989


def read_text(rel_path: str) -> str:
    return (ROOT / rel_path).read_text(encoding="utf-8")


def assert_constants() -> dict[str, str]:
    files = {
        "config": read_text("backend/app/config.py"),
        "auth": read_text("backend/app/auth.py"),
        "db": read_text("backend/app/db.py"),
        "retriever": read_text("backend/app/rag/retriever.py"),
        "embeddings": read_text("backend/app/rag/embeddings.py"),
        "chatbot": read_text("backend/app/rag/chatbot.py"),
        "generator": read_text("backend/app/rag/generator.py"),
        "chunker": read_text("backend/app/rag/chunker.py"),
    }

    assert f"chunk_target_words: int = {CHUNK_TARGET_WORDS}" in files["config"]
    assert f"chunk_overlap_words: int = {CHUNK_OVERLAP_WORDS}" in files["config"]
    assert f"session_ttl_days: int = {SESSION_TTL_DAYS}" in files["config"]
    assert OLLAMA_EMBED_MODEL in files["config"]
    assert f'"FOG_EMBEDDING_DIM", "{EMBED_DIM}"' in files["config"]
    assert GEMINI_MODEL in files["config"]
    assert OPENAI_MODEL in files["config"]

    assert f"n={SCRYPT_N}" in files["auth"]
    assert f"r={SCRYPT_R}" in files["auth"]
    assert f"p={SCRYPT_P}" in files["auth"]
    assert f"dklen={SCRYPT_DKLEN}" in files["auth"]

    assert "unicode61 remove_diacritics 2" in files["db"]
    assert "CREATE TABLE IF NOT EXISTS chapter_images" in files["db"]

    assert f"OLLAMA_BATCH_SIZE = {OLLAMA_BATCH_SIZE}" in files["embeddings"]
    assert f"OLLAMA_MAX_CHARS = {OLLAMA_MAX_CHARS}" in files["embeddings"]
    assert "task: search result | query:" in files["embeddings"]
    assert "title: none | text:" in files["embeddings"]
    assert "ngram_range=(1, 2)" in files["embeddings"]
    assert "ngram_range=(3, 5)" in files["embeddings"]

    assert f"k_rrf = {RRF_K:.1f}" in files["retriever"]
    assert "0.60 / (k_rrf + r_vec)" in files["retriever"]
    assert "0.40 / (k_rrf + r_bm25)" in files["retriever"]
    assert f"rrf += {RRF_TITLE_BOOST}" in files["retriever"]
    assert "book_ids: list[str] | None" in files["retriever"]
    assert "generic_catalog_tokens" in files["retriever"]

    assert f"history[-{CHAT_HISTORY_WINDOW}:]" in files["chatbot"]
    assert "def _resolve_referenced_books(" in files["chatbot"]
    assert "def _find_discovery_shelf_matches(" in files["chatbot"]

    assert f"MAX_PDF_IMAGES = {MAX_PDF_IMAGES}" in files["chunker"]
    return files


def query_live_db_stats() -> dict:
    db_path = ROOT / "data" / "fog_library.db"
    assert db_path.exists(), f"Database missing at {db_path}"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        books = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        gutenberg_books = conn.execute(
            "SELECT COUNT(*) FROM books WHERE source_url LIKE '%gutenberg%'"
        ).fetchone()[0]
        chapters = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        total_words = conn.execute("SELECT COALESCE(SUM(word_count), 0) FROM chapters").fetchone()[0]
        catalog = conn.execute("SELECT COUNT(*) FROM catalog_entries").fetchone()[0]
        chapter_images = conn.execute("SELECT COUNT(*) FROM chapter_images").fetchone()[0]
        illustrated_books = conn.execute(
            "SELECT COUNT(DISTINCT book_id) FROM chapter_images"
        ).fetchone()[0]
        meta_row = conn.execute(
            "SELECT value FROM meta WHERE key = 'embed_model'"
        ).fetchone()
        embed_model_key = meta_row["value"] if meta_row else "local-tfidf-svd"
        sample_blob = conn.execute(
            "SELECT embedding FROM chunks WHERE embedding IS NOT NULL LIMIT 1"
        ).fetchone()[0]
        emb_dim = len(sample_blob) // 4
        matrix_mb = round((chunks * emb_dim * 4) / (1024 * 1024), 1)
        db_mb = round(os.path.getsize(db_path) / (1024 * 1024), 1)

        lotm_rows = conn.execute(
            """
            SELECT chapter_number, COUNT(*) AS cnt
            FROM chunks
            WHERE book_id = 'book_lotm_v1'
            GROUP BY chapter_number
            ORDER BY chapter_number
            """
        ).fetchall()
        lotm_by_chap = {int(r["chapter_number"]): int(r["cnt"]) for r in lotm_rows}
        lotm_total = sum(lotm_by_chap.values())
        lotm_open_ch2 = sum(cnt for ch, cnt in lotm_by_chap.items() if ch <= 2)
        lotm_locked_ch2 = lotm_total - lotm_open_ch2

        return {
            "books": int(books),
            "gutenberg_books": int(gutenberg_books),
            "study_books": int(books) - int(gutenberg_books),
            "chapters": int(chapters),
            "chunks": int(chunks),
            "total_words": int(total_words),
            "catalog": int(catalog),
            "chapter_images": int(chapter_images),
            "illustrated_books": int(illustrated_books),
            "embed_model_key": str(embed_model_key),
            "emb_dim": int(emb_dim),
            "matrix_mb": matrix_mb,
            "db_mb": db_mb,
            "lotm_by_chap": lotm_by_chap,
            "lotm_total": lotm_total,
            "lotm_open_ch2": lotm_open_ch2,
            "lotm_locked_ch2": lotm_locked_ch2,
        }
    finally:
        conn.close()


def format_listing_anchor(rel_path: str, anchor: str, count: int, max_width: int = 86) -> str:
    lines = read_text(rel_path).splitlines()
    start_idx = next((i for i, ln in enumerate(lines) if anchor in ln), None)
    assert start_idx is not None, f"Anchor {anchor!r} not found in {rel_path}"
    end_idx = min(len(lines), start_idx + count)
    out = []
    for idx in range(start_idx, end_idx):
        raw = lines[idx]
        if len(raw) > max_width:
            raw = raw[: max_width - 3] + "..."
        out.append(f'<span class="ln">{idx + 1:3d}</span>  {html.escape(raw)}')
    return "\n".join(out)


def build_cover_scale_svg(stats: dict) -> str:
    """To-scale figure in mm (viewBox 0 0 166 44) showing LotM Vol. 1 Spoiler-Shield partition."""
    by_chap = stats["lotm_by_chap"]
    total = max(1, stats["lotm_total"])
    x_cur = 6.0
    total_w = 154.0
    rects = []
    labels = []
    for ch in range(1, 8):
        cnt = by_chap.get(ch, 1)
        w = (cnt / total) * total_w
        is_open = ch <= 2
        fill = "#f3efe4" if is_open else "#fbeae8"
        stroke = "#9a6b16" if is_open else "#b9382c"
        rects.append(
            f'<rect x="{x_cur:.2f}" y="12" width="{w - 0.8:.2f}" height="12" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="0.45"/>'
        )
        cx = x_cur + (w - 0.8) / 2.0
        labels.append(
            f'<text x="{cx:.2f}" y="19.3" font-size="3.1" font-family="Bahnschrift, sans-serif" '
            f'fill="#16181a" text-anchor="middle">Ch.{ch} ({cnt})</text>'
        )
        x_cur += w

    split_x = 6.0 + (stats["lotm_open_ch2"] / total) * total_w - 0.4
    return f"""
    <svg viewBox="0 0 166 44" role="img" aria-label="To-scale chunk partition of Lord of the Mysteries Vol. 1 at bookmark Chapter 2.">
      <text x="6" y="7.5" font-size="3.4" font-family="Bahnschrift, sans-serif" font-weight="600" fill="#16181a">
        BOOKMARK = CHAPTER 2 · SQL PRE-FILTER PARTITION ({stats['lotm_total']} CHUNKS TOTAL)
      </text>
      {''.join(rects)}
      {''.join(labels)}
      <line x1="{split_x:.2f}" y1="9" x2="{split_x:.2f}" y2="29" stroke="#16181a" stroke-width="0.6" stroke-dasharray="1.2 0.8"/>
      <text x="6" y="34" font-size="3.0" font-family="Bahnschrift, sans-serif" fill="#9a6b16">
        UNLOCKED TO RETRIEVER: {stats['lotm_open_ch2']} chunks (Ch. 1–2)
      </text>
      <text x="160" y="34" font-size="3.0" font-family="Bahnschrift, sans-serif" fill="#b9382c" text-anchor="end">
        HELD BACK BEFORE SCORING: {stats['lotm_locked_ch2']} chunks (Ch. 3–7)
      </text>
      <line x1="6" y1="38.5" x2="160" y2="38.5" stroke="#b9bec2" stroke-width="0.35"/>
      <text x="6" y="42.3" font-size="2.7" font-family="Cascadia Mono, monospace" fill="#5d6368">
        Scale: 1 unit = 1 mm on A4 (154 mm bar = {stats['lotm_total']} chunks in book_lotm_v1)
      </text>
    </svg>"""


def build_architecture_svg() -> str:
    return """
    <svg viewBox="0 0 516 210" role="img" aria-label="End-to-end architecture: intent and pronoun resolution, SQL pre-filter, parallel BM25 and EmbeddingGemma 2 retrieval, RRF fusion, and grounded LLM generation.">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1L10 5L0 9z" class="ah"/>
        </marker>
      </defs>

      <!-- Row 1: Browser -> FastAPI -> Intent & Reference Router -->
      <rect x="4" y="10" width="114" height="46" class="b"/>
      <text x="61" y="29" class="t" text-anchor="middle">Browser UI (ES6)</text>
      <text x="61" y="43" class="s" text-anchor="middle">Chat · Reader · Lightbox</text>

      <rect x="188" y="10" width="116" height="46" class="b"/>
      <text x="246" y="29" class="t" text-anchor="middle">FastAPI + SSE</text>
      <text x="246" y="43" class="s" text-anchor="middle">Auth · /media · Stream</text>

      <rect x="372" y="10" width="140" height="46" class="b"/>
      <text x="442" y="29" class="t" text-anchor="middle">Intent + Pronoun Router</text>
      <text x="442" y="43" class="s" text-anchor="middle">4 intents · recent book_ids</text>

      <line x1="118" y1="33" x2="186" y2="33" class="w" marker-end="url(#arr)"/>
      <text x="152" y="26" class="l" text-anchor="middle">query + token</text>

      <line x1="304" y1="33" x2="370" y2="33" class="w" marker-end="url(#arr)"/>
      <text x="337" y="26" class="l" text-anchor="middle">last 6 turns</text>

      <!-- Route down to Row 2 -->
      <path d="M442 56 L442 75 L64 75 L64 94" class="w" marker-end="url(#arr)"/>
      <text x="252" y="70" class="l" text-anchor="middle">book_ids scope + user bookmark (if intent = book_rag)</text>

      <!-- Row 2: Pre-filter branching to PARALLEL Sparse BM25 & Dense EmbeddingGemma 2 -> RRF -->
      <rect x="4" y="96" width="122" height="52" fill="#fbeae8" stroke="#b9382c" stroke-width="1.3"/>
      <text x="65" y="116" class="t" text-anchor="middle">SQL Pre-Filter</text>
      <text x="65" y="130" class="s" text-anchor="middle">chap &lt;= bookmark</text>
      <text x="65" y="141" class="s" text-anchor="middle">eligible chunk_ids</text>

      <rect x="184" y="86" width="152" height="32" fill="#f3efe4" stroke="#9a6b16" stroke-width="1.1"/>
      <text x="260" y="101" class="t" text-anchor="middle">Sparse FTS5 BM25</text>
      <text x="260" y="112" class="s" text-anchor="middle">Exact lexical keyword rank</text>

      <rect x="184" y="128" width="152" height="32" fill="#edf2f7" stroke="#2c5282" stroke-width="1.2"/>
      <text x="260" y="143" class="t" text-anchor="middle">EmbeddingGemma 2 (768d)</text>
      <text x="260" y="154" class="s" text-anchor="middle">GPU neural cosine similarity</text>

      <rect x="386" y="96" width="126" height="52" fill="#edf2f7" stroke="#2c5282" stroke-width="1.4"/>
      <text x="449" y="116" class="t" text-anchor="middle">RRF Rank Fusion</text>
      <text x="449" y="130" class="s" text-anchor="middle">0.60 vec + 0.40 bm25</text>
      <text x="449" y="141" class="s" text-anchor="middle">Top-K [C1]..[Ck]</text>

      <line x1="126" y1="112" x2="182" y2="102" class="w" marker-end="url(#arr)"/>
      <line x1="126" y1="130" x2="182" y2="144" class="w" marker-end="url(#arr)"/>
      <line x1="336" y1="102" x2="384" y2="114" class="w" marker-end="url(#arr)"/>
      <line x1="336" y1="144" x2="384" y2="132" class="w" marker-end="url(#arr)"/>

      <!-- Row 3: Grounded Context + Decoder Transformer + SQLite -->
      <path d="M449 148 L449 178 L368 178" class="w" marker-end="url(#arr)"/>
      <text x="410" y="172" class="l" text-anchor="middle">[C1..Ck] + Stage-0</text>

      <rect x="158" y="162" width="208" height="38" class="b bk"/>
      <text x="262" y="178" class="t" text-anchor="middle">Decoder Transformer (Ollama)</text>
      <text x="262" y="191" class="s" text-anchor="middle">llama3 / mistral · Gemini · Extractive</text>

      <line x1="158" y1="181" x2="94" y2="181" class="w" marker-end="url(#arr)"/>
      <text x="126" y="174" class="l" text-anchor="middle">SSE tokens</text>

      <rect x="4" y="164" width="88" height="34" class="b"/>
      <text x="48" y="180" class="t" text-anchor="middle">SQLite WAL</text>
      <text x="48" y="191" class="s" text-anchor="middle">32,759 chunks · 695 pics</text>
    </svg>"""


def build_spoiler_comparison_svg(stats: dict) -> str:
    """Comparison of LotM Vol. 1 retrieval at bookmark Ch. 2 vs Ch. 7."""
    open2 = stats["lotm_open_ch2"]
    locked2 = stats["lotm_locked_ch2"]
    tot = stats["lotm_total"]
    w_unit = 350.0 / max(1, tot)
    w_open2 = open2 * w_unit
    w_locked2 = locked2 * w_unit

    return f"""
    <svg viewBox="0 0 480 118" role="img" aria-label="Spoiler-shield candidate pools for Lord of the Mysteries Vol. 1 at Chapter 2 versus Chapter 7.">
      <text x="0" y="14" class="t">Bookmark = Ch. 2  (query: "Ince Zangwill 0-08")</text>
      <rect x="0" y="21" width="{w_open2:.1f}" height="20" fill="#f3efe4" stroke="#9a6b16" stroke-width="1"/>
      <rect x="{w_open2:.1f}" y="21" width="{w_locked2:.1f}" height="20" fill="#fbeae8" stroke="#b9382c" stroke-width="1"/>
      <text x="{w_open2/2:.1f}" y="34" class="s" text-anchor="middle">{open2} open</text>
      <text x="{w_open2 + w_locked2/2:.1f}" y="34" class="s" text-anchor="middle">{locked2} held back (Ch. 3–7)</text>
      <text x="362" y="34" class="l">Only Ch. 1–2 scored</text>

      <text x="0" y="68" class="t">Bookmark = Ch. 7  (same query, after advancing bookmark)</text>
      <rect x="0" y="75" width="350" height="20" fill="#edf2f7" stroke="#2c5282" stroke-width="1.2"/>
      <text x="175" y="88" class="s" text-anchor="middle">{tot} open (Ch. 1–7) · 0 held back</text>
      <text x="362" y="88" class="l">Ch. 7 [C1] cited</text>

      <text x="0" y="112" class="s">Pool widths match chunk count ({tot} chunks = 350 px). Locked chapters also return images: [].</text>
    </svg>"""


def build_eval_scores_svg() -> str:
    """To-scale cosine similarity chart (0.0 to 1.0) from live EmbeddingGemma 2 tests."""
    rows = [
        ("Paraphrase EN → Jungle Book Ch.1", OBS_COSINE_PARA_TOP1, "#2c5282"),
        ("Khmer → Indo-China / Cambodia Vol.2 Ch.2", OBS_COSINE_KHMER_TOP1, "#9a6b16"),
        ("Khmer → Indo-China / Cambodia Vol.1 Ch.16", OBS_COSINE_KHMER_TOP2, "#9a6b16"),
    ]
    bar_x = 188.0
    max_w = 240.0
    parts = []
    # Axis ticks at 0.0, 0.25, 0.50, 0.75, 1.00
    for tick in (0.0, 0.25, 0.50, 0.75, 1.00):
        tx = bar_x + tick * max_w
        parts.append(f'<line x1="{tx:.1f}" y1="14" x2="{tx:.1f}" y2="92" stroke="#dfe2e4" stroke-width="0.8"/>')
        parts.append(f'<text x="{tx:.1f}" y="103" class="l" text-anchor="middle">{tick:.2f}</text>')

    for idx, (label, score, col) in enumerate(rows):
        y = 20 + idx * 24
        bw = score * max_w
        parts.append(f'<text x="180" y="{y + 11}" class="s" text-anchor="end">{html.escape(label)}</text>')
        parts.append(f'<rect x="{bar_x}" y="{y}" width="{bw:.1f}" height="15" fill="{col}" opacity="0.86"/>')
        parts.append(f'<text x="{bar_x + bw + 6:.1f}" y="{y + 11}" class="t">{score:.4f}</text>')

    parts.append('<text x="308" y="115" class="s" text-anchor="middle">Cosine similarity on L2-normalized 768-dim EmbeddingGemma 2 vectors (mode=semantic)</text>')
    return f'<svg viewBox="0 0 480 120" role="img" aria-label="Observed EmbeddingGemma 2 cosine similarity scores for paraphrase and Khmer queries.">{"".join(parts)}</svg>'


def render_html(files: dict[str, str], stats: dict) -> str:
    cover_svg = build_cover_scale_svg(stats)
    arch_svg = build_architecture_svg()
    spoiler_svg = build_spoiler_comparison_svg(stats)
    eval_svg = build_eval_scores_svg()

    embed_src = format_listing_anchor("backend/app/rag/embeddings.py", "def _ollama_embed_batch(", 36)
    retriever_src = format_listing_anchor("backend/app/rag/retriever.py", "k_rrf = 60.0", 42)
    chatbot_src = format_listing_anchor("backend/app/rag/chatbot.py", "def _resolve_referenced_books(", 29)

    words_millions = f"{stats['total_words'] / 1_000_000:.2f}"

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>The Fog Library — System Architecture &amp; ML Models Report (2nd Ed.)</title>
<style>
:root {{
  --ink: #16181a; --soft: #5d6368; --rule: #b9bec2; --faint: #dfe2e4;
  --locked: #b9382c; --open: #9a6b16; --used: #2c5282;
  --display: Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif;
  --text: "Sitka Text", Cambria, Georgia, serif;
  --mono: "Cascadia Mono", Consolas, monospace;
  -webkit-print-color-adjust: exact; print-color-adjust: exact;
}}
@page {{
  size: A4;
  margin: 21mm 22mm 23mm 22mm;
  @top-left {{ content: "THE FOG LIBRARY"; font: 7pt Bahnschrift; letter-spacing: .09em; color: #5d6368; }}
  @top-right {{ content: "SYSTEM & ML ENGINE REPORT"; font: 7pt Bahnschrift; letter-spacing: .09em; color: #5d6368; }}
  @bottom-right {{ content: counter(page); font: 9pt Bahnschrift; color: #16181a; }}
}}
@page cover {{
  margin: 0;
  @top-left {{ content: none }}
  @top-right {{ content: none }}
  @bottom-right {{ content: none }}
}}
* {{ box-sizing: border-box; }}
html {{ background: #fff; }}
body {{ margin: 0; font: 9.7pt/1.46 var(--text); color: var(--ink); background: #fff; hyphens: manual; }}

.cover {{ page: cover; height: 297mm; padding: 22mm; position: relative; break-after: page; }}
.cover .kicker {{ font: 600 8.5pt var(--display); letter-spacing: .14em; text-transform: uppercase; color: var(--soft); }}
.cover h1 {{ font: 600 35pt/1.04 var(--display); font-stretch: 84%; margin: 26mm 0 5mm; letter-spacing: -.005em; }}
.cover .sub {{ font: italic 12pt/1.42 var(--text); max-width: 132mm; margin: 0; color: #2a2e33; }}
.cover .scale {{ margin-top: 22mm; }}
.cover .scale p {{ font: 8pt/1.4 var(--display); color: var(--soft); margin: 2.5mm 0 0 1.5mm; max-width: 142mm; }}
.titleblock {{
  position: absolute; left: 22mm; right: 22mm; bottom: 22mm;
  display: grid; grid-template-columns: repeat(4, 1fr);
  border-top: .9pt solid var(--ink); border-left: .5pt solid var(--ink);
}}
.titleblock div {{
  border-right: .5pt solid var(--ink); border-bottom: .5pt solid var(--ink);
  padding: 1.6mm 2.2mm 2mm; font: 600 9.1pt/1.3 var(--display); min-height: 12.5mm;
}}
.titleblock .wide {{ grid-column: span 2; }}
.titleblock span {{
  display: block; font: 6.5pt var(--display); letter-spacing: .1em;
  text-transform: uppercase; color: var(--soft); margin-bottom: .8mm;
}}

main {{ padding-left: 46mm; }}
h1.sec {{
  display: grid; grid-template-columns: 40mm 1fr; column-gap: 6mm;
  margin: 5.5mm 0 2.4mm -46mm; padding-top: 2mm;
  border-top: .9pt solid var(--ink);
  font: 600 17pt/1.1 var(--display); font-stretch: 86%;
  break-after: avoid; text-wrap: balance;
}}
h1.sec:first-child {{ margin-top: 0; }}
h1.sec .n {{ font-weight: 300; color: var(--soft); }}
h1.brk {{ break-before: page; margin-top: 0; }}
h2 {{ font: 600 10.2pt/1.3 var(--display); letter-spacing: .01em; margin: 4mm 0 1.2mm; break-after: avoid; }}
p {{ margin: 0 0 1.9mm; orphans: 3; widows: 3; }}
ol {{ margin: 0 0 2.4mm; padding-left: 5.5mm; }}
ol li {{ margin-bottom: 1.0mm; padding-left: 1mm; }}
code, .m {{ font: .85em var(--mono); }}

figure {{
  display: grid; grid-template-columns: 40mm 1fr; column-gap: 6mm;
  margin: 3.2mm 0 3.8mm -46mm; break-inside: avoid; align-items: start;
}}
figcaption {{
  font: 7.7pt/1.38 var(--display); color: var(--soft);
  padding-top: 1.2mm; border-top: .5pt solid var(--rule);
}}
figcaption b {{
  display: block; color: var(--ink); font-weight: 600;
  letter-spacing: .04em; text-transform: uppercase; font-size: 7pt; margin-bottom: .6mm;
}}
svg {{ display: block; width: 100%; height: auto; overflow: visible; }}
svg text {{ font-family: var(--display); fill: var(--ink); }}
.t {{ font-size: 9.8px; font-weight: 600; }}
.s {{ font-size: 8.2px; fill: var(--soft); }}
.l {{ font-size: 7.9px; fill: var(--soft); }}
.b {{ fill: #fff; stroke: var(--ink); stroke-width: 1; }}
.bk {{ stroke-width: 2; }}
.w {{ stroke: var(--ink); stroke-width: 1; fill: none; }}
.ah {{ fill: var(--ink); }}

table {{
  width: 100%; border-collapse: collapse;
  font: 8.1pt/1.35 var(--display); font-variant-numeric: tabular-nums;
  border-top: .9pt solid var(--ink); border-bottom: .9pt solid var(--ink);
}}
th {{
  text-align: left; font-weight: 600; padding: 1.2mm 2.5mm 1.2mm 0;
  border-bottom: .5pt solid var(--ink); vertical-align: bottom;
}}
td {{ padding: 1.15mm 2.5mm 1.15mm 0; border-top: .5pt solid var(--faint); vertical-align: top; }}
tbody tr:first-child td {{ border-top: 0; }}
td:first-child {{ white-space: nowrap; }}
table.wrap td:first-child {{ white-space: normal; }}

pre {{ font: 7.0pt/1.3 var(--mono); margin: 0; white-space: pre; }}
pre.src {{ margin: 1.8mm 0 4.2mm -46mm; }}
.ln {{ color: #9aa0a5; }}
.nb {{ white-space: nowrap; }}
</style></head>
<body>

<section class="cover">
  <div class="kicker">Advance Data Science · Updated ML Engine &amp; Architecture Report</div>
  <h1>The Fog Library</h1>
  <p class="sub">Spoiler-safe Hybrid RAG powered by local EmbeddingGemma&nbsp;2 neural embeddings, parallel FTS5 BM25 keyword scoring, multi-turn grounded dialogue, and an illustrated {stats['books']}-book archive.</p>
  <div class="scale">
    {cover_svg}
    <p>Figure C1. Exact chunk partition in <i>Lord of the Mysteries, Vol.&nbsp;1</i> when the reader bookmark is at Chapter&nbsp;2. Chapters&nbsp;3–7 stay blocked inside SQL before sparse BM25 or dense EmbeddingGemma&nbsp;2 scoring runs.</p>
  </div>
  <div class="titleblock">
    <div class="wide"><span>Prepared by</span>Heng Panhavuth</div>
    <div class="wide"><span>Programme</span>Data Science &amp; AI Engineering (CAMTECH)</div>
    <div><span>Dense Encoder</span>EmbeddingGemma&nbsp;2 ({stats['emb_dim']}d)</div>
    <div><span>Hybrid Fusion</span>BM25 + Cosine + RRF</div>
    <div><span>Live Corpus</span>{stats['books']}&nbsp;books · {stats['chunks']:,}&nbsp;chunks</div>
    <div><span>Updated</span>December 2026</div>
  </div>
</section>

<main>
<h1 class="sec"><span class="n">1</span><span>System architecture and request flow</span></h1>
<p>The Fog Library uses a modular <b>Retrieval-Augmented Generation (RAG)</b> design where search and language generation stay cleanly separated. Keeping retrieval separate ensures that every answer from the chatbot is backed by real book passages and strictly bounded by the reader's current chapter bookmark. The browser runs zero-build ES6 modules behind a <code>scrypt</code> login gate, while FastAPI orchestrates SQLite retrieval, media serving, and local GPU inference.</p>
<p>When a reader sends a prompt over Server-Sent Events (<code>POST /api/chat/conversations/{{id}}/messages/stream</code>), the request passes through a four-way <b>intent classifier</b> before any search runs. Reading-status questions (<code>reading_progress</code>) inspect user bookmarks directly; stage-0 overview questions (<code>book_overview</code>) read safe back-cover blurbs so unread books can still be introduced without spoilers; recommendation requests (<code>chat_discovery</code>) rank library metadata without triggering noisy passage retrieval; and factual questions (<code>book_rag</code>) resolve book titles or follow-up pronouns (such as "these" or "those") against the previous turns before running Hybrid RAG.</p>

<figure>
  <figcaption><b>Figure 1</b>Full ML pipeline from browser composer through intent and pronoun routing, hard SQL pre-filtering, parallel sparse and dense scoring, RRF rank fusion, and grounded LLM streaming. Not to scale.</figcaption>
  {arch_svg}
</figure>

<h1 class="sec"><span class="n">2</span><span>Corpus, chunking, and image pipeline</span></h1>
<p>The live SQLite archive (<code>data/fog_library.db</code>, {stats['db_mb']}&nbsp;MB) holds <b>{stats['books']}&nbsp;books</b>, <b>{stats['chapters']:,}&nbsp;chapters</b>, and <b>{words_millions}&nbsp;million words</b>. Rather than using placeholder text across the shelf, <b>{stats['gutenberg_books']}&nbsp;titles</b> are full public-domain Project Gutenberg editions (1,396 chapters), while the remaining <b>{stats['study_books']}&nbsp;titles</b> are short original study companions—specifically <i>Lord of the Mysteries, Vol.&nbsp;1</i> (summarized cleanly because the novel is under copyright) and three compact technical handbooks on Data Science, Transformers, and Quantitative Finance.</p>
<p>Every chapter is segmented by <code>chunk_chapter()</code> into {CHUNK_TARGET_WORDS}-word passages with a {CHUNK_OVERLAP_WORDS}-word sliding overlap, snapping breaks to sentence-ending punctuation inside a 25-word lookback window. Each chunk saves exact <code>char_start</code> and <code>char_end</code> character offsets so clicking an inline citation badge (<code>[C1]</code>) scrolls and highlights the source passage inside the reader without shifting prose layout.</p>
<p>The library also extracts, stores, and renders real book pictures. A dedicated <code>chapter_images</code> table stores {stats['chapter_images']}&nbsp;downloaded public-domain illustrations across {stats['illustrated_books']}&nbsp;Gutenberg books (plus embedded PNG/JPEG pictures automatically extracted from uploaded PDFs via <code>pypdf</code> and <code>pillow</code>, up to {MAX_PDF_IMAGES}&nbsp;images per PDF, and manual per-chapter uploads). Images are interleaved cleanly via <code>placement_ratio</code> without disturbing character offsets, zoomable in a lightbox, and blocked when a chapter is locked by Spoiler Shield.</p>

<figure class="tbl">
  <figcaption><b>Table 1</b>SQLite WAL persistence schema in <code>data/fog_library.db</code> (foreign keys enabled).</figcaption>
  <table class="wrap">
    <thead><tr><th>Table</th><th>Key / Index</th><th>Stored State</th></tr></thead>
    <tbody>
      <tr><td><code>users</code>, <code>sessions</code></td><td><code>id</code>, <code>token</code></td><td>Salted password hashes (<span class="nb">scrypt n={SCRYPT_N}</span>, r={SCRYPT_R}, p={SCRYPT_P}) and {SESSION_TTL_DAYS}-day session tokens.</td></tr>
      <tr><td><code>books</code>, <code>chapters</code></td><td><code>id</code>, <code>(book_id, chapter_number)</code></td><td>Metadata, cover URL, synopsis, cleaned chapter text, and word counts.</td></tr>
      <tr><td><code>chapter_images</code></td><td><code>idx_chapter_images_chapter</code></td><td><code>image_url</code> (<code>/media/...</code>), captions, page numbers, and <code>placement_ratio</code>.</td></tr>
      <tr><td><code>chunks</code></td><td><code>idx_chunks_book_chap</code></td><td>{stats['chunks']:,}&nbsp;overlapping spans, exact char offsets, and {stats['emb_dim']}-dim float32 BLOBs ({stats['matrix_mb']}&nbsp;MB RAM).</td></tr>
      <tr><td><code>chunks_fts</code></td><td>FTS5 virtual table</td><td>Inverted lexical index using <code>unicode61 remove_diacritics 2</code> tokenization.</td></tr>
      <tr><td><code>reading_progress</code>, <code>meta</code></td><td><code>(user_id, book_id)</code></td><td>Per-user spoiler bookmarks, last read timestamp, and active <code>embed_model</code> key.</td></tr>
    </tbody>
  </table>
</figure>

<h1 class="sec"><span class="n">3</span><span>Hybrid retrieval: sparse BM25 + dense EmbeddingGemma 2</span></h1>
<p>A common question is whether full-text search scans the dense vector or runs after it. In this engine, <b>FTS5 BM25 and EmbeddingGemma&nbsp;2 run in parallel on the same pre-filtered chunks</b>, never sequentially. First, <code>search_library()</code> filters chunks in SQL so only books matching the active scope (single <code>book_id</code> or multi-turn <code>book_ids</code>) and chapters at or below the user's bookmark become eligible. From that unlocked pool, two independent retrievers produce ranked candidate lists.</p>
<p><b>Branch A — Sparse Lexical Retrieval (BM25):</b> SQLite FTS5 matches exact normalized words and proper names (with <code>title</code> weighted 2.0 and <code>content</code> 1.0). Because SQLite returns negative BM25 values where more negative means stronger overlap, the retriever inverts them via <code>max(0.001, -raw_bm25)</code>. Query sanitization removes stopwords and FTS reserved words so Khmer script or punctuation never triggers syntax errors.</p>
<p><b>Branch B — Dense Neural Semantic Retrieval (EmbeddingGemma&nbsp;2):</b> Replaces the earlier classical TF-IDF + SVD baseline with Google's local bi-encoder Transformer <code>embeddinggemma-2:latest</code> served on GPU by Ollama. Chunks are embedded once with the document prompt <code>"title: none | text: ..."</code> and stored as {stats['emb_dim']}-dimensional <code>float32</code> vectors ({stats['matrix_mb']}&nbsp;MB total). At search time, the query is encoded with the asymmetric retrieval prompt <code>"task: search result | query: ..."</code>, L2-normalized, and scored against eligible chunk vectors via a single NumPy matrix dot product (cosine similarity). Because EmbeddingGemma&nbsp;2 supports <b>Matryoshka Representation Learning (MRL)</b>, truncating vectors via <code>FOG_EMBEDDING_DIM</code> stays supported with simple re-normalization.</p>
<p>Finally, <b>Reciprocal Rank Fusion (RRF)</b> merges both rankings by rank position rather than raw uncalibrated score magnitudes: <code>RRF(d) = {RRF_W_VEC:.2f}/({RRF_K} + r_vec) + {RRF_W_BM25:.2f}/({RRF_K} + r_bm25)</code>, plus a <code>{RRF_TITLE_BOOST}</code> tie-breaker when query tokens appear in a book or chapter title. Combining sparse and dense signals handles both exact names (<code>"Ince Zangwill"</code>) and meaning-based or cross-lingual Khmer queries.</p>

<figure>
  <figcaption><b>Figure 2</b>Spoiler-Shield pre-filtering on <i>Lord of the Mysteries, Vol.&nbsp;1</i>. Changing the bookmark immediately widens the eligible candidate pool while hiding locked text, glossary entries, and images.</figcaption>
  {spoiler_svg}
</figure>

<h1 class="sec"><span class="n">4</span><span>ML models and hallucination control</span></h1>
<p>The architecture assigns distinct jobs to two Transformer families: a lightweight <b>encoder/bi-encoder</b> creates fixed {stats['emb_dim']}-dim semantic vectors for fast similarity search, while a larger <b>decoder-only causal Transformer</b> (such as local <code>llama3:latest</code> or <code>mistral:latest</code>) reads retrieved passages and writes natural dialogue. If Ollama is unreachable, the embedder degrades gracefully to <code>local-tfidf-svd</code> and the generator falls back to an offline extractive sentence scorer.</p>
<p>Two prompt-grounding safeguards eliminate common small-LLM failure modes in multi-turn chat. First, discovery mode no longer injects unrelated RAG chunks and instructs the LLM to recommend strictly from real bookshelf entries (preventing fabricated outside titles). Second, <code>_resolve_referenced_books()</code> resolves follow-up pronouns against recent turns and passes <code>book_ids</code> to SQL pre-filtering, while unscoped catalog searches ignore generic tokens such as <code>"character"</code> or <code>"protagonist"</code> so unrelated book characters cannot leak into the context.</p>

<figure class="tbl">
  <figcaption><b>Table 2</b>Active ML models, fusion parameters, and fallback algorithms in the current engine.</figcaption>
  <table class="wrap">
    <thead><tr><th>ML Role</th><th>Model / Algorithm</th><th>Configuration &amp; Purpose</th></tr></thead>
    <tbody>
      <tr><td>Dense bi-encoder (primary)</td><td><code>embeddinggemma-2:latest</code></td><td>Local Ollama <code>/api/embed</code>; {stats['emb_dim']}-dim L2-norm vectors; {OBS_VRAM_MB}&nbsp;MB VRAM (100% GPU); MRL-ready.</td></tr>
      <tr><td>Dense fallbacks</td><td><code>fastembed</code> / <code>TF-IDF+SVD</code></td><td>Automatic offline fallback (word 1–2 + char 3–5 n-grams projected by <code>TruncatedSVD</code>).</td></tr>
      <tr><td>Sparse ranker</td><td>SQLite FTS5 BM25</td><td>Inverted index; <code>unicode61</code> tokenizer; title weight 2.0, content weight 1.0.</td></tr>
      <tr><td>Rank fusion</td><td>Reciprocal Rank Fusion</td><td>Weight {RRF_W_VEC:.2f} neural + {RRF_W_BM25:.2f} BM25, smoothing <span class="nb">k = {RRF_K}</span>, title boost {RRF_TITLE_BOOST}.</td></tr>
      <tr><td>Decoder LLM (primary)</td><td>Ollama Transformers</td><td>Local <code>llama3:latest</code>, <code>mistral:latest</code>, <code>llama3-groq-tool-use:latest</code>; {CHAT_HISTORY_WINDOW}-turn window.</td></tr>
      <tr><td>Cloud &amp; offline chat</td><td><code>{GEMINI_MODEL}</code> / Extractive</td><td>Optional user-key cloud APIs, plus deterministic sentence-scoring offline fallback.</td></tr>
    </tbody>
  </table>
</figure>

<h1 class="sec"><span class="n">5</span><span>Verification, live benchmarks, and limitations</span></h1>
<p>All {stats['chunks']:,}&nbsp;chunks in <code>data/fog_library.db</code> were re-embedded cleanly with <code>embeddinggemma-2:latest</code> on the laptop's NVIDIA RTX&nbsp;4050 GPU in <b>{OBS_REEMBED_SECS}&nbsp;seconds</b> ({OBS_REEMBED_RATE}&nbsp;chunks/s, batch size {OLLAMA_BATCH_SIZE}). After the final code edit (commit <code>b2a4771</code>), all {OBS_PYTEST_PASSED}&nbsp;<code>pytest</code> integration tests passed in {OBS_PYTEST_SECS}&nbsp;s (with external Ollama/ONNX calls mocked via <code>FOG_DISABLE_OLLAMA_EMBED=1</code> for deterministic CI speed), alongside live HTTP checks on port&nbsp;8765 verifying GPU semantic retrieval, multi-turn <code>llama3:latest</code> grounding, and chapter image serving.</p>

<figure>
  <figcaption><b>Figure 3</b>Observed live EmbeddingGemma&nbsp;2 cosine similarities on <code>data/fog_library.db</code> across an English paraphrase query (no character-name keywords) and a cross-lingual Khmer query.</figcaption>
  {eval_svg}
</figure>

<figure class="tbl">
  <figcaption><b>Table 3</b>Observed checks executed on the current codebase (commits <code>18a649d</code>–<code>b2a4771</code>).</figcaption>
  <table class="wrap">
    <thead><tr><th>Check</th><th>Target &amp; Method</th><th>Observed Outcome</th></tr></thead>
    <tbody>
      <tr><td>Corpus re-embedding</td><td><code>scripts/reembed_corpus.py</code> (RTX&nbsp;4050)</td><td>{stats['chunks']:,}/{stats['chunks']:,}&nbsp;chunks embedded @ 768d in {OBS_REEMBED_SECS}&nbsp;s ({OBS_REEMBED_RATE}&nbsp;chunks/s; <code>531&nbsp;MB</code> VRAM).</td></tr>
      <tr><td>Semantic &amp; Khmer RAG</td><td>Live Uvicorn <code>:8765</code> + <code>embeddinggemma-2</code></td><td>Paraphrase top-1 <b>The Jungle Book Ch.&nbsp;1</b> ({OBS_COSINE_PARA_TOP1:.4f}); Khmer top-1 <b>Cambodia/Indo-China</b> ({OBS_COSINE_KHMER_TOP1:.4f}).</td></tr>
      <tr><td>Multi-turn grounding</td><td>Live 2-turn SSE with <code>llama3:latest</code></td><td>Fantasy discovery suggested real DB books only; follow-up scoped cleanly to Turn&nbsp;1 book.</td></tr>
      <tr><td>Picture &amp; media pipeline</td><td>Live Uvicorn <code>:8765</code> + Gutenberg script</td><td>{stats['chapter_images']}&nbsp;pictures across {stats['illustrated_books']}&nbsp;books verified HTTP&nbsp;200 via <code>/media/...</code>; PDF extraction tested.</td></tr>
      <tr><td>Automated test suite</td><td><code>.\\.venv\\Scripts\\python.exe -m pytest -v</code></td><td><b>{OBS_PYTEST_PASSED}&nbsp;passed</b> in {OBS_PYTEST_SECS}&nbsp;s (covers RAG, Spoiler Shield, PDF images, multi-turn scoping, Ollama mock).</td></tr>
    </tbody>
  </table>
</figure>

<p>Two practical boundaries remain for future work. First, semantic quality was verified on targeted paraphrase, Khmer, and Spoiler-Shield test cases rather than a formal annotated gold dataset computing Recall@k or Mean Reciprocal Rank (MRR). Second, while <code>embeddinggemma-2</code> supports multimodal image-and-text vectors, the {stats['chapter_images']}&nbsp;stored illustrations are currently served cleanly in the reader and gated by Spoiler Shield rather than embedded as searchable image vectors.</p>

<h1 class="sec brk"><span class="n">6</span><span>Selected engine source listings</span></h1>
<p>The listings below are read directly from the live Python files at build time: batched Ollama <code>/api/embed</code> inference with MRL truncation in <code>embeddings.py</code>, dual sparse/dense RRF retrieval in <code>retriever.py</code>, and multi-turn pronoun resolution in <code>chatbot.py</code>.</p>

<h2>Listing 1 — Ollama EmbeddingGemma 2 batched inference (embeddings.py)</h2>
<pre class="src">{embed_src}</pre>

<h2>Listing 2 — Parallel FTS5 BM25 + Dense Cosine RRF Fusion (retriever.py)</h2>
<pre class="src">{retriever_src}</pre>

<h2>Listing 3 — Multi-turn book &amp; pronoun resolver (chatbot.py)</h2>
<pre class="src">{chatbot_src}</pre>

</main>
</body></html>
"""


def find_browser() -> str:
    for b in BROWSERS:
        p = Path(b)
        if p.is_file():
            return str(p)
        found = shutil.which(b)
        if found:
            return found
    sys.exit("No Chrome or Edge executable found for PDF printing.")


def main() -> None:
    files = assert_constants()
    stats = query_live_db_stats()

    HTML_OUT.write_text(render_html(files, stats), encoding="utf-8")
    browser = find_browser()
    subprocess.run(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={PDF_OUT.resolve()}",
            HTML_OUT.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
        timeout=180,
    )

    pages = PdfReader(str(PDF_OUT)).pages
    full_text = re.sub(r"\s+", " ", "".join((p.extract_text() or "") for p in pages))
    required = [
        "The Fog Library",
        "Heng Panhavuth",
        "embeddinggemma-2",
        "Reciprocal Rank Fusion",
        "llama3:latest",
        "16 passed",
        "32,759",
    ]
    forbidden = ["AIza", "sk-", "TODO", "Traceback", "10 passed"]
    for req in required:
        assert req in full_text, f"Missing required text in PDF: {req!r}"
    for forb in forbidden:
        assert forb not in full_text, f"Forbidden text found in PDF: {forb!r}"

    PNG_DIR.mkdir(parents=True, exist_ok=True)
    for old_png in PNG_DIR.glob("page*.png"):
        old_png.unlink()

    doc = pymupdf.open(str(PDF_OUT))
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=130)
        pix.save(str(PNG_DIR / f"page{i + 1:02d}.png"))

    print(f"Built {PDF_OUT} ({len(pages)} pages, {len(doc)} PNGs rendered in {PNG_DIR})")


if __name__ == "__main__":
    main()
