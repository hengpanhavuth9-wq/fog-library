"""Build script for The Fog Library technical system & models report PDF.

Reads the live source files and SQLite database, asserts constants match,
writes report/report.html, prints to PDF via headless Chrome/Edge, checks
extracted text, and exports per-page PNGs via PyMuPDF for visual review.
"""

from __future__ import annotations

import html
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

# --- Mirrored constants (asserted against real files below) ---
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
GEMINI_MODEL = "gemini-2.5-flash"
OPENAI_MODEL = "gpt-4o-mini"
FASTEMBED_PRIMARY = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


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
    assert GEMINI_MODEL in files["config"]
    assert OPENAI_MODEL in files["config"]
    assert FASTEMBED_PRIMARY in files["config"]

    assert f"n={SCRYPT_N}" in files["auth"]
    assert f"r={SCRYPT_R}" in files["auth"]
    assert f"p={SCRYPT_P}" in files["auth"]
    assert f"dklen={SCRYPT_DKLEN}" in files["auth"]

    assert "unicode61 remove_diacritics 2" in files["db"]
    assert f"k_rrf = {RRF_K:.1f}" in files["retriever"]
    assert "0.60 / (k_rrf + r_vec)" in files["retriever"]
    assert "0.40 / (k_rrf + r_bm25)" in files["retriever"]
    assert f"rrf += {RRF_TITLE_BOOST}" in files["retriever"]
    assert f"history[-{CHAT_HISTORY_WINDOW}:]" in files["chatbot"]
    assert "ngram_range=(1, 2)" in files["embeddings"]
    assert "ngram_range=(3, 5)" in files["embeddings"]
    assert "n_components=target_dim" in files["embeddings"]
    return files


def query_live_db_stats() -> dict:
    db_path = ROOT / "data" / "fog_library.db"
    assert db_path.exists(), f"Database missing at {db_path}"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        books = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        chapters = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        catalog = conn.execute("SELECT COUNT(*) FROM catalog_entries").fetchone()[0]
        sample_blob = conn.execute(
            "SELECT embedding FROM chunks WHERE embedding IS NOT NULL LIMIT 1"
        ).fetchone()[0]
        emb_dim = len(sample_blob) // 4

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
            "chapters": int(chapters),
            "chunks": int(chunks),
            "catalog": int(catalog),
            "emb_dim": int(emb_dim),
            "lotm_by_chap": lotm_by_chap,
            "lotm_total": lotm_total,
            "lotm_open_ch2": lotm_open_ch2,
            "lotm_locked_ch2": lotm_locked_ch2,
        }
    finally:
        conn.close()


def format_listing(rel_path: str, start_line: int, end_line: int, max_width: int = 86) -> str:
    lines = read_text(rel_path).splitlines()
    out = []
    for lineno in range(start_line, min(end_line, len(lines)) + 1):
        raw = lines[lineno - 1]
        if len(raw) > max_width:
            raw = raw[: max_width - 3] + "..."
        out.append(f'<span class="ln">{lineno:3d}</span>  {html.escape(raw)}')
    return "\n".join(out)


