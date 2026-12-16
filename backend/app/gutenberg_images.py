"""Fetch and map real public-domain illustrations from Project Gutenberg HTML editions."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import time
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import httpx

from .auth import utc_now_iso
from .rag.chunker import detect_image_ext

UA = {"User-Agent": "FogLibrary/1.0 (personal study project)"}
MAX_IMAGES_PER_BOOK = 120
MAX_IMAGES_PER_CHAPTER = 12
MIN_ILLUSTRATION_BYTES = 1500


class _GutenbergImageHTMLParser(HTMLParser):
    """Collect <img> elements with nearest heading and text offset in document order."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_len = 0
        self.current_heading = ""
        self._in_heading = False
        self._heading_buf: list[str] = []
        self._in_caption = False
        self._caption_buf: list[str] = []
        self._skip_depth = 0
        self.images: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in ("script", "style"):
            self._skip_depth += 1
            return
        if t in ("h1", "h2", "h3", "h4"):
            self._in_heading = True
            self._heading_buf = []
        elif t == "figcaption" or (t in ("p", "div", "span") and "caption" in attr_map.get("class", "").lower()):
            self._in_caption = True
            self._caption_buf = []
        elif t == "img":
            src = attr_map.get("src", "").strip()
            alt = re.sub(r"\s+", " ", attr_map.get("alt", "")).strip()
            if src and not src.lower().startswith("data:") and "cover" not in src.lower():
                self.images.append(
                    {
                        "src": src,
                        "alt": alt,
                        "heading": self.current_heading,
                        "text_offset": self.text_len,
                        "caption": "",
                    }
                )

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t in ("h1", "h2", "h3", "h4") and self._in_heading:
            self._in_heading = False
            heading = re.sub(r"\s+", " ", "".join(self._heading_buf)).strip()
            if heading:
                self.current_heading = heading
            self._heading_buf = []
        elif t in ("figcaption", "p", "div", "span") and self._in_caption:
            self._in_caption = False
            cap = re.sub(r"\s+", " ", "".join(self._caption_buf)).strip()
            if cap and self.images:
                last = self.images[-1]
                # Attach caption to the most recent image if no text gap intervened
                if self.text_len - last["text_offset"] < 300 and not last["caption"]:
                    last["caption"] = cap[:240]
            self._caption_buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_heading:
            self._heading_buf.append(data)
        if self._in_caption:
            self._caption_buf.append(data)
        cleaned = data.strip()
        if cleaned:
            self.text_len += len(cleaned) + 1


def extract_gutenberg_html_images(html_text: str) -> tuple[int, list[dict]]:
    """Parse HTML text and return (total_text_len, list_of_image_entries)."""
    parser = _GutenbergImageHTMLParser()
    parser.feed(html_text)
    parser.close()
    return max(1, parser.text_len), parser.images


