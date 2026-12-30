"""Multi-turn Transformer AI Librarian Chatbot with intent detection and Spoiler-Safe RAG."""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from typing import AsyncIterator

from ..config import settings
from .generator import (
    _call_gemini,
    _call_ollama,
    _call_openai,
    _stream_ollama,
    resolve_provider,
    synthesize_extractive_answer,
)
from .retriever import search_library

logger = logging.getLogger("fog_library.chatbot")

PROGRESS_PATTERNS = re.compile(
    r"("
    r"\bhow many (?:chapters?|books?) (?:did|have) i read\b|"
    r"\bwhat (?:have i|did i) read\b|"
    r"\bmy (?:reading )?progress\b|"
    r"\bwhich books (?:have i|did i) read\b|"
    r"\bwhat chapter am i on\b|"
    r"\bwhere did i (?:stop|leave off)\b|"
    r"\bmy bookmarks?\b|"
    r"\bchapters? read so far\b"
    r")",
    re.IGNORECASE,
)

OVERVIEW_PATTERNS = re.compile(
    r"("
    r"\bwhat is it\b|"
    r"\bwhat about\b|"
    r"\bhow about\b|"
    r"\bwhat(?:'s| is) .+ about\b|"
    r"\btell me about\b|"
    r"\boverview of\b|"
    r"\bdescribe (?:the )?book\b|"
    r"\bintroduce\b"
    r")",
    re.IGNORECASE,
)

DISCOVERY_PATTERNS = re.compile(
    r"\b("
    r"hi|hello|hey|good morning|good evening|good afternoon|greetings|"
    r"recommend|suggestion|suggest|what should i read|what to read|"
    r"what books|which books|library have|help me choose|i want to read|"
    r"i feel like reading|in the mood|looking for a book|pick a book|browse"
    r")\b",
    re.IGNORECASE,
)

BOOK_FACT_CUES = re.compile(
    r"\b("
    r"chapter|ch\.|who is|who was|who are|what happens|what happened|why did|how did|"
    r"explain|summarize|summary|quote|character|characters|protagonist|protagonists|"
    r"ending|formula|sequence|potion|bm25|rrf|attention|sharpe|morlock|eloi|darcy|wickham|adler|dorian"
    r")\b",
    re.IGNORECASE,
)

FOLLOWUP_REF_PATTERNS = re.compile(
    r"\b("
    r"these|those|them|they|their|this book|that book|both|all of them|each of them|"
    r"each one|which one|the first|the second|the third|main characters?|protagonists?|compare"
    r")\b",
    re.IGNORECASE,
)

GENRE_KEYWORD_SYNONYMS: dict[str, tuple[str, ...]] = {
    "fantasy": ("fantasy", "magic", "magical", "wonderland", "oz", "neverland", "fairy", "jungle", "ghost", "supernatural", "myth", "legend", "adventure", "mystery"),
    "scifi": ("science fiction", "sci-fi", "time", "future", "space", "mars", "submarine", "scientific", "voyage"),
    "sci": ("science fiction", "sci-fi", "time", "future", "space", "scientific"),
    "mystery": ("mystery", "detective", "sherlock", "holmes", "murder", "crime", "poirot", "clue"),
    "horror": ("horror", "gothic", "vampire", "dracula", "frankenstein", "monster", "supernatural", "terror"),
    "romance": ("romance", "love", "pride", "marriage", "eyre", "prejudice", "bronte", "austen"),
    "philosophy": ("philosophy", "stoic", "ethics", "republic", "meditations", "prince", "political", "wisdom"),
    "history": ("history", "historical", "cambodia", "angkor", "indochina", "siam", "travel", "war", "biography"),
    "cambodia": ("cambodia", "khmer", "angkor", "indochina", "siam", "mekong"),
    "adventure": ("adventure", "island", "pirate", "treasure", "jungle", "voyage", "odyssey", "sea"),
    "classic": ("classic", "literature", "novel", "victorian"),
}

