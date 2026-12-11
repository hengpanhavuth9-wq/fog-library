"""File extraction, automatic chapter splitting, and offset-aware passage chunking."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader

HEADING_RE = re.compile(
    r"^(?:#{1,3}\s*)?"
    r"(?:(Chapter|CHAPTER|Part|PART|Act|ACT|Letter|LETTER|Prologue|PROLOGUE|Epilogue|EPILOGUE|Section|SECTION)"
    r"(?:\s+(?:[0-9]+|[IVXLCDM]+))?(?:\s*[:.\-–—]\s*.*)?)$"
)
MARKDOWN_H12_RE = re.compile(r"^#{1,2}\s+(.+)$")


@dataclass
class ParsedChapter:
    chapter_number: int
    title: str
    summary: str
    content: str
    word_count: int


@dataclass
class TextChunk:
    chunk_index: int
    content: str
    char_start: int
    char_end: int
    token_count: int


def extract_text_from_file(filename: str, raw_bytes: bytes) -> str:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(txt.strip())
        return "\n\n".join(pages)
    if lower.endswith((".txt", ".md", ".markdown")):
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return raw_bytes.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="replace")
    raise ValueError("Unsupported file type. Upload a .pdf, .txt, or .md file.")


def make_summary(text: str, max_chars: int = 240) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    out = []
    total = 0
    for sent in sentences[:3]:
        if total + len(sent) > max_chars and out:
            break
        out.append(sent)
        total += len(sent) + 1
    summary = " ".join(out).strip()
    if len(summary) > max_chars:
        summary = summary[: max_chars - 1].rstrip() + "…"
    return summary


def _clean_heading_title(line: str) -> str:
    title = re.sub(r"^#{1,3}\s*", "", line).strip()
    return title[:120] if title else "Untitled Chapter"


def split_into_chapters(text: str, fallback_title: str = "Book") -> list[ParsedChapter]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    lines = normalized.split("\n")
    heading_indices: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or len(stripped) > 120:
            continue
        if HEADING_RE.match(stripped):
            heading_indices.append((idx, _clean_heading_title(stripped)))
        elif MARKDOWN_H12_RE.match(stripped) and len(stripped.split()) <= 14:
            heading_indices.append((idx, _clean_heading_title(stripped)))

    chapters: list[ParsedChapter] = []
    if len(heading_indices) >= 2:
        # Include any preface before first heading if substantial
        first_idx = heading_indices[0][0]
        preface = "\n".join(lines[:first_idx]).strip()
        offset = 0
        if len(preface.split()) >= 80:
            chapters.append(
                ParsedChapter(
                    chapter_number=1,
                    title="Preface & Opening",
                    summary=make_summary(preface),
                    content=preface,
                    word_count=len(preface.split()),
                )
            )
            offset = 1

        for i, (start_line, title) in enumerate(heading_indices):
            end_line = heading_indices[i + 1][0] if i + 1 < len(heading_indices) else len(lines)
            body = "\n".join(lines[start_line + 1 : end_line]).strip()
            if not body:
                body = title
            chapters.append(
                ParsedChapter(
                    chapter_number=i + 1 + offset,
                    title=title,
                    summary=make_summary(body),
                    content=body,
                    word_count=len(body.split()),
                )
            )
        return chapters

    # Fallback: split long unstructured text by paragraph boundaries (~1200 words per section)
    words_total = len(normalized.split())
    if words_total <= 1400:
        title = heading_indices[0][1] if heading_indices else f"{fallback_title} — Chapter 1"
        body = (
            "\n".join(lines[heading_indices[0][0] + 1 :]).strip()
            if heading_indices
            else normalized
        )
        if not body:
            body = normalized
        return [
            ParsedChapter(
                chapter_number=1,
                title=title,
                summary=make_summary(body),
                content=body,
                word_count=len(body.split()),
            )
        ]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", normalized) if p.strip()]
    buckets: list[str] = []
    cur: list[str] = []
    cur_words = 0
    for para in paragraphs:
        pw = len(para.split())
        if cur and cur_words + pw > 1200:
            buckets.append("\n\n".join(cur))
            cur = [para]
            cur_words = pw
        else:
            cur.append(para)
            cur_words += pw
    if cur:
        buckets.append("\n\n".join(cur))

    for idx, body in enumerate(buckets, start=1):
        chapters.append(
            ParsedChapter(
                chapter_number=idx,
                title=f"Section {idx}",
                summary=make_summary(body),
                content=body,
                word_count=len(body.split()),
            )
        )
    return chapters


def chunk_chapter(
    content: str,
    target_words: int = 180,
    overlap_words: int = 35,
) -> list[TextChunk]:
    """Split chapter text into overlapping chunks with exact [char_start, char_end] offsets."""
    if not content or not content.strip():
        return []

    word_spans = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", content)]
    if not word_spans:
        return []

    if len(word_spans) <= target_words:
        start = word_spans[0][1]
        end = word_spans[-1][2]
        return [
            TextChunk(
                chunk_index=0,
                content=content[start:end],
                char_start=start,
                char_end=end,
                token_count=len(word_spans),
            )
        ]

    # Collect sentence boundary word indices so chunks prefer ending cleanly on sentences
    sentence_end_indices: set[int] = set()
    for idx, (tok, _, _) in enumerate(word_spans):
        if tok.endswith((".", "!", "?", ".”", "!”", "?”", "។")):
            sentence_end_indices.add(idx)

    chunks: list[TextChunk] = []
    step_start = 0
    chunk_idx = 0
    n = len(word_spans)

    while step_start < n:
        ideal_end = min(n - 1, step_start + target_words - 1)
        chosen_end = ideal_end
        if ideal_end < n - 1:
            # Look slightly forward or backward for a sentence boundary
            best_boundary = None
            for offset in range(0, 26):
                if ideal_end + offset < n and (ideal_end + offset) in sentence_end_indices:
                    best_boundary = ideal_end + offset
                    break
                if ideal_end - offset > step_start + target_words // 2 and (ideal_end - offset) in sentence_end_indices:
                    best_boundary = ideal_end - offset
                    break
            if best_boundary is not None:
                chosen_end = best_boundary

        char_start = word_spans[step_start][1]
        char_end = word_spans[chosen_end][2]
        snippet = content[char_start:char_end]
        chunks.append(
            TextChunk(
                chunk_index=chunk_idx,
                content=snippet,
                char_start=char_start,
                char_end=char_end,
                token_count=chosen_end - step_start + 1,
            )
        )
        chunk_idx += 1

        if chosen_end >= n - 1:
            break
        next_start = max(step_start + 1, chosen_end + 1 - overlap_words)
        step_start = next_start

    return chunks
