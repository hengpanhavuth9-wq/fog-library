"""File extraction, automatic chapter splitting, and offset-aware passage chunking."""

from __future__ import annotations

import hashlib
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


@dataclass
class ExtractedImage:
    page_number: int
    index_on_page: int
    ext: str
    data: bytes
    caption: str
    text_offset: int


MAX_PDF_IMAGES = 200


def detect_image_ext(data: bytes) -> str | None:
    """Return canonical image extension from magic bytes, or None if unsupported."""
    if not data or len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def extract_file_with_images(filename: str, raw_bytes: bytes) -> tuple[str, list[ExtractedImage]]:
    """Extract text and embedded images (for PDFs) in a single pass."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages: list[str] = []
        images: list[ExtractedImage] = []
        cur_offset = 0
        for page_num, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            page_offset = cur_offset
            if txt:
                pages.append(txt)
                cur_offset += len(txt) + 2

            if len(images) >= MAX_PDF_IMAGES:
                continue
            try:
                page_images = list(page.images)
            except Exception:
                page_images = []
            seen_hashes: set[str] = set()
            for idx_on_page, img in enumerate(page_images):
                if len(images) >= MAX_PDF_IMAGES:
                    break
                try:
                    data = bytes(img.data)
                except Exception:
                    continue
                if len(data) < 60:
                    continue
                ext = detect_image_ext(data)
                if not ext:
                    continue
                digest = hashlib.sha256(data).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                images.append(
                    ExtractedImage(
                        page_number=page_num,
                        index_on_page=idx_on_page,
                        ext=ext,
                        data=data,
                        caption=f"Page {page_num} illustration",
                        text_offset=page_offset,
                    )
                )

        combined_text = "\n\n".join(pages)
        if not combined_text.strip() and images:
            combined_text = f"Illustrated PDF ({len(reader.pages)} pages, {len(images)} pictures)."
        return combined_text, images

    if lower.endswith((".txt", ".md", ".markdown")):
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return raw_bytes.decode(enc), []
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="replace"), []
    raise ValueError("Unsupported file type. Upload a .pdf, .txt, or .md file.")


def extract_text_from_file(filename: str, raw_bytes: bytes) -> str:
    text, _ = extract_file_with_images(filename, raw_bytes)
    return text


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