BOOK_ALIASES: list[tuple[str, str]] = [
    ("lord of the mysteries", "book_lotm_v1"),
    ("lotm", "book_lotm_v1"),
    ("klein moretti", "book_lotm_v1"),
    ("the fool", "book_lotm_v1"),
    ("frankenstein", "book_frankenstein"),
    ("art of war", "book_art_of_war"),
    ("sun tzu", "book_art_of_war"),
    ("rag systems", "book_rag_systems"),
    ("sherlock", "book_sherlock"),
    ("holmes", "book_sherlock"),
    ("meditations", "book_meditations"),
    ("marcus aurelius", "book_meditations"),
    ("the prince", "book_prince"),
    ("machiavelli", "book_prince"),
    ("pride and prejudice", "book_pride"),
    ("elizabeth bennet", "book_pride"),
    ("time machine", "book_time_machine"),
    ("morlock", "book_time_machine"),
    ("dorian gray", "book_dorian"),
    ("transformers", "book_transformers"),
    ("modern llms", "book_transformers"),
    ("quantitative thinking", "book_quant_finance"),
    ("financial markets", "book_quant_finance"),
]


def _title_variants(title: str) -> list[str]:
    t = re.sub(r"\s+", " ", (title or "").lower()).strip()
    if not t:
        return []
    variants = [t]
    no_brackets = re.sub(r"\s*[\[\(].*?[\]\)]", "", t).strip()
    if no_brackets and no_brackets != t:
        variants.append(no_brackets)
    head = re.split(r"\s*[:;]\s*", no_brackets or t, maxsplit=1)[0].strip()
    if head and head not in variants:
        variants.append(head)
    for base in list(variants):
        no_art = re.sub(r"^(?:the|a|an)\s+", "", base).strip()
        if no_art and no_art not in variants:
            variants.append(no_art)
    return variants


def _extract_books_from_text(text: str, books: list[dict]) -> list[dict]:
    """Return real library books mentioned in text, ordered by first appearance."""
    low = (text or "").lower()
    if not low.strip():
        return []

    found: dict[str, tuple[int, dict]] = {}
    for b in books:
        title_l = re.sub(r"\s+", " ", (b.get("title") or "").lower()).strip()
        for cand in _title_variants(title_l):
            if cand != title_l and len(cand) < 5:
                continue
            m = re.search(rf"(?<![a-z0-9]){re.escape(cand)}(?![a-z0-9])", low)
            if m:
                prev = found.get(b["id"])
                if prev is None or m.start() < prev[0]:
                    found[b["id"]] = (m.start(), b)

    by_id = {b["id"]: b for b in books}
    for alias, bid in BOOK_ALIASES:
        if bid in by_id and bid not in found:
            m = re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", low)
            if m:
                found[bid] = (m.start(), by_id[bid])

    ordered = sorted(found.values(), key=lambda pair: pair[0])
    return [b for _, b in ordered]


def _resolve_referenced_books(
    user_message: str,
    history: list[dict],
    books: list[dict],
    active_book_id: str | None,
) -> list[dict]:
    """Resolve explicit book titles OR pronoun follow-ups ('these', 'those') from recent chat turns."""
    if active_book_id:
        match = next((b for b in books if b["id"] == active_book_id), None)
        return [match] if match else []

    direct = _extract_books_from_text(user_message, books)
    if direct:
        return direct[:6]

    low = (user_message or "").lower()
    is_followup = bool(FOLLOWUP_REF_PATTERNS.search(low)) or (
        len(low.split()) <= 10 and bool(BOOK_FACT_CUES.search(low))
    )
    if is_followup and history:
        for turn in reversed(history[-6:]):
            content = (turn.get("content") or "").strip()
            if not content:
                continue
            refs = _extract_books_from_text(content, books)
            if refs:
                return refs[:6]
    return []


def _find_discovery_shelf_matches(user_message: str, books: list[dict], limit: int = 8) -> list[dict]:
    """Rank real books in the library matching the user's discovery mood/genre keywords."""
    raw_tokens = re.findall(r"[a-z0-9]+", (user_message or "").lower())
    expanded: set[str] = {t for t in raw_tokens if len(t) >= 3}
    for tok in list(expanded):
        if tok in GENRE_KEYWORD_SYNONYMS:
            expanded.update(GENRE_KEYWORD_SYNONYMS[tok])

    scored: list[tuple[int, dict]] = []
    for b in books:
        title_l = (b.get("title") or "").lower()
        genre_l = (b.get("genre") or "").lower()
        desc_l = (b.get("description") or "").lower()
        auth_l = (b.get("author") or "").lower()
        score = 0
        for kw in expanded:
            if kw in genre_l:
                score += 4
            if kw in title_l:
                score += 4
            if kw in desc_l or kw in auth_l:
                score += 2
        if score > 0:
            scored.append((score, b))

    scored.sort(key=lambda item: (item[0], item[1].get("chapter_count", 0)), reverse=True)
    if scored:
        return [b for _, b in scored[:limit]]
    return books[:limit]