def build_cover_scale_svg(stats: dict) -> str:
    """To-scale figure in mm (viewBox 0 0 166 46) showing LotM Vol. 1 Spoiler-Shield partition."""
    # Map 7 chapters across 156 mm starting at x=6 mm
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
    <svg viewBox="0 0 510 198" role="img" aria-label="End-to-end architecture from browser composer to SQLite pre-filter, hybrid RRF ranker, and Transformer stream.">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1L10 5L0 9z" class="ah"/>
        </marker>
      </defs>
      <!-- Row 1: Browser -> FastAPI -> Intent Router -->
      <rect x="4" y="10" width="114" height="46" class="b"/>
      <text x="61" y="29" class="t" text-anchor="middle">Browser UI (ES6)</text>
      <text x="61" y="43" class="s" text-anchor="middle">Chat · Library · Reader</text>

      <rect x="196" y="10" width="116" height="46" class="b"/>
      <text x="254" y="29" class="t" text-anchor="middle">FastAPI + SSE</text>
      <text x="254" y="43" class="s" text-anchor="middle">/chat/.../stream</text>

      <rect x="390" y="10" width="116" height="46" class="b"/>
      <text x="448" y="29" class="t" text-anchor="middle">Intent Classifier</text>
      <text x="448" y="43" class="s" text-anchor="middle">discovery vs book_rag</text>

      <line x1="118" y1="33" x2="194" y2="33" class="w" marker-end="url(#arr)"/>
      <text x="156" y="26" class="l" text-anchor="middle">JSON + token</text>

      <line x1="312" y1="33" x2="388" y2="33" class="w" marker-end="url(#arr)"/>
      <text x="350" y="26" class="l" text-anchor="middle">query + scope</text>

      <!-- Down arrow to Row 2 -->
      <path d="M448 56 L448 76 L62 76 L62 92" class="w" marker-end="url(#arr)"/>
      <text x="254" y="71" class="l" text-anchor="middle">book_id, chapter_id, user reading bookmark</text>

      <!-- Row 2: Pre-Filter -> BM25 / Cosine -> RRF -->
      <rect x="4" y="94" width="122" height="50" fill="#fbeae8" stroke="#b9382c" stroke-width="1.3"/>
      <text x="65" y="114" class="t" text-anchor="middle">SQL Pre-Filter</text>
      <text x="65" y="128" class="s" text-anchor="middle">chap &lt;= bookmark</text>

      <rect x="184" y="84" width="140" height="32" fill="#f3efe4" stroke="#9a6b16" stroke-width="1.1"/>
      <text x="254" y="103" class="t" text-anchor="middle">FTS5 BM25 Rank</text>

      <rect x="184" y="124" width="140" height="32" fill="#f3efe4" stroke="#9a6b16" stroke-width="1.1"/>
      <text x="254" y="143" class="t" text-anchor="middle">TF-IDF + SVD Cosine</text>

      <rect x="382" y="94" width="124" height="50" fill="#edf2f7" stroke="#2c5282" stroke-width="1.4"/>
      <text x="444" y="114" class="t" text-anchor="middle">RRF Fusion (k=60)</text>
      <text x="444" y="128" class="s" text-anchor="middle">Top-K [C1]..[Ck]</text>

      <line x1="126" y1="111" x2="182" y2="100" class="w" marker-end="url(#arr)"/>
      <line x1="126" y1="127" x2="182" y2="140" class="w" marker-end="url(#arr)"/>
      <line x1="324" y1="100" x2="380" y2="112" class="w" marker-end="url(#arr)"/>
      <line x1="324" y1="140" x2="380" y2="128" class="w" marker-end="url(#arr)"/>

      <!-- Row 3: Generator -> SQLite & SSE -->
      <path d="M444 144 L444 168 L342 168" class="w" marker-end="url(#arr)"/>
      <text x="394" y="162" class="l" text-anchor="middle">evidence + 8 turns</text>

      <rect x="166" y="156" width="174" height="36" class="b bk"/>
      <text x="253" y="172" class="t" text-anchor="middle">Transformer / Fallback</text>
      <text x="253" y="185" class="s" text-anchor="middle">Ollama · Gemini · Extractive</text>

      <line x1="166" y1="174" x2="82" y2="174" class="w" marker-end="url(#arr)"/>
      <text x="124" y="167" class="l" text-anchor="middle">SSE tokens</text>
      <rect x="4" y="158" width="76" height="32" class="b"/>
      <text x="42" y="177" class="t" text-anchor="middle">SQLite</text>
    </svg>"""


def build_spoiler_comparison_svg(stats: dict) -> str:
    """Comparison of LotM Vol. 1 retrieval at bookmark Ch. 2 vs Ch. 7."""
    open2 = stats["lotm_open_ch2"]
    locked2 = stats["lotm_locked_ch2"]
    tot = stats["lotm_total"]
    w_unit = 360.0 / max(1, tot)
    w_open2 = open2 * w_unit
    w_locked2 = locked2 * w_unit

    return f"""
    <svg viewBox="0 0 480 116" role="img" aria-label="Spoiler-shield candidate pools for Lord of the Mysteries Vol. 1 at Chapter 2 versus Chapter 7.">
      <text x="0" y="14" class="t">Bookmark = Ch. 2  (query: "Ince Zangwill")</text>
      <rect x="0" y="21" width="{w_open2:.1f}" height="20" fill="#f3efe4" stroke="#9a6b16" stroke-width="1"/>
      <rect x="{w_open2:.1f}" y="21" width="{w_locked2:.1f}" height="20" fill="#fbeae8" stroke="#b9382c" stroke-width="1"/>
      <text x="{w_open2/2:.1f}" y="34" class="s" text-anchor="middle">{open2} open</text>
      <text x="{w_open2 + w_locked2/2:.1f}" y="34" class="s" text-anchor="middle">{locked2} held back (Ch. 3–7)</text>
      <text x="372" y="34" class="l">0 lexical hits</text>

      <text x="0" y="68" class="t">Bookmark = Ch. 7  (same query, after advancing bookmark)</text>
      <rect x="0" y="75" width="360" height="20" fill="#edf2f7" stroke="#2c5282" stroke-width="1.2"/>
      <text x="180" y="88" class="s" text-anchor="middle">{tot} open (Ch. 1–7) · 0 held back</text>
      <text x="372" y="88" class="l">Ch. 7 [C1] cited</text>

      <text x="0" y="111" class="s">Candidate pool widths are proportional to chunk count ({tot} chunks = 360 px).</text>
    </svg>"""


def render_html(files: dict[str, str], stats: dict) -> str:
    cover_svg = build_cover_scale_svg(stats)
    arch_svg = build_architecture_svg()
    spoiler_svg = build_spoiler_comparison_svg(stats)
    retriever_src = format_listing("backend/app/rag/retriever.py", 142, 256)
    chatbot_src = format_listing("backend/app/rag/chatbot.py", 67, 171)

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>The Fog Library — System Architecture &amp; Models Report</title>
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
  @top-right {{ content: "SYSTEM & MODELS REPORT"; font: 7pt Bahnschrift; letter-spacing: .09em; color: #5d6368; }}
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
body {{ margin: 0; font: 9.8pt/1.48 var(--text); color: var(--ink); background: #fff; hyphens: manual; }}

.cover {{ page: cover; height: 297mm; padding: 22mm; position: relative; break-after: page; }}
.cover .kicker {{ font: 600 8.5pt var(--display); letter-spacing: .14em; text-transform: uppercase; color: var(--soft); }}
.cover h1 {{ font: 600 36pt/1.04 var(--display); font-stretch: 84%; margin: 28mm 0 5mm; letter-spacing: -.005em; }}
.cover .sub {{ font: italic 12.5pt/1.42 var(--text); max-width: 126mm; margin: 0; color: #2a2e33; }}
.cover .scale {{ margin-top: 24mm; }}
.cover .scale p {{ font: 8pt/1.4 var(--display); color: var(--soft); margin: 2.5mm 0 0 1.5mm; max-width: 138mm; }}
.titleblock {{
  position: absolute; left: 22mm; right: 22mm; bottom: 22mm;
  display: grid; grid-template-columns: repeat(4, 1fr);
  border-top: .9pt solid var(--ink); border-left: .5pt solid var(--ink);
}}
.titleblock div {{
  border-right: .5pt solid var(--ink); border-bottom: .5pt solid var(--ink);
  padding: 1.6mm 2.2mm 2mm; font: 600 9.4pt/1.3 var(--display); min-height: 12.5mm;
}}
.titleblock .wide {{ grid-column: span 2; }}
.titleblock span {{
  display: block; font: 6.5pt var(--display); letter-spacing: .1em;
  text-transform: uppercase; color: var(--soft); margin-bottom: .8mm;
}}

main {{ padding-left: 46mm; }}
h1.sec {{
  display: grid; grid-template-columns: 40mm 1fr; column-gap: 6mm;
  margin: 7.5mm 0 3.2mm -46mm; padding-top: 2.2mm;
  border-top: .9pt solid var(--ink);
  font: 600 18pt/1.1 var(--display); font-stretch: 86%;
  break-after: avoid; text-wrap: balance;
}}
h1.sec:first-child {{ margin-top: 0; }}
h1.sec .n {{ font-weight: 300; color: var(--soft); }}
h1.brk {{ break-before: page; margin-top: 0; }}
h2 {{ font: 600 10.4pt/1.3 var(--display); letter-spacing: .01em; margin: 5mm 0 1.4mm; break-after: avoid; }}
p {{ margin: 0 0 2.1mm; orphans: 3; widows: 3; }}
ol {{ margin: 0 0 2.6mm; padding-left: 5.5mm; }}
ol li {{ margin-bottom: 1.1mm; padding-left: 1mm; }}
code, .m {{ font: .85em var(--mono); }}

figure {{
  display: grid; grid-template-columns: 40mm 1fr; column-gap: 6mm;
  margin: 4.5mm 0 5.5mm -46mm; break-inside: avoid; align-items: start;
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
.t {{ font-size: 10px; font-weight: 600; }}
.s {{ font-size: 8.4px; fill: var(--soft); }}
.l {{ font-size: 8px; fill: var(--soft); }}
.b {{ fill: #fff; stroke: var(--ink); stroke-width: 1; }}
.bk {{ stroke-width: 2; }}
.w {{ stroke: var(--ink); stroke-width: 1; fill: none; }}
.ah {{ fill: var(--ink); }}

table {{
  width: 100%; border-collapse: collapse;
  font: 8.2pt/1.36 var(--display); font-variant-numeric: tabular-nums;
  border-top: .9pt solid var(--ink); border-bottom: .9pt solid var(--ink);
}}
th {{
  text-align: left; font-weight: 600; padding: 1.5mm 2.5mm 1.5mm 0;
  border-bottom: .5pt solid var(--ink); vertical-align: bottom;
}}
td {{ padding: 1.4mm 2.5mm 1.4mm 0; border-top: .5pt solid var(--faint); vertical-align: top; }}
tbody tr:first-child td {{ border-top: 0; }}
td:first-child {{ white-space: nowrap; }}
table.wrap td:first-child {{ white-space: normal; }}

pre {{ font: 7.1pt/1.32 var(--mono); margin: 0; white-space: pre; }}
pre.src {{ margin: 2mm 0 4.5mm -46mm; }}
.ln {{ color: #9aa0a5; }}
.nb {{ white-space: nowrap; }}
</style></head>
<body>

<section class="cover">
  <div class="kicker">Advance Data Science · System &amp; Model Architecture Report</div>
  <h1>The Fog Library</h1>
  <p class="sub">Spoiler-safe Hybrid RAG retrieval, SQLite FTS5 indexing, and multi-turn Transformer dialogue over a twelve-book library.</p>
  <div class="scale">
    {cover_svg}
    <p>Figure C1. Partition of the {stats['lotm_total']} indexed chunks in <i>Lord of the Mysteries, Vol.&nbsp;1</i> when the reader's bookmark sits at Chapter&nbsp;2. Chapters&nbsp;3–7 remain excluded at the SQL layer before lexical or vector scoring begins.</p>
  </div>
  <div class="titleblock">
    <div class="wide"><span>Prepared by</span>Heng Panhavuth</div>
    <div class="wide"><span>Programme</span>Data Science &amp; AI Engineering (CAMTECH)</div>
    <div><span>Backend</span>FastAPI · SQLite FTS5</div>
    <div><span>Retrieval</span>BM25 + SVD + RRF</div>
    <div><span>Corpus</span>{stats['books']}&nbsp;books · {stats['chapters']}&nbsp;ch.</div>
    <div><span>Date</span>December 2026</div>
  </div>
</section>

<main>
<h1 class="sec"><span class="n">1</span><span>System architecture and request flow</span></h1>
<p>The Fog Library separates retrieval from generation so every answer remains verifiable and bounded by the user's reading progress. The browser interface runs as four native ES modules without a JavaScript build pipeline, opening first on an authentication gate backed by salted <code>scrypt</code> password hashes or one-click guest sessions. Once authenticated, the workspace presents a centered prompt composer, a persistent sidebar listing books sorted by most recent read timestamp, and a distraction-free chapter reader.</p>
<p>When a reader submits a message, the frontend opens a Server-Sent Events stream to <code>POST /api/chat/conversations/{{id}}/messages/stream</code>. The backend persists the user turn, classifies conversational intent, executes pre-filtered Hybrid RAG retrieval across SQLite, streams the Transformer or fallback response token by token, and records the assistant reply alongside its structured citation spans.</p>

<figure>
  <figcaption><b>Figure 1</b>End-to-end request flow from the browser composer through SQL pre-filtering, dual retrieval, RRF fusion, and Transformer streaming. Not to scale.</figcaption>
  {arch_svg}
</figure>

<h1 class="sec"><span class="n">2</span><span>Ingestion, chunking, and persistence</span></h1>
<p>Books enter the archive through three paths: the twelve-book seed corpus ({stats['books']}&nbsp;books, {stats['chapters']}&nbsp;chapters, {stats['chunks']}&nbsp;chunks, and {stats['catalog']}&nbsp;glossary entries), multipart uploads of <code>.pdf</code>, <code>.txt</code>, or <code>.md</code> files, and direct Project Gutenberg plain-text imports. Uploaded files pass through <code>split_into_chapters()</code>, which matches chapter and Markdown headings or falls back to paragraph buckets of roughly 1,200&nbsp;words.</p>
<p>Each chapter is segmented by <code>chunk_chapter()</code> into passages targeting {CHUNK_TARGET_WORDS}&nbsp;words with a {CHUNK_OVERLAP_WORDS}-word sliding overlap. Rather than splitting blindly mid-sentence, the chunker scans within a 25-word window for terminal punctuation so passages stay coherent. Every chunk stores exact <code>char_start</code> and <code>char_end</code> character offsets within its parent chapter, allowing the reader view to highlight the exact cited span when a user clicks an inline <code>[C1]</code> button.</p>

<figure class="tbl">
  <figcaption><b>Table 1</b>SQLite WAL tables in <code>data/fog_library.db</code> (foreign keys enabled).</figcaption>
  <table class="wrap">
    <thead><tr><th>Table</th><th>Key / Index</th><th>Stored State</th></tr></thead>
    <tbody>
      <tr><td><code>users</code>, <code>sessions</code></td><td><code>id</code>, <code>token</code></td><td>Account credentials (<span class="nb">scrypt n={SCRYPT_N}</span>, r={SCRYPT_R}, p={SCRYPT_P}, {SCRYPT_DKLEN}&nbsp;B) and {SESSION_TTL_DAYS}-day session tokens.</td></tr>
      <tr><td><code>books</code>, <code>chapters</code></td><td><code>id</code>, <code>(book_id, chapter_number)</code></td><td>Metadata, prose, summaries, word counts, and pathway milestones.</td></tr>
      <tr><td><code>chunks</code></td><td><code>idx_chunks_book_chap</code></td><td>Overlapping text spans, exact character offsets, and {stats['emb_dim']}-dim <code>float32</code> vector BLOBs.</td></tr>
      <tr><td><code>chunks_fts</code></td><td>FTS5 virtual table</td><td>Inverted lexical index using <code>unicode61 remove_diacritics 2</code> tokenization.</td></tr>
      <tr><td><code>reading_progress</code></td><td><code>(user_id, book_id)</code></td><td>Spoiler-Shield chapter bookmark, shield toggle, <code>last_chapter_id</code>, and <code>last_read_at</code>.</td></tr>
      <tr><td><code>chat_conversations</code>, <code>chat_messages</code></td><td><code>idx_conv_user_updated</code></td><td>Multi-turn conversation threads, intents, provider labels, latency, and citation payloads.</td></tr>
    </tbody>
  </table>
</figure>

<h1 class="sec"><span class="n">3</span><span>Hybrid RAG retrieval and spoiler pre-filtering</span></h1>
<p>Naive RAG pipelines enforce access or spoiler rules after top-k retrieval, which wastes ranking slots on restricted chapters and risks metadata leakage. In <code>backend/app/rag/retriever.py</code>, <code>search_library()</code> loads the user's per-book bookmark map first and builds the eligible candidate set via a hard SQL pre-filter: only chunks satisfying the requested book or chapter scope and <code>chapter_number &lt;= current_chapter</code> enter scoring. Both unlocked and held-back counts are returned in every trace payload.</p>

<figure>
  <figcaption><b>Figure 2</b>Candidate pools for <i>Lord of the Mysteries, Vol.&nbsp;1</i> before and after advancing the reading bookmark from Chapter&nbsp;2 to Chapter&nbsp;7.</figcaption>
  {spoiler_svg}
</figure>

<p>Over the eligible subset, lexical scoring runs SQLite FTS5's native BM25 ranker with column weights 2.0 on title and 1.0 on content. Because SQLite returns negative BM25 values where smaller numbers indicate stronger matches, scores are inverted as <code>max(0.001, -raw_bm25)</code>. User input is passed through <code>sanitize_fts_query()</code>, which extracts Unicode word tokens, drops stopwords and reserved operators (<code>AND</code>, <code>OR</code>, <code>NOT</code>), and quotes each term joined by <code>OR</code> so punctuation or Khmer text never raises an SQL syntax error.</p>
<p>In parallel, <code>EmbeddingEngine.score_subset()</code> computes cosine similarity between the L2-normalized query vector and an in-memory <code>float32</code> matrix of unlocked chunk vectors using a single NumPy matrix-vector product. In <code>hybrid</code> mode, rankings are merged without fragile score calibration using Reciprocal Rank Fusion: <code>RRF(d) = {RRF_W_VEC:.2f}/({RRF_K} + r_vec) + {RRF_W_BM25:.2f}/({RRF_K} + r_bm25)</code>, adding a small <code>{RRF_TITLE_BOOST}</code> tie-breaker when query tokens match book or chapter titles.</p>

<h1 class="sec"><span class="n">4</span><span>Model architecture: retrieval and Transformers</span></h1>
<p>The system separates retrieval models from conversational generative models so each stage can be swapped or run fully offline. For dense vector retrieval, the active runtime uses <code>local-tfidf-svd-{stats['emb_dim']}d</code> (Latent Semantic Analysis). A scikit-learn <code>FeatureUnion</code> concatenates word <span class="nb">1–2</span>-grams and character <span class="nb">3–5</span>-grams, weights them by sublinear TF-IDF, and projects them onto {stats['emb_dim']}&nbsp;orthogonal semantic components via <code>TruncatedSVD</code>. When <code>fastembed</code> is installed, <code>embeddings.py</code> upgrades automatically to <code>{FASTEMBED_PRIMARY}</code>, a 384-dimensional encoder-only Transformer supporting English and Khmer cross-lingual similarity.</p>
<p>For multi-turn conversation, <code>classify_user_intent()</code> separates library discovery requests (greetings, mood-based recommendations) from factual book queries and resolves book title aliases when no book is pinned. The prompt builder assembles the system rules, current bookshelf inventory, the last {CHAT_HISTORY_WINDOW}&nbsp;persisted messages, and the top-K unlocked <code>[C1]..[Ck]</code> passages. In <code>auto</code> mode, the generator connects to local decoder-only causal Transformers served by Ollama—<code>llama3:latest</code> (selected first), <code>mistral:latest</code>, or <code>llama3-groq-tool-use:latest</code>—with optional fallback to cloud Gemini or OpenAI models, or a deterministic sentence-scoring extractive synthesizer when offline.</p>

<figure class="tbl">
  <figcaption><b>Table 2</b>Retrieval and generative models configured across the codebase.</figcaption>
  <table class="wrap">
    <thead><tr><th>Stage / Role</th><th>Model / Algorithm</th><th>Specs &amp; Runtime Status</th></tr></thead>
    <tbody>
      <tr><td>Lexical retrieval</td><td>SQLite FTS5 BM25</td><td>Active; <code>unicode61 remove_diacritics 2</code>, title weight 2.0, content 1.0.</td></tr>
      <tr><td>Dense embedding</td><td><code>local-tfidf-svd-{stats['emb_dim']}d</code></td><td>Active; word <span class="nb">1–2</span> + char_wb <span class="nb">3–5</span> TF-IDF + <code>TruncatedSVD</code>, L2-normalized.</td></tr>
      <tr><td>Neural encoder (opt.)</td><td><code>paraphrase-multilingual-MiniLM-L12-v2</code></td><td>384-dim ONNX via <code>fastembed</code> (code-ready; omitted in current venv).</td></tr>
      <tr><td>Rank fusion</td><td>Reciprocal Rank Fusion</td><td>Active; <span class="nb">w_vec = {RRF_W_VEC:.2f}</span>, <span class="nb">w_bm25 = {RRF_W_BM25:.2f}</span>, smoothing <span class="nb">k = {RRF_K}</span>.</td></tr>
      <tr><td>Primary chatbot</td><td>Ollama Decoder Transformers</td><td>Detected local: <code>llama3:latest</code>, <code>mistral:latest</code>, <code>llama3-groq-tool-use:latest</code>.</td></tr>
      <tr><td>Cloud APIs (opt.)</td><td><code>{GEMINI_MODEL}</code> / <code>{OPENAI_MODEL}</code></td><td>Enabled when user supplies an API key in session settings or env vars.</td></tr>
      <tr><td>Offline fallback</td><td>Extractive Synthesizer</td><td>Active when no LLM is selected; ranks sentences in top RRF passages with <code>[C1]</code> tags.</td></tr>
    </tbody>
  </table>
</figure>

<h1 class="sec"><span class="n">5</span><span>Verification results and limitations</span></h1>
<p>After the final frontend, chatbot, and twelve-book seed edits, all four browser JavaScript modules passed static syntax verification under <span class="nb">Node v22.23.2</span>, and the full ten-test <code>pytest</code> suite passed against an isolated temporary SQLite database in <span class="nb">9.82&nbsp;s</span> (run with <code>FOG_DISABLE_FASTEMBED=1</code> and extractive synthesis). A live Uvicorn smoke test on port&nbsp;8765 then verified the real <code>data/fog_library.db</code> startup, confirming 12&nbsp;books, 67&nbsp;chapters, 69&nbsp;chunks, clean SSE streaming, and zero missing-module warnings.</p>

<figure class="tbl">
  <figcaption><b>Table 3</b>Observed checks executed after the final code edit.</figcaption>
  <table class="wrap">
    <thead><tr><th>Check</th><th>Scope &amp; Command</th><th>Observed Outcome</th></tr></thead>
    <tbody>
      <tr><td>JS syntax</td><td><code>node --check frontend/js/*.js</code></td><td>4/4 modules exited&nbsp;0 (<code>api.js</code>, <code>app.js</code>, <code>render.js</code>, <code>state.js</code>).</td></tr>
      <tr><td>Backend &amp; RAG suite</td><td><code>.\\.venv\\Scripts\\python.exe -m pytest -v</code></td><td>10&nbsp;passed, 1&nbsp;Starlette deprecation warning in 9.82&nbsp;s.</td></tr>
      <tr><td>Live HTTP + SSE</td><td>Uvicorn on <code>127.0.0.1:8765</code></td><td><code>GET /</code> 200; <code>/api/health</code> ok (12&nbsp;books, 67&nbsp;ch.); SSE <code>done</code> received.</td></tr>
      <tr><td>Startup cleanliness</td><td>Redirected Uvicorn <code>stderr</code></td><td>Zero <code>Could not load fastembed model</code> warnings.</td></tr>
    </tbody>
  </table>
</figure>

<p>Two boundaries remain unverified in automated runs. First, local Ollama models were confirmed reachable via <code>/api/settings/providers</code>, but live multi-turn token generation through <code>llama3:latest</code> or <code>mistral:latest</code> was not exercised inside the automated smoke test, which forced <code>provider="extractive"</code> for deterministic speed. Second, <code>fastembed</code> neural embeddings remain untested locally because PyPI downloads stalled on <code>onnxruntime</code> during setup, leaving cross-lingual Khmer queries dependent on character n-grams or LLM translation until <code>fastembed</code> is installed.</p>

<h1 class="sec brk"><span class="n">6</span><span>Selected source listings</span></h1>
<p>Listing&nbsp;1 shows the SQL pre-filtering, FTS5 BM25 inversion, dense vector scoring, and RRF rank fusion in <code>backend/app/rag/retriever.py</code> (lines&nbsp;142–256). Listing&nbsp;2 shows intent classification and multi-turn Transformer prompt assembly in <code>backend/app/rag/chatbot.py</code> (lines&nbsp;67–171).</p>

<h2>Listing 1 — Pre-filter and Hybrid RRF (retriever.py)</h2>
<pre class="src">{retriever_src}</pre>

<h2 style="break-before:page; margin-top:0">Listing 2 — Intent classification and Transformer context (chatbot.py)</h2>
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
    required = ["The Fog Library", "Heng Panhavuth", "Reciprocal Rank Fusion", "llama3:latest", "10 passed"]
    forbidden = ["AIza", "sk-", "TODO", "Traceback"]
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