def _normalize_heading(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _match_chapter_for_image(
    img_info: dict,
    total_text_len: int,
    chapters: list[sqlite3.Row],
    cum_ratios: list[float],
) -> tuple[sqlite3.Row, float]:
    """Match an extracted HTML image to a DB chapter + relative placement_ratio."""
    heading_norm = _normalize_heading(img_info.get("heading", ""))
    ratio_global = min(0.98, max(0.02, img_info["text_offset"] / max(1, total_text_len)))

    if heading_norm:
        # 1. Exact/substring title match
        for idx, ch in enumerate(chapters):
            ch_norm = _normalize_heading(ch["title"])
            if ch_norm and (ch_norm in heading_norm or heading_norm in ch_norm) and len(ch_norm) >= 4:
                prev_r = cum_ratios[idx - 1] if idx > 0 else 0.0
                span = max(0.01, cum_ratios[idx] - prev_r)
                local_r = min(0.92, max(0.08, (ratio_global - prev_r) / span))
                return ch, round(local_r, 3)

        # 2. Match chapter/roman/arabic number in heading
        m = re.search(r"\b(?:chapter|part|book|letter|stave|adventure)\s+([ivxlcdm]+|\d+)\b", heading_norm)
        if m:
            tok = m.group(1)
            for idx, ch in enumerate(chapters):
                ch_norm = _normalize_heading(ch["title"])
                if tok in ch_norm.split():
                    return ch, 0.25

    # 3. Fallback: proportional text position into chapter word counts
    for idx, ch in enumerate(chapters):
        if ratio_global <= cum_ratios[idx]:
            prev_r = cum_ratios[idx - 1] if idx > 0 else 0.0
            span = max(0.01, cum_ratios[idx] - prev_r)
            local_r = min(0.92, max(0.08, (ratio_global - prev_r) / span))
            return ch, round(local_r, 3)

    return chapters[-1], 0.5


def import_illustrations_for_book(
    conn: sqlite3.Connection,
    book_id: str,
    gid: int,
    media_root: Path,
    cache_dir: Path | None = None,
    force: bool = False,
) -> int:
    """Download real illustrations from Project Gutenberg's HTML edition into data/media/<book_id>/."""
    chapters = conn.execute(
        "SELECT id, chapter_number, title, word_count FROM chapters WHERE book_id = ? ORDER BY chapter_number ASC",
        (book_id,),
    ).fetchall()
    if not chapters:
        return 0

    existing = conn.execute("SELECT COUNT(*) FROM chapter_images WHERE book_id = ?", (book_id,)).fetchone()[0]
    if existing > 0 and not force:
        return int(existing)

    base_url = f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}-images.html"
    html_cache = (cache_dir / f"pg{gid}-images.html") if cache_dir else None
    html_text = ""

    if html_cache and html_cache.exists() and html_cache.stat().st_size > 1000 and not force:
        html_text = html_cache.read_text(encoding="utf-8", errors="replace")
    else:
        with httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=True, headers=UA) as client:
            for candidate in (base_url, f"https://www.gutenberg.org/files/{gid}/{gid}-h/{gid}-h.htm"):
                try:
                    r = client.get(candidate)
                    if r.status_code == 200 and len(r.text) > 1000:
                        html_text = r.text
                        base_url = str(r.url)
                        if html_cache:
                            html_cache.parent.mkdir(parents=True, exist_ok=True)
                            html_cache.write_text(html_text, encoding="utf-8")
                        break
                except httpx.HTTPError:
                    continue

    if not html_text:
        return 0

    total_text_len, raw_imgs = extract_gutenberg_html_images(html_text)
    if not raw_imgs:
        return 0

    # Deduplicate src URLs while keeping order
    deduped_imgs: list[dict] = []
    seen_srcs: set[str] = set()
    for item in raw_imgs:
        full_url = urljoin(base_url, item["src"])
        if full_url in seen_srcs:
            continue
        seen_srcs.add(full_url)
        item_copy = dict(item)
        item_copy["full_url"] = full_url
        deduped_imgs.append(item_copy)

    total_words = sum(max(50, int(c["word_count"])) for c in chapters)
    cum_ratios: list[float] = []
    running = 0
    for ch in chapters:
        running += max(50, int(ch["word_count"]))
        cum_ratios.append(running / max(1, total_words))

    book_media_dir = media_root / book_id
    book_media_dir.mkdir(parents=True, exist_ok=True)

    if force:
        conn.execute("DELETE FROM chapter_images WHERE book_id = ?", (book_id,))

    saved = 0
    seen_hashes: set[str] = set()
    per_chapter_counts: dict[str, int] = {}
    now = utc_now_iso()

    with httpx.Client(timeout=httpx.Timeout(20.0, connect=8.0), follow_redirects=True, headers=UA) as client:
        for idx, item in enumerate(deduped_imgs):
            if saved >= MAX_IMAGES_PER_BOOK:
                break
            ch, placement = _match_chapter_for_image(item, total_text_len, chapters, cum_ratios)
            if per_chapter_counts.get(ch["id"], 0) >= MAX_IMAGES_PER_CHAPTER:
                continue

            img_bytes = b""
            for attempt in range(2):
                try:
                    resp = client.get(item["full_url"])
                    if resp.status_code == 200:
                        img_bytes = resp.content
                        break
                except httpx.HTTPError:
                    time.sleep(0.4 * (attempt + 1))

            if len(img_bytes) < MIN_ILLUSTRATION_BYTES:
                continue
            ext = detect_image_ext(img_bytes)
            if not ext:
                continue
            digest = hashlib.sha256(img_bytes).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            fname = f"pg{gid}_{idx:03d}_{digest[:8]}.{ext}"
            (book_media_dir / fname).write_bytes(img_bytes)
            caption = item["caption"] or item["alt"] or f"Illustration · Ch. {ch['chapter_number']}"
            caption = re.sub(r"\s+", " ", caption).strip()[:240]

            conn.execute(
                """
                INSERT INTO chapter_images (
                    id, book_id, chapter_id, image_url, caption, page_number, placement_ratio, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?)
                """,
                (
                    f"img_{uuid.uuid4().hex[:12]}",
                    book_id,
                    ch["id"],
                    f"/media/{book_id}/{fname}",
                    caption,
                    placement,
                    per_chapter_counts.get(ch["id"], 0),
                    now,
                ),
            )
            per_chapter_counts[ch["id"]] = per_chapter_counts.get(ch["id"], 0) + 1
            saved += 1

    return saved