def _detect_book_in_message(low: str, books: list[dict], active_book_id: str | None) -> str | None:
    if active_book_id:
        return active_book_id
    for alias, bid in BOOK_ALIASES:
        if alias in low:
            # Verify the alias book actually exists in the current library
            if any(b["id"] == bid for b in books):
                return bid
    # Match longest book title first so "The Art of War" matches before shorter substrings
    for b in sorted(books, key=lambda x: len(x.get("title", "")), reverse=True):
        title_l = (b.get("title") or "").lower().strip()
        if not title_l:
            continue
        if title_l in low:
            return b["id"]
        short = re.sub(r"^(?:the|a|an)\s+", "", title_l)
        if len(short) >= 5 and short in low:
            return b["id"]
    return None


def classify_user_intent(
    message: str,
    books: list[dict],
    active_book_id: str | None = None,
) -> tuple[str, str | None]:
    """Return (intent, detected_book_id)."""
    msg = message.strip()
    low = msg.lower()
    detected_book = _detect_book_in_message(low, books, active_book_id)

    if PROGRESS_PATTERNS.search(low):
        return "reading_progress", detected_book

    words = low.split()
    if detected_book and (
        OVERVIEW_PATTERNS.search(low)
        or (len(words) <= 6 and not BOOK_FACT_CUES.search(low) and not DISCOVERY_PATTERNS.search(low))
    ):
        return "book_overview", detected_book

    if DISCOVERY_PATTERNS.search(low) and not BOOK_FACT_CUES.search(low):
        return "chat_discovery", detected_book

    if len(words) <= 3 and not BOOK_FACT_CUES.search(low) and "?" not in msg:
        if any(g in words for g in ("hi", "hello", "hey", "yo", "sup", "thanks", "thank")):
            return "chat_discovery", detected_book

    return "book_rag", detected_book


def _format_bookshelf_inventory(books: list[dict]) -> str:
    lines = []
    for b in books[:80]:
        lines.append(
            f"- {b['title']} by {b['author']} ({b['genre']}, {b['chapter_count']} ch., "
            f"bookmark Ch. {b['current_chapter']}/{b['chapter_count']})"
        )
    return "\n".join(lines)


def _fetch_reading_progress_summary(
    conn: sqlite3.Connection,
    user_id: str | None,
    books: list[dict],
) -> dict:
    """Summarize real per-user reading progress from SQLite."""
    book_by_id = {b["id"]: b for b in books}
    entries: list[dict] = []

    if user_id:
        rows = conn.execute(
            """
            SELECT rp.book_id, rp.current_chapter, rp.spoiler_shield_enabled,
                   rp.last_chapter_id, rp.last_read_at,
                   cp.chapter_number AS last_chap_num, cp.title AS last_chap_title
            FROM reading_progress rp
            LEFT JOIN chapters cp ON cp.id = rp.last_chapter_id
            WHERE rp.user_id = ?
            ORDER BY COALESCE(rp.last_read_at, rp.updated_at) DESC
            """,
            (user_id,),
        ).fetchall()
        for r in rows:
            b = book_by_id.get(r["book_id"])
            if not b:
                continue
            if not r["last_read_at"] and int(r["current_chapter"]) == 0:
                continue
            entries.append(
                {
                    "book_id": r["book_id"],
                    "title": b["title"],
                    "current_chapter": int(r["current_chapter"]),
                    "chapter_count": int(b["chapter_count"]),
                    "last_chapter_number": r["last_chap_num"] or int(r["current_chapter"]) or 1,
                    "last_chapter_title": r["last_chap_title"] or "",
                    "spoiler_shield_enabled": bool(r["spoiler_shield_enabled"]),
                    "last_read_at": r["last_read_at"],
                }
            )

    total_chapters_read = sum(e["current_chapter"] for e in entries)
    return {
        "books_started": len(entries),
        "total_chapters_read": total_chapters_read,
        "entries": entries,
    }


