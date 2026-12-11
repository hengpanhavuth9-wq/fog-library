"""Multi-turn Transformer AI Librarian Chatbot with intent detection and Spoiler-Safe RAG."""

from __future__ import annotations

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
    r"chapter|ch\.|who is|who was|what happens|what happened|why did|how did|"
    r"explain|summarize|summary|quote|character|ending|formula|sequence|"
    r"potion|bm25|rrf|attention|sharpe|morlock|eloi|darcy|wickham|adler|dorian"
    r")\b",
    re.IGNORECASE,
)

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


def classify_user_intent(
    message: str,
    books: list[dict],
    active_book_id: str | None = None,
) -> tuple[str, str | None]:
    """Return (intent: 'chat_discovery' | 'book_rag', detected_book_id)."""
    msg = message.strip()
    low = msg.lower()

    detected_book = active_book_id
    if not detected_book:
        for alias, bid in BOOK_ALIASES:
            if alias in low:
                detected_book = bid
                break
        if not detected_book:
            for b in books:
                if b["title"].lower() in low:
                    detected_book = b["id"]
                    break

    if DISCOVERY_PATTERNS.search(low) and not BOOK_FACT_CUES.search(low):
        return "chat_discovery", detected_book

    # Very short greeting without question words -> discovery
    words = low.split()
    if len(words) <= 3 and not BOOK_FACT_CUES.search(low) and "?" not in msg:
        if any(g in words for g in ("hi", "hello", "hey", "yo", "sup", "thanks", "thank")):
            return "chat_discovery", detected_book

    return "book_rag", detected_book


def _format_bookshelf_inventory(books: list[dict]) -> str:
    lines = []
    for b in books[:80]:
        lines.append(
            f"- {b['title']} by {b['author']} ({b['genre']}, {b['chapter_count']} chapters; "
            f"reader bookmark: Ch. {b['current_chapter']}/{b['chapter_count']})"
        )
    return "\n".join(lines)


