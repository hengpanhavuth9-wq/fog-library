"""Spoiler-safe 'Previously On…' book recap and unlocked character/entity tracker."""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from collections import Counter

from ..config import settings
from .generator import _call_gemini, _call_ollama, _call_openai, resolve_provider
from .retriever import get_user_progress_map

logger = logging.getLogger("fog_library.recap")

_PROPER_NOUN_RE = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b")
_SENT_START_RE = re.compile(r"(?:^|[.!?]\s+|\n\s*)$")

_ENTITY_STOPWORDS = {
    "The", "This", "That", "These", "Those", "There", "Their", "They", "Then", "Than",
    "When", "Where", "Which", "While", "What", "Who", "Whom", "Whose", "Why", "How",
    "And", "But", "For", "Nor", "Yet", "With", "Without", "From", "Into", "Over",
    "Under", "After", "Before", "Between", "Through", "During", "Above", "Below",
    "Chapter", "Part", "Book", "Section", "Volume", "Letter", "Page", "Figure",
    "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
    "First", "Second", "Third", "Next", "Last", "More", "Most", "Some", "Many", "Such",
    "Yes", "Not", "Now", "Here", "Just", "Only", "Even", "Also", "Still", "Well",
    "Very", "Much", "Good", "Great", "Little", "Long", "Short", "Old", "New", "Young",
    "Upon", "About", "Against", "Among", "Around", "Because", "Could", "Would", "Should",
    "Must", "Shall", "Will", "Have", "Has", "Had", "Were", "Was", "Are", "Being", "Been",
    "However", "Therefore", "Thus", "Indeed", "Perhaps", "Suddenly", "Finally", "Again",
    "Yet", "Sir", "Mrs", "Miss", "Lord", "Lady", "Saint", "King", "Queen", "Captain",
    "Professor", "Doctor", "Project", "Gutenberg", "English", "French", "Latin", "Greek",
}


def extract_unlocked_entities(
    chapters: list[dict],
    catalog: list[dict],
    limit: int = 12,
) -> list[dict]:
    """Combine unlocked catalog entries with frequency-ranked proper nouns from unlocked text."""
    results: list[dict] = []
    seen_lower: set[str] = set()

    for c in catalog:
        title = (c.get("title") or "").strip()
        if not title:
            continue
        key = title.lower()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        results.append(
            {
                "name": title,
                "role": c.get("entry_type") or "catalog",
                "chapter": int(c.get("unlock_chapter") or 1),
                "source": "catalog",
            }
        )
        if len(results) >= limit:
            return results

    counts: Counter[str] = Counter()
    first_chap: dict[str, int] = {}
    for ch in chapters:
        ch_num = int(ch.get("chapter_number") or 1)
        text = (ch.get("content") or "")[:30000]
        for m in _PROPER_NOUN_RE.finditer(text):
            phrase = m.group(1).strip()
            parts = phrase.split()
            # Filter sentence-initial common words
            prefix = text[max(0, m.start() - 4) : m.start()]
            if len(parts) == 1 and parts[0] in _ENTITY_STOPWORDS:
                continue
            if all(p in _ENTITY_STOPWORDS for p in parts):
                continue
            if len(parts) == 1 and _SENT_START_RE.search(prefix) and parts[0].lower() in {
                w.lower() for w in _ENTITY_STOPWORDS
            }:
                continue
            key = phrase.lower()
            if key in seen_lower:
                continue
            counts[phrase] += 1
            if phrase not in first_chap:
                first_chap[phrase] = ch_num

    for name, freq in counts.most_common(limit * 3):
        if freq < 2:
            break
        key = name.lower()
        if key in seen_lower:
            continue
        # Drop single-word names that are already covered by a multi-word phrase we kept
        if " " not in name and any(name in r["name"] for r in results):
            continue
        seen_lower.add(key)
        results.append(
            {
                "name": name,
                "role": f"{freq} mentions",
                "chapter": first_chap.get(name, 1),
                "source": "text",
            }
        )
        if len(results) >= limit:
            break

    return results