def build_transformer_chat_messages(
    user_message: str,
    history: list[dict],
    books: list[dict],
    search_result: dict | None,
    intent: str,
    language: str,
    scope_label: str,
    progress_summary: dict | None = None,
    target_book: dict | None = None,
    referenced_books: list[dict] | None = None,
    discovery_matches: list[dict] | None = None,
    user_notes: list[dict] | None = None,
) -> list[dict[str, str]]:
    inventory = _format_bookshelf_inventory(books)

    hits = (search_result or {}).get("hits") or []
    catalog_hits = (search_result or {}).get("matching_catalog") or []
    trace = (search_result or {}).get("trace") or {}
    held_back = trace.get("held_back_chunks", 0)

    evidence_sections = []
    if progress_summary is not None:
        lines = [
            f"READER PROGRESS SUMMARY: {progress_summary['books_started']} books started, "
            f"{progress_summary['total_chapters_read']} chapters read across the library."
        ]
        for e in progress_summary["entries"]:
            lines.append(
                f"- {e['title']}: Ch. {e['current_chapter']} / {e['chapter_count']} "
                f"(last opened: Ch. {e['last_chapter_number']} {e['last_chapter_title']})"
            )
        evidence_sections.append("\n".join(lines))

    if discovery_matches:
        pick_lines = []
        for b in discovery_matches:
            blurb = re.sub(r"\s+", " ", (b.get("description") or b.get("subtitle") or "").strip())[:220]
            pick_lines.append(f"- {b['title']} by {b['author']} ({b['genre']}, {b['chapter_count']} ch.): {blurb}")
        evidence_sections.append(
            "MATCHING BOOKS AVAILABLE IN THIS LIBRARY (RECOMMEND STRICTLY FROM THIS LIST OR LIBRARY BOOKSHELF):\n"
            + "\n".join(pick_lines)
        )

    focus_books = referenced_books if referenced_books else ([target_book] if target_book is not None else [])
    if focus_books and intent != "chat_discovery":
        ref_lines = []
        for b in focus_books:
            syn = re.sub(r"\s+", " ", (b.get("description") or b.get("subtitle") or "No synopsis available.").strip())
            ref_lines.append(
                f"- {b['title']} by {b['author']} ({b['genre']}, {b['chapter_count']} chapters; "
                f"bookmark: Ch. {b['current_chapter']}/{b['chapter_count']})\n  Stage-0 Synopsis: {syn}"
            )
        evidence_sections.append(
            "BOOKS CURRENTLY BEING DISCUSSED (ANSWER STRICTLY ABOUT THESE BOOKS ONLY):\n"
            + "\n".join(ref_lines)
        )

    for h in hits:
        evidence_sections.append(
            f"[{h['citation']}] {h['book_title']} — Ch. {h['chapter_number']} ({h['chapter_title']}):\n{h['content']}"
        )
    if catalog_hits:
        cat_text = "\n".join(
            f"- {c.get('book_title', '')} · {c['code']} ({c['entry_type']}, unlocks Ch. {c['unlock_chapter']}): {c['title']} — {c['description']}"
            for c in catalog_hits[:6]
        )
        evidence_sections.append("UNLOCKED CATALOG NOTES:\n" + cat_text)
    if user_notes:
        note_lines = []
        for n in user_notes[:8]:
            quote_part = f'Quote: "{n["quote"]}"' if n.get("quote") else ""
            note_part = f"Note: {n['note']}" if n.get("note") else ""
            detail = " — ".join(p for p in (quote_part, note_part) if p)
            note_lines.append(f"- {n['book_title']} Ch. {n['chapter_number']}: {detail}")
        evidence_sections.append(
            "READER'S PERSONAL NOTES & HIGHLIGHTS (SPOILER-SAFE):\n" + "\n".join(note_lines)
        )

    system_prompt = (
        "You are The Fog Librarian, a warm, perceptive AI reading assistant powered by a Transformer language model. "
        "Your job is two-fold:\n"
        "1. Understand the reader's needs, reading progress, mood, or book-overview questions naturally—using Stage 0 synopses and real books on the bookshelf.\n"
        "2. Answer book and chapter plot/content questions strictly from the UNLOCKED EVIDENCE PASSAGES and BOOKS CURRENTLY BEING DISCUSSED below.\n\n"
        "CRITICAL GROUNDING & ANTI-HALLUCINATION RULES:\n"
        "- ONLY recommend, list, or cite books that appear verbatim in LIBRARY BOOKSHELF below. NEVER invent or pad recommendations with outside books (e.g., Narnia, Lord of the Rings, Harry Potter) if they are not in LIBRARY BOOKSHELF.\n"
        "- When BOOKS CURRENTLY BEING DISCUSSED is provided, answer STRICTLY about ONLY those books—NEVER bring in characters, plot details, or titles from other unrelated books in the library.\n"
        "- NEVER reveal or hint at plot events past the user's current bookmark.\n"
        "- If unlocked passages do not name a detail (or chapters are held back by Spoiler Shield), say so honestly instead of guessing from another book.\n"
        "- Cite unlocked evidence inline using exact tags like [C1] or [C2] immediately after supported claims.\n"
        f"- Always reply in {language}. Keep replies clear, engaging, and concise.\n\n"
        f"LIBRARY BOOKSHELF ({len(books)} books):\n{inventory}"
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for turn in history[-8:]:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    if evidence_sections:
        enriched_user = (
            f"CURRENT SCOPE: {scope_label} (Intent: {intent}, Held back by Spoiler Shield: {held_back} passages)\n\n"
            "CONTEXT:\n" + "\n\n".join(evidence_sections) + f"\n\nUSER MESSAGE: {user_message}"
        )
    else:
        enriched_user = (
            f"CURRENT SCOPE: {scope_label} (Intent: {intent}, Held back by Spoiler Shield: {held_back} passages)\n\n"
            f"USER MESSAGE: {user_message}"
        )

    messages.append({"role": "user", "content": enriched_user})
    return messages


def synthesize_offline_chat_reply(
    user_message: str,
    books: list[dict],
    search_result: dict | None,
    intent: str,
    language: str,
    scope_label: str,
    progress_summary: dict | None = None,
    target_book: dict | None = None,
    referenced_books: list[dict] | None = None,
    discovery_matches: list[dict] | None = None,
    user_notes: list[dict] | None = None,
) -> str:
    if user_notes and _NOTES_QUERY_RE.search(user_message or ""):
        lines = []
        for n in user_notes[:8]:
            parts = []
            if n.get("quote"):
                parts.append(f'"{n["quote"]}"')
            if n.get("note"):
                parts.append(f"— {n['note']}")
            lines.append(f"- **{n['book_title']}** (Ch. {n['chapter_number']}): {' '.join(parts)}")
        return "Here are your matching spoiler-safe highlights and notes:\n\n" + "\n".join(lines)

    if intent == "reading_progress":
        ps = progress_summary or {"books_started": 0, "total_chapters_read": 0, "entries": []}
        if not ps["entries"]:
            if language == "Khmer":
                return "អ្នកមិនទាន់បានបើកអានជំពូកណាមួយនៅឡើយទេ។ សូមជ្រើសរើសសៀវភៅពី Library ដើម្បីចាប់ផ្តើមអានជំពូកទី ១។"
            return (
                "You haven't opened any chapters in this session yet (0 chapters read so far). "
                "Open any book in **Library** to start at Chapter 1, and your reading progress will update automatically."
            )
        if language == "Khmer":
            lines = "\n".join(
                f"- **{e['title']}** — ជំពូកទី {e['current_chapter']} / {e['chapter_count']}"
                for e in ps["entries"]
            )
            return f"អ្នកបានចាប់ផ្តើមអាន **{ps['books_started']} ក្បាល** (សរុប **{ps['total_chapters_read']} ជំពូក**)៖\n\n{lines}"
        lines = "\n".join(
            f"- **{e['title']}** — Ch. {e['current_chapter']} / {e['chapter_count']}"
            + (f" *(last opened: Ch. {e['last_chapter_number']}: {e['last_chapter_title']})*" if e["last_chapter_title"] else "")
            for e in ps["entries"]
        )
        return (
            f"So far you have read **{ps['total_chapters_read']} chapters** across **{ps['books_started']} "
            f"book{'s' if ps['books_started'] != 1 else ''}**:\n\n{lines}"
        )

    if intent == "book_overview" and target_book is not None:
        blurb = (target_book.get("description") or target_book.get("subtitle") or "").strip()
        shield_note = (
            f"Your Spoiler Shield bookmark is currently at **Ch. {target_book['current_chapter']} / {target_book['chapter_count']}**."
            if target_book.get("spoiler_shield_enabled")
            else f"It has **{target_book['chapter_count']} chapters** ready to read from Chapter 1."
        )
        if language == "Khmer":
            return (
                f"**{target_book['title']}** និពន្ធដោយ {target_book['author']} ({target_book['genre']}, "
                f"{target_book['chapter_count']} ជំពូក)៖\n\n{blurb}"
            )
        return (
            f"**{target_book['title']}** by {target_book['author']} (*{target_book['genre']}*):\n\n"
            f"{blurb}\n\n{shield_note}"
        )

    if intent == "chat_discovery":
        picks = discovery_matches if discovery_matches else _find_discovery_shelf_matches(user_message, books, limit=5)
        if language == "Khmer":
            lines = "\n".join(f"- **{b['title']}** ({b['genre']}, {b['chapter_count']} ជំពូក)" for b in picks)
            return (
                "សួស្តី! ខ្ញុំជាបណ្ណារក្ស AI របស់អ្នក។ នេះជាសៀវភៅមួយចំនួននៅលើធ្នើររបស់អ្នក៖\n\n"
                f"{lines}\n\nតើអ្នកចង់អានប្រភេទណា ឬសួរអំពីជំពូកណាមួយ?"
            )
        bullets = "\n".join(
            f"- **{b['title']}** by {b['author']} — *{b['genre']}* ({b['chapter_count']} chapters)"
            for b in picks
        )
        return (
            f"Hello! I'm your AI Librarian across **{len(books)} books** in your library. "
            "Here are a few places to jump in:\n\n"
            f"{bullets}\n\n"
            "Tell me what mood, genre, or topic you're looking for—or ask a question about any book or chapter!"
        )

    res = search_result or {"hits": [], "trace": {"held_back_chunks": 0, "unlocked_chunks": 0}}
    if not res["hits"] and target_book is not None:
        blurb = (target_book.get("description") or target_book.get("subtitle") or "No synopsis available.").strip()
        return f"**{target_book['title']}** by {target_book['author']} (*{target_book['genre']}*):\n\n{blurb}"
    if not res["hits"] and referenced_books:
        bullets = "\n".join(
            f"- **{b['title']}** by {b['author']}: {(b.get('description') or b.get('subtitle') or 'No synopsis available.').strip()}"
            for b in referenced_books
        )
        return (
            f"Based on the books we were discussing ({scope_label}), here is what is available in their spoiler-safe synopses:\n\n"
            f"{bullets}"
        )
    return synthesize_extractive_answer(
        query=user_message,
        hits=res["hits"],
        trace=res["trace"],
        language=language,
        scope_label=scope_label,
    )


def _architecture_label(provider_label: str) -> str:
    low = provider_label.lower()
    if any(k in low for k in ("ollama", "llama", "mistral", "gemini", "openai")):
        return "Transformer (Decoder LLM)"
    return "Hybrid RAG + Extractive"


_NOTES_QUERY_RE = re.compile(
    r"\b(my notes?|my highlights?|highlighted|saved notes?|annotations?|what did i highlight|what did i note)\b",
    re.IGNORECASE,
)


def _fetch_relevant_notes(
    conn: sqlite3.Connection,
    user_id: str | None,
    user_message: str,
    books: list[dict],
    book_id: str | None,
    referenced_books: list[dict],
    limit: int = 8,
) -> list[dict]:
    if not user_id:
        return []
    book_map = {b["id"]: b for b in books}
    scope_ids: list[str] = []
    if book_id:
        scope_ids = [book_id]
    elif referenced_books:
        scope_ids = [b["id"] for b in referenced_books if b.get("id")]

    clauses = ["n.user_id = ?"]
    params: list[object] = [user_id]
    if scope_ids:
        marks = ",".join("?" * len(scope_ids))
        clauses.append(f"n.book_id IN ({marks})")
        params.extend(scope_ids)

    try:
        rows = conn.execute(
            f"""
            SELECT n.id, n.book_id, n.chapter_id, n.chapter_number, n.quote, n.note, n.color,
                   n.updated_at, b.title AS book_title
            FROM reading_notes n
            JOIN books b ON b.id = n.book_id
            WHERE {' AND '.join(clauses)}
            ORDER BY n.updated_at DESC
            LIMIT 60
            """,
            params,
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    if not rows:
        return []

    msg_tokens = set(re.findall(r"[^\W_]{2,}", (user_message or "").lower()))
    is_notes_query = bool(_NOTES_QUERY_RE.search(user_message or ""))
    scored: list[tuple[int, int, dict]] = []
    for idx, r in enumerate(rows):
        b = book_map.get(r["book_id"])
        if b and b.get("spoiler_shield_enabled") and int(r["chapter_number"]) > int(b.get("current_chapter") or 0):
            continue
        hay = f"{r['book_title']} {r['quote']} {r['note']}".lower()
        overlap = sum(1 for tok in msg_tokens if tok in hay)
        if overlap > 0 or is_notes_query:
            scored.append((overlap, -idx, dict(r)))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:limit]]


