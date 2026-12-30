"""File extraction, automatic chapter splitting, and offset-aware passage chunking."""

from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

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


class _EpubHTMLParser(HTMLParser):
    """Lightweight stdlib HTML/XHTML extractor yielding clean text blocks and image refs."""

    _SKIP_TAGS = {"script", "style", "head", "noscript"}
    _BLOCK_TAGS = {
        "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
        "li", "blockquote", "section", "article", "tr", "pre",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._in_heading = False
        self._heading_buf: list[str] = []
        self._title_buf: list[str] = []
        self.detected_title = ""
        self.parts: list[str] = []
        self.char_len = 0
        self.images: list[tuple[str, str, int]] = []  # (src, alt, text_offset)

    def _push(self, text: str) -> None:
        if not text:
            return
        self.parts.append(text)
        self.char_len += len(text)

    def _push_break(self) -> None:
        if not self.parts:
            return
        if not self.parts[-1].endswith("\n\n"):
            if self.parts[-1].endswith("\n"):
                self._push("\n")
            else:
                self._push("\n\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self._in_title = True
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3") and not self.detected_title:
            self._in_heading = True
            self._heading_buf = []
        if t in self._BLOCK_TAGS:
            self._push_break()
        elif t == "br":
            self._push("\n")
        elif t == "img":
            src = attr_map.get("src", "").strip()
            alt = attr_map.get("alt", "").strip()
            if src:
                self.images.append((src, alt, self.char_len))
        elif t == "image":
            src = (attr_map.get("href") or attr_map.get("xlink:href") or "").strip()
            if src:
                self.images.append((src, "", self.char_len))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3") and self._in_heading:
            cand = re.sub(r"\s+", " ", "".join(self._heading_buf)).strip()
            if cand and not self.detected_title:
                self.detected_title = cand[:120]
            self._in_heading = False
        if t in self._BLOCK_TAGS:
            self._push_break()

    def handle_data(self, data: str) -> None:
        if self._in_title and not self._title_buf:
            clean_t = re.sub(r"\s+", " ", data).strip()
            if clean_t:
                self._title_buf.append(clean_t)
        if self._skip_depth > 0:
            return
        if self._in_heading:
            self._heading_buf.append(data)
        self._push(data)

    def get_text(self) -> str:
        raw = "".join(self.parts).replace("\r\n", "\n").replace("\r", "\n")
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.split("\n")]
        joined = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", joined).strip()

    def get_title(self) -> str:
        if self.detected_title:
            return self.detected_title
        return re.sub(r"\s+", " ", " ".join(self._title_buf)).strip()[:120]


def _xml_local(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def extract_epub(
    raw_bytes: bytes,
    fallback_title: str = "Uploaded EPUB",
) -> tuple[list[ParsedChapter], list[ExtractedImage], dict[str, str], str]:
    """Parse an EPUB archive into chapters, embedded images, metadata, and combined text."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid or corrupted EPUB file.") from exc

    with zf:
        names = set(zf.namelist())
        lower_map = {n.lower(): n for n in names}

        opf_path = ""
        if "META-INF/container.xml" in names:
            try:
                c_root = ET.fromstring(zf.read("META-INF/container.xml"))
                for elem in c_root.iter():
                    if _xml_local(elem.tag) == "rootfile" and elem.attrib.get("full-path"):
                        opf_path = elem.attrib["full-path"].strip()
                        break
            except Exception:
                opf_path = ""
        if not opf_path or opf_path not in names:
            opf_cands = sorted(n for n in names if n.lower().endswith(".opf"))
            opf_path = opf_cands[0] if opf_cands else ""

        meta: dict[str, str] = {}
        spine_paths: list[str] = []
        if opf_path:
            opf_dir = posixpath.dirname(opf_path)
            try:
                opf_root = ET.fromstring(zf.read(opf_path))
                manifest: dict[str, tuple[str, str]] = {}
                for elem in opf_root.iter():
                    lt = _xml_local(elem.tag)
                    if lt == "title" and (elem.text or "").strip() and "title" not in meta:
                        meta["title"] = elem.text.strip()[:160]
                    elif lt == "creator" and (elem.text or "").strip() and "author" not in meta:
                        meta["author"] = elem.text.strip()[:120]
                    elif lt == "description" and (elem.text or "").strip() and "description" not in meta:
                        meta["description"] = re.sub(r"<[^>]+>", " ", elem.text).strip()[:600]
                    elif lt == "item" and elem.attrib.get("id") and elem.attrib.get("href"):
                        manifest[elem.attrib["id"]] = (
                            unquote(elem.attrib["href"]).split("#", 1)[0],
                            elem.attrib.get("media-type", ""),
                        )
                    elif lt == "itemref" and elem.attrib.get("idref"):
                        idref = elem.attrib["idref"]
                        if idref in manifest:
                            href, mtype = manifest[idref]
                            if "html" in mtype.lower() or href.lower().endswith((".xhtml", ".html", ".htm")):
                                full = posixpath.normpath(posixpath.join(opf_dir, href)) if opf_dir else posixpath.normpath(href)
                                spine_paths.append(full.lstrip("/"))
            except Exception:
                spine_paths = []

        if not spine_paths:
            spine_paths = sorted(
                n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))
            )

        chapters: list[ParsedChapter] = []
        images: list[ExtractedImage] = []
        seen_hashes: set[str] = set()
        full_parts: list[str] = []
        global_offset = 0

        for path in spine_paths:
            actual = path if path in names else lower_map.get(path.lower(), "")
            if not actual:
                continue
            try:
                raw_html = zf.read(actual).decode("utf-8", errors="replace")
            except Exception:
                continue

            parser = _EpubHTMLParser()
            try:
                parser.feed(raw_html)
                parser.close()
            except Exception:
                continue

            text = parser.get_text()
            words = len(text.split())
            chap_imgs: list[ExtractedImage] = []
            chap_dir = posixpath.dirname(actual)

            if len(images) < MAX_PDF_IMAGES:
                for idx_img, (src, alt, rel_off) in enumerate(parser.images):
                    if len(images) + len(chap_imgs) >= MAX_PDF_IMAGES:
                        break
                    clean_src = unquote(src).split("#", 1)[0].split("?", 1)[0]
                    if not clean_src or clean_src.startswith(("http://", "https://", "data:")):
                        continue
                    img_zip_path = posixpath.normpath(posixpath.join(chap_dir, clean_src)).lstrip("/")
                    actual_img = img_zip_path if img_zip_path in names else lower_map.get(img_zip_path.lower(), "")
                    if not actual_img:
                        continue
                    try:
                        img_data = zf.read(actual_img)
                    except Exception:
                        continue
                    if len(img_data) < 60:
                        continue
                    ext = detect_image_ext(img_data)
                    if not ext:
                        continue
                    digest = hashlib.sha256(img_data).hexdigest()
                    if digest in seen_hashes:
                        continue
                    seen_hashes.add(digest)
                    clamped_off = min(max(0, rel_off), max(0, len(text)))
                    chap_imgs.append(
                        ExtractedImage(
                            page_number=len(chapters) + 1,
                            index_on_page=idx_img,
                            ext=ext,
                            data=img_data,
                            caption=alt[:240] or f"Chapter {len(chapters) + 1} illustration",
                            text_offset=global_offset + clamped_off,
                        )
                    )

            # Skip empty nav/cover fragments
            if words < 15 and not chap_imgs:
                continue
            if not text.strip():
                text = f"Illustrated section ({len(chap_imgs)} pictures)."
                words = len(text.split())

            chap_num = len(chapters) + 1
            chap_title = parser.get_title() or f"{fallback_title} — Chapter {chap_num}"
            chapters.append(
                ParsedChapter(
                    chapter_number=chap_num,
                    title=chap_title,
                    summary=make_summary(text),
                    content=text,
                    word_count=words,
                )
            )
            images.extend(chap_imgs)
            full_parts.append(text)
            global_offset += len(text) + 2

        if not chapters:
            raise ValueError("No readable chapters could be extracted from EPUB file.")

        return chapters, images, meta, "\n\n".join(full_parts)


def parse_uploaded_book(
    filename: str,
    raw_bytes: bytes,
    fallback_title: str = "Uploaded Book",
) -> tuple[list[ParsedChapter], list[ExtractedImage], dict[str, str], str]:
    """Unified upload parser supporting .epub (native chapters), .pdf, .txt, and .md."""
    lower = (filename or "").lower()
    if lower.endswith(".epub"):
        return extract_epub(raw_bytes, fallback_title=fallback_title)
    text, extracted_images = extract_file_with_images(filename, raw_bytes)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    chapters = split_into_chapters(text, fallback_title=fallback_title)
    return chapters, extracted_images, {}, normalized


def extract_file_with_images(filename: str, raw_bytes: bytes) -> tuple[str, list[ExtractedImage]]:
    """Extract text and embedded images (for PDFs & EPUBs) in a single pass."""
    lower = filename.lower()
    if lower.endswith(".epub"):
        _chaps, images, _meta, combined = extract_epub(raw_bytes)
        return combined, images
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
    raise ValueError("Unsupported file type. Upload a .pdf, .epub, .txt, or .md file.")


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