def prepare_recap_context(
    conn: sqlite3.Connection,
    user_id: str | None,
    book_id: str,
) -> dict:
    """Gather all unlocked book context synchronously before closing SQLite."""
    book = conn.execute(
        "SELECT id, title, author, genre, description FROM books WHERE id = ?",
        (book_id,),
    ).fetchone()
    if not book:
        raise KeyError(f"Book not found: {book_id}")

    progress_map = get_user_progress_map(conn, user_id)
    cur_chap, shield_on = progress_map.get(book_id, (0, False))

    all_chaps = conn.execute(
        """
        SELECT chapter_number, title, summary, content
        FROM chapters
        WHERE book_id = ?
        ORDER BY chapter_number ASC
        """,
        (book_id,),
    ).fetchall()
    total_chapters = len(all_chaps)
    unlocked_rows = [
        r for r in all_chaps if (not shield_on) or (int(r["chapter_number"]) <= cur_chap)
    ]
    effective_up_to = (
        int(unlocked_rows[-1]["chapter_number"]) if unlocked_rows else 0
    )

    cat_rows = conn.execute(
        """
        SELECT code, entry_type, title, description, unlock_chapter
        FROM catalog_entries
        WHERE book_id = ?
        ORDER BY unlock_chapter ASC, code ASC
        """,
        (book_id,),
    ).fetchall()
    unlocked_catalog = [
        dict(r) for r in cat_rows if (not shield_on) or (int(r["unlock_chapter"]) <= cur_chap)
    ]

    unlocked_chapters = [dict(r) for r in unlocked_rows]
    chapter_highlights = [
        {
            "chapter_number": int(r["chapter_number"]),
            "title": r["title"],
            "summary": (r["summary"] or "").strip(),
        }
        for r in unlocked_rows
    ]
    characters = extract_unlocked_entities(unlocked_chapters, unlocked_catalog, limit=12)

    return {
        "book_id": book["id"],
        "title": book["title"],
        "author": book["author"],
        "genre": book["genre"],
        "description": (book["description"] or "").strip(),
        "up_to_chapter": effective_up_to,
        "total_chapters": total_chapters,
        "spoiler_shield_enabled": bool(shield_on),
        "empty": len(unlocked_chapters) == 0,
        "chapters": unlocked_chapters,
        "chapter_highlights": chapter_highlights,
        "catalog": unlocked_catalog,
        "characters": characters,
    }


def _offline_recap_text(ctx: dict, language: str = "English") -> str:
    if ctx["empty"]:
        blurb = ctx["description"] or "Start reading Chapter 1 to unlock your recap."
        return (
            f"You haven't unlocked any chapters of **{ctx['title']}** yet. "
            f"Here is its spoiler-free premise:\n\n{blurb}"
        )

    highlights = ctx["chapter_highlights"]
    lines = [
        f"Previously in **{ctx['title']}** (Ch. 1–{ctx['up_to_chapter']} of {ctx['total_chapters']}):"
    ]
    for h in highlights[:10]:
        summary = h["summary"] or "Read this chapter in full inside the Reader."
        lines.append(f"- **Ch. {h['chapter_number']} — {h['title']}**: {summary}")
    if len(highlights) > 10:
        lines.append(f"- *(Plus {len(highlights) - 10} more unlocked chapters in the digest below.)*")
    if language == "Khmer":
        lines.append("\n(ចំណាំ៖ នេះជាសេចក្តីសង្ខេប Offline ពីជំពូកដែលបានដោះសោ។ ភ្ជាប់ Ollama ឬ API key ដើម្បីទទួលបានសេចក្តីសង្ខេបជាភាសាខ្មែរ។)")
    return "\n".join(lines)