def prepare_chat_turn(
    conn: sqlite3.Connection,
    user_id: str | None,
    user_message: str,
    history: list[dict],
    books: list[dict],
    book_id: str | None,
    chapter_id: str | None,
    scope_label: str,
    mode: str = "hybrid",
    top_k: int = 6,
) -> dict:
    """Run all synchronous SQLite/RAG retrieval work before opening any async LLM stream."""
    intent, detected_book = classify_user_intent(user_message, books, book_id)
    referenced_books = _resolve_referenced_books(user_message, history, books, book_id)
    if not detected_book and len(referenced_books) == 1:
        detected_book = referenced_books[0]["id"]

    progress_summary = None
    target_book = next((b for b in books if b["id"] == (book_id or detected_book)), None)
    search_res: dict | None = None
    discovery_matches: list[dict] = []
    effective_scope_label = scope_label
    if not book_id and referenced_books and intent != "chat_discovery":
        effective_scope_label = ", ".join(b["title"] for b in referenced_books[:4]) + (
            "…" if len(referenced_books) > 4 else ""
        )

    if intent == "reading_progress":
        progress_summary = _fetch_reading_progress_summary(conn, user_id, books)
    elif intent == "book_overview":
        if target_book and (target_book["current_chapter"] > 0 or not target_book["spoiler_shield_enabled"]):
            search_res = search_library(
                conn=conn,
                user_id=user_id,
                query=user_message,
                book_id=target_book["id"],
                chapter_id=None,
                mode=mode,
                respect_spoilers=True,
                top_k=min(3, top_k),
            )
    elif intent == "chat_discovery":
        discovery_matches = _find_discovery_shelf_matches(user_message, books, limit=8)
    elif intent == "book_rag" or book_id or chapter_id:
        retrieval_book_id = book_id if book_id else (referenced_books[0]["id"] if len(referenced_books) == 1 else None)
        retrieval_book_ids = (
            [b["id"] for b in referenced_books]
            if (not book_id and len(referenced_books) > 1)
            else None
        )
        search_res = search_library(
            conn=conn,
            user_id=user_id,
            query=user_message,
            book_id=retrieval_book_id,
            book_ids=retrieval_book_ids,
            chapter_id=chapter_id if book_id else None,
            mode=mode,
            respect_spoilers=True,
            top_k=top_k,
        )
        # Ensure multi-book follow-ups don't get dominated by a single large book in combined ranking
        if retrieval_book_ids and search_res:
            present_bids = {h["book_id"] for h in search_res["hits"]}
            extra_hits: list[dict] = []
            for rb in referenced_books:
                if rb["id"] not in present_bids and (rb["current_chapter"] > 0 or not rb["spoiler_shield_enabled"]):
                    sub = search_library(
                        conn=conn,
                        user_id=user_id,
                        query=user_message,
                        book_id=rb["id"],
                        mode=mode,
                        respect_spoilers=True,
                        top_k=1,
                    )
                    if sub["hits"]:
                        extra_hits.append(sub["hits"][0])
            if extra_hits:
                combined = list(search_res["hits"][: max(1, top_k - len(extra_hits))]) + extra_hits
                for idx, h in enumerate(combined[:top_k], start=1):
                    h["citation"] = f"C{idx}"
                search_res["hits"] = combined[:top_k]

    user_notes = _fetch_relevant_notes(
        conn=conn,
        user_id=user_id,
        user_message=user_message,
        books=books,
        book_id=book_id,
        referenced_books=referenced_books,
    )

    return {
        "intent": intent,
        "target_book": target_book,
        "referenced_books": referenced_books,
        "progress_summary": progress_summary,
        "search_res": search_res,
        "discovery_matches": discovery_matches,
        "user_notes": user_notes,
        "effective_scope_label": effective_scope_label,
    }