def build_transformer_chat_messages(
    user_message: str,
    history: list[dict],
    books: list[dict],
    search_result: dict | None,
    intent: str,
    language: str,
    scope_label: str,
) -> list[dict[str, str]]:
    inventory = _format_bookshelf_inventory(books)

    hits = (search_result or {}).get("hits") or []
    catalog_hits = (search_result or {}).get("matching_catalog") or []
    trace = (search_result or {}).get("trace") or {}
    held_back = trace.get("held_back_chunks", 0)

    evidence_sections = []
    for h in hits:
        evidence_sections.append(
            f"[{h['citation']}] {h['book_title']} — Ch. {h['chapter_number']} ({h['chapter_title']}):\n{h['content']}"
        )
    if catalog_hits:
        cat_text = "\n".join(
            f"- {c['code']} ({c['entry_type']}, unlocks Ch. {c['unlock_chapter']}): {c['title']} — {c['description']}"
            for c in catalog_hits[:4]
        )
        evidence_sections.append("UNLOCKED CATALOG NOTES:\n" + cat_text)

    system_prompt = (
        "You are The Fog Librarian, a warm, perceptive AI reading assistant powered by a Transformer language model. "
        "Your job is two-fold:\n"
        "1. Understand the reader's needs, mood, study goals, or questions through natural conversation—asking a concise helpful follow-up question when recommending books.\n"
        "2. Answer book and chapter questions strictly from the UNLOCKED EVIDENCE PASSAGES below.\n\n"
        "CRITICAL SPOILER-SAFETY RULES:\n"
        "- NEVER reveal or hint at plot events past the user's current bookmark.\n"
        "- If evidence passages do not contain the answer (or chapters are held back by the Spoiler Shield), state clearly that it is not in what they have unlocked yet.\n"
        "- Cite unlocked evidence inline using exact tags like [C1] or [C2] immediately after supported claims.\n"
        f"- Always reply in {language}. Keep replies clear, engaging, and concise (around 3–6 sentences or crisp bullet points).\n\n"
        f"LIBRARY BOOKSHELF:\n{inventory}"
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    # Include up to last 8 conversational turns for true multi-turn context
    for turn in history[-8:]:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    if evidence_sections:
        enriched_user = (
            f"CURRENT SCOPE: {scope_label} (Held back by Spoiler Shield: {held_back} passages)\n\n"
            f"UNLOCKED EVIDENCE PASSAGES:\n" + "\n\n".join(evidence_sections) + f"\n\nUSER MESSAGE: {user_message}"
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
) -> str:
    if intent == "chat_discovery":
        low = user_message.lower()
        matched = [
            b
            for b in books
            if any(
                kw in f"{b['title']} {b['genre']} {b['description']}".lower()
                for kw in re.findall(r"[a-z0-9]+", low)
                if len(kw) >= 3
            )
        ]
        picks = matched[:4] if matched else books[:4]
        if language == "Khmer":
            lines = "\n".join(f"- **{b['title']}** ({b['genre']}, {b['chapter_count']} ជំពូក)" for b in picks)
            return (
                "សួស្តី! ខ្ញុំជាបណ្ណារក្ស AI របស់អ្នក។ នេះជាសៀវភៅមួយចំនួននៅលើធ្នើររបស់អ្នក៖\n\n"
                f"{lines}\n\nតើអ្នកចង់អានប្រភេទណា ឬសួរអំពីជំពូកណាមួយ?"
            )
        bullets = "\n".join(
            f"- **{b['title']}** by {b['author']} — *{b['genre']}* ({b['chapter_count']} chapters, bookmark Ch. {b['current_chapter']})"
            for b in picks
        )
        return (
            f"Hello! I'm your AI Librarian across **{len(books)} books** in your library. "
            "Here are a few great places to jump in:\n\n"
            f"{bullets}\n\n"
            "Tell me what mood, genre, or topic you're looking for—or ask a question about any book or chapter!"
        )

    res = search_result or {"hits": [], "trace": {"held_back_chunks": 0, "unlocked_chunks": 0}}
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


async def stream_chat_turn(
    conn: sqlite3.Connection,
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
) -> AsyncIterator[tuple[str, dict]]:
    """Run intent detection + Spoiler-Safe RAG + Transformer streaming response."""
    t0 = time.perf_counter()
    intent, detected_book = classify_user_intent(user_message, books, book_id)

    retrieval_book_id = book_id if book_id else (detected_book if intent == "book_rag" else None)
    search_res: dict | None = None
    if intent == "book_rag" or book_id or chapter_id:
        search_res = search_library(
            conn=conn,
            user_id=user_id,
            query=user_message,
            book_id=retrieval_book_id,
            chapter_id=chapter_id if book_id else None,
            mode=mode,
            respect_spoilers=True,
            top_k=top_k,
        )
    else:
        # Discovery mode still runs lightweight search if user named a theme/keyword
        search_res = search_library(
            conn=conn,
            user_id=user_id,
            query=user_message,
            book_id=None,
            chapter_id=None,
            mode=mode,
            respect_spoilers=True,
            top_k=min(3, top_k),
        )

    yield "trace", {
        "intent": intent,
        "scope_label": scope_label,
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
        scope_label=scope_label,
    )

    # If book_rag found zero unlocked hits and the provider is extractive, explain spoiler shield cleanly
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
        except Exception:
            if emitted:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                yield "done", {"provider": prov_label, "model": model, "intent": intent, "total_ms": elapsed}
                return

    # Non-streaming Transformer providers (Gemini / OpenAI) -> fallback to offline
    text = ""
    used_provider = "extractive"
    used_model = model
    if provider == "gemini":
        try:
            key = gemini_api_key or settings.gemini_api_key
            text = await _call_gemini(messages, key, model or settings.gemini_model)
            if text:
                used_provider = f"gemini ({model or settings.gemini_model})"
        except Exception:
            text = ""
    elif provider == "openai":
        try:
            key = openai_api_key or settings.openai_api_key
            text = await _call_openai(
                messages, key, settings.openai_base_url, model or settings.openai_model
            )
            if text:
                used_provider = f"openai ({model or settings.openai_model})"
        except Exception:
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
            scope_label=scope_label,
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