def _build_recap_messages(ctx: dict, language: str) -> list[dict[str, str]]:
    total_words_budget = 2800
    used_words = 0
    sections: list[str] = []
    chaps = ctx["chapters"]
    # Always prioritize chapter summaries; add brief excerpts within budget
    for ch in chaps:
        summary = (ch.get("summary") or "").strip()
        content = (ch.get("content") or "").strip()
        head = " ".join(content.split()[:120])
        block = f"Chapter {ch['chapter_number']}: {ch['title']}\nSummary: {summary}"
        remaining = total_words_budget - used_words
        if remaining > 160 and head:
            snippet = " ".join(head.split()[: min(120, remaining // 2)])
            block += f"\nExcerpt: {snippet}"
        used_words += len(block.split())
        sections.append(block)
        if used_words >= total_words_budget:
            break

    chars_line = ", ".join(c["name"] for c in ctx["characters"][:10])
    if chars_line:
        sections.append(f"KEY UNLOCKED CHARACTERS/TERMS: {chars_line}")

    system_msg = (
        "You are The Fog Library's spoiler-safe recap narrator. "
        f"Write a crisp 'Previously on…' recap of '{ctx['title']}' strictly covering Chapters 1 through {ctx['up_to_chapter']}. "
        "NEVER mention, hint at, or use outside knowledge of any events, twists, or characters beyond the provided chapters! "
        f"Respond in {language} in 2 short paragraphs followed by 3–5 bullet takeaways."
    )
    user_msg = "\n\n".join(sections)
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


async def generate_book_recap(
    ctx: dict,
    language: str = "English",
    requested_provider: str = "auto",
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
) -> dict:
    """Generate a spoiler-safe recap asynchronously with zero open SQLite connection."""
    t0 = time.perf_counter()
    if ctx["empty"]:
        recap_text = _offline_recap_text(ctx, language)
        return {
            "book_id": ctx["book_id"],
            "title": ctx["title"],
            "up_to_chapter": 0,
            "total_chapters": ctx["total_chapters"],
            "spoiler_shield_enabled": ctx["spoiler_shield_enabled"],
            "recap": recap_text,
            "chapter_highlights": [],
            "characters": [],
            "provider": "extractive",
            "model": None,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    provider, model, _ = await resolve_provider(
        requested_provider=requested_provider,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        gemini_api_key=gemini_api_key,
        openai_api_key=openai_api_key,
    )

    recap_text = ""
    used_provider = "extractive"
    used_model = None
    messages = _build_recap_messages(ctx, language)

    if provider != "extractive":
        try:
            if provider == "ollama" and model:
                recap_text = await _call_ollama(messages, model, ollama_base_url or settings.ollama_base_url)
                if recap_text:
                    used_provider, used_model = f"ollama ({model})", model
            elif provider == "gemini":
                key = gemini_api_key or settings.gemini_api_key
                recap_text = await _call_gemini(messages, key, model or settings.gemini_model)
                if recap_text:
                    used_provider, used_model = f"gemini ({model or settings.gemini_model})", model
            elif provider == "openai":
                key = openai_api_key or settings.openai_api_key
                recap_text = await _call_openai(
                    messages, key, settings.openai_base_url, model or settings.openai_model
                )
                if recap_text:
                    used_provider, used_model = f"openai ({model or settings.openai_model})", model
        except Exception as exc:
            logger.warning("Recap provider %s failed: %s", provider, exc)

    if not recap_text:
        recap_text = _offline_recap_text(ctx, language)
        used_provider, used_model = "extractive", None

    return {
        "book_id": ctx["book_id"],
        "title": ctx["title"],
        "up_to_chapter": ctx["up_to_chapter"],
        "total_chapters": ctx["total_chapters"],
        "spoiler_shield_enabled": ctx["spoiler_shield_enabled"],
        "recap": recap_text,
        "chapter_highlights": ctx["chapter_highlights"],
        "characters": ctx["characters"],
        "provider": used_provider,
        "model": used_model,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