async def stream_chat_turn(
    conn: sqlite3.Connection | None,
    user_id: str | None,
    user_message: str,
    history: list[dict],
    books: list[dict],
    book_id: str | None,
    chapter_id: str | None,
    scope_label: str,
    language: str = "English",
    mode: str = "hybrid",
    top_k: int = 6,
    requested_provider: str = "auto",
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
    prepared: dict | None = None,
) -> AsyncIterator[tuple[str, dict]]:
    """Run intent detection + Spoiler-Safe RAG + LLM streaming response without holding DB open."""
    t0 = time.perf_counter()
    if prepared is None:
        if conn is None:
            raise ValueError("Either conn or prepared must be supplied to stream_chat_turn.")
        prepared = prepare_chat_turn(
            conn=conn,
            user_id=user_id,
            user_message=user_message,
            history=history,
            books=books,
            book_id=book_id,
            chapter_id=chapter_id,
            scope_label=scope_label,
            mode=mode,
            top_k=top_k,
        )

    intent = prepared["intent"]
    target_book = prepared["target_book"]
    referenced_books = prepared["referenced_books"]
    progress_summary = prepared["progress_summary"]
    search_res = prepared["search_res"]
    discovery_matches = prepared["discovery_matches"]
    user_notes = prepared.get("user_notes") or []
    effective_scope_label = prepared["effective_scope_label"]

    yield "trace", {
        "intent": intent,
        "scope_label": effective_scope_label,
        "hits": search_res["hits"] if search_res else [],
        "matching_books": search_res["matching_books"] if search_res else [],
        "matching_chapters": search_res["matching_chapters"] if search_res else [],
        "matching_catalog": search_res["matching_catalog"] if search_res else [],
        "trace": search_res["trace"] if search_res else {},
    }

    provider, model, _ = await resolve_provider(
        requested_provider=requested_provider,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        gemini_api_key=gemini_api_key,
        openai_api_key=openai_api_key,
    )

    messages = build_transformer_chat_messages(
        user_message=user_message,
        history=history,
        books=books,
        search_result=search_res,
        intent=intent,
        language=language,
        scope_label=effective_scope_label,
        progress_summary=progress_summary,
        target_book=target_book,
        referenced_books=referenced_books,
        discovery_matches=discovery_matches,
        user_notes=user_notes,
    )

    if provider == "ollama" and model:
        prov_label = f"ollama ({model})"
        yield "meta", {
            "provider": prov_label,
            "model": model,
            "intent": intent,
            "architecture": _architecture_label(prov_label),
        }
        emitted = False
        try:
            async for tok in _stream_ollama(
                messages, model, ollama_base_url or settings.ollama_base_url
            ):
                emitted = True
                yield "token", {"text": tok}
            if emitted:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                yield "done", {"provider": prov_label, "model": model, "intent": intent, "total_ms": elapsed}
                return
        except Exception as exc:
            logger.warning("Chat streaming provider ollama (%s) failed: %s", model, exc)
            if emitted:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                yield "done", {"provider": prov_label, "model": model, "intent": intent, "total_ms": elapsed}
                return

    text = ""
    used_provider = "extractive"
    used_model = model
    if provider == "gemini":
        try:
            key = gemini_api_key or settings.gemini_api_key
            text = await _call_gemini(messages, key, model or settings.gemini_model)
            if text:
                used_provider = f"gemini ({model or settings.gemini_model})"
        except Exception as exc:
            logger.warning("Chat provider gemini failed: %s", exc)
            text = ""
    elif provider == "openai":
        try:
            key = openai_api_key or settings.openai_api_key
            text = await _call_openai(
                messages, key, settings.openai_base_url, model or settings.openai_model
            )
            if text:
                used_provider = f"openai ({model or settings.openai_model})"
        except Exception as exc:
            logger.warning("Chat provider openai failed: %s", exc)
            text = ""

    if not text:
        used_provider = "extractive"
        used_model = None
        text = synthesize_offline_chat_reply(
            user_message=user_message,
            books=books,
            search_result=search_res,
            intent=intent,
            language=language,
            scope_label=effective_scope_label,
            progress_summary=progress_summary,
            target_book=target_book,
            referenced_books=referenced_books,
            discovery_matches=discovery_matches,
            user_notes=user_notes,
        )

    yield "meta", {
        "provider": used_provider,
        "model": used_model,
        "intent": intent,
        "architecture": _architecture_label(used_provider),
    }

    words = text.split(" ")
    for i in range(0, len(words), 4):
        piece = " ".join(words[i : i + 4])
        if i + 4 < len(words):
            piece += " "
        yield "token", {"text": piece}

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    yield "done", {
        "answer": text,
        "provider": used_provider,
        "model": used_model,
        "intent": intent,
        "total_ms": elapsed,
    }
