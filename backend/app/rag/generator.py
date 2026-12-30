"""Grounded spoiler-safe answer generator with Ollama, Gemini, OpenAI, and offline extractive fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import AsyncIterator

import httpx

from ..config import settings
from .retriever import extract_query_tokens

logger = logging.getLogger("fog_library.generator")


EMBEDDING_MODEL_MARKERS = (
    "embed",
    "bge-",
    "e5-",
    "gte-",
    "minilm",
    "paraphrase-",
)


def _is_embedding_model(name: str) -> bool:
    """Return True if an Ollama model tag is an embedding-only model (cannot chat)."""
    nl = (name or "").strip().lower()
    if not nl:
        return False
    return any(marker in nl for marker in EMBEDDING_MODEL_MARKERS)


def _pick_ollama_model(models: list[str], requested: str | None = None) -> str | None:
    chat_models = [m for m in models if not _is_embedding_model(m)]
    if requested and requested in chat_models and not _is_embedding_model(requested):
        return requested
    if settings.ollama_model and settings.ollama_model in chat_models and not _is_embedding_model(settings.ollama_model):
        return settings.ollama_model
    for preferred in ("llama3:latest", "mistral:latest", "llama3.1:latest", "gemma4:latest", "gemma3:latest", "qwen2.5:latest"):
        if preferred in chat_models:
            return preferred
    return chat_models[0] if chat_models else None


async def detect_ollama(base_url: str | None = None) -> dict:
    url = (base_url or settings.ollama_base_url).rstrip("/")
    probe_url = url.replace("://localhost:", "://127.0.0.1:")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(0.8, connect=0.4)) as client:
            resp = await client.get(f"{probe_url}/api/tags")
            if resp.status_code == 200:
                data = resp.json()
                all_models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                chat_models = [m for m in all_models if not _is_embedding_model(m)]
                embedding_models = [m for m in all_models if _is_embedding_model(m)]
                return {
                    "available": True,
                    "base_url": url,
                    "models": chat_models,
                    "default_model": _pick_ollama_model(chat_models),
                    "embedding_models": embedding_models,
                }
    except Exception:
        pass
    return {
        "available": False,
        "base_url": url,
        "models": [],
        "default_model": None,
        "embedding_models": [],
    }


def build_rag_prompt(
    query: str,
    hits: list[dict],
    catalog_hits: list[dict],
    language: str,
    scope_label: str,
) -> list[dict[str, str]]:
    context_blocks = []
    for h in hits:
        context_blocks.append(
            f"[{h['citation']}] {h['book_title']} — Ch. {h['chapter_number']} ({h['chapter_title']}):\n{h['content']}"
        )
    if catalog_hits:
        cat_lines = [
            f"- {c['code']} ({c['entry_type']}, unlocks Ch. {c['unlock_chapter']}): {c['title']} — {c['description']}"
            for c in catalog_hits[:4]
        ]
        context_blocks.append("CATALOG NOTES (UNLOCKED):\n" + "\n".join(cat_lines))

    system_msg = (
        "You are The Fog Library's spoiler-safe research librarian. "
        "Answer ONLY using the provided evidence passages below. "
        "NEVER use outside knowledge of any book, and NEVER reveal or hint at events beyond the provided passages. "
        "Cite sources inline using exact brackets like [C1] or [C2] immediately after each supported claim. "
        "If the passages do not contain the answer, clearly state that it is not in the unlocked chapters the reader has read so far. "
        f"Respond in {language} in 3 to 5 clear, concise sentences (plain prose, no markdown headings)."
    )
    user_msg = (
        f"SEARCH SCOPE: {scope_label}\n\n"
        f"EVIDENCE PASSAGES:\n" + "\n\n".join(context_blocks) + f"\n\nREADER QUESTION: {query}"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def synthesize_extractive_answer(
    query: str,
    hits: list[dict],
    trace: dict,
    language: str,
    scope_label: str,
) -> str:
    held_back = trace.get("held_back_chunks", 0)
    unlocked = trace.get("unlocked_chunks", 0)

    if not hits:
        if unlocked == 0 and held_back > 0:
            if language == "Khmer":
                return (
                    f"មិនទាន់មានជំពូកណាមួយត្រូវបានដោះសោនៅក្នុង {scope_label} នៅឡើយទេ "
                    f"({held_back} វគ្គត្រូវបានលាក់ដោយរបាំងការពារ Spoiler)។ សូមរំកិលចំណាំរបស់អ្នកទៅមុខដើម្បីស្វែងរក។"
                )
            return (
                f"No passages are unlocked yet in {scope_label} "
                f"({held_back} passages are held back by the Spoiler Shield). "
                "Move your reading bookmark forward to unlock chapters."
            )
        if held_back > 0:
            if language == "Khmer":
                return (
                    f"ចម្លើយសម្រាប់សំណួរនេះមិនទាន់មាននៅក្នុងជំពូកដែលអ្នកបានអាននៅឡើយទេ "
                    f"({held_back} វគ្គនៅជំពូកក្រោយត្រូវបានលាក់ដោយ Spoiler Shield)។"
                )
            return (
                f"I could not find that in what you have read so far within {scope_label}. "
                f"{held_back} later passages are currently held back by the Spoiler Shield — "
                "keep reading or advance your bookmark to search further."
            )
        if language == "Khmer":
            return f"មិនមានកថាខណ្ឌដែលត្រូវគ្នានឹងសំណួរនេះនៅក្នុង {scope_label} ទេ។"
        return f"No matching passages were found in {scope_label} for that query."

    tokens = extract_query_tokens(query, drop_stopwords=True)
    # Check if retrieval actually found strong evidence or if everything was weak
    best_bm25 = max(h["bm25_score"] for h in hits)
    best_vec = max(h["vector_score"] for h in hits)
    if best_bm25 == 0.0 and best_vec < 0.12 and held_back > 0:
        if language == "Khmer":
            return (
                f"ព័ត៌មាននេះប្រហែលជាមិនទាន់មាននៅក្នុងជំពូកដែលបានដោះសោនៅឡើយទេ "
                f"({held_back} វគ្គនៅជំពូកក្រោយត្រូវបានការពារពី Spoiler)។ "
                f"វគ្គដែលជិតបំផុតគឺ [{hits[0]['citation']}] ពី {hits[0]['book_title']} ជំពូកទី {hits[0]['chapter_number']}។"
            )
        return (
            f"That topic does not appear strongly in your unlocked chapters yet "
            f"({held_back} later passages are held back by the Spoiler Shield). "
            f"The closest unlocked passage is from {hits[0]['book_title']}, Ch. {hits[0]['chapter_number']} "
            f"“{hits[0]['chapter_title']}” [{hits[0]['citation']}]."
        )

    # Extract complete sentences across top hits, cleaning Gutenberg footnote noise & broken chunk fragments
    scored_sentences: list[tuple[float, str, str]] = []
    seen_sentences: set[str] = set()
    for rank_idx, h in enumerate(hits[:4]):
        cleaned_content = re.sub(r"\[[^\]]{12,}\]", " ", h["content"])
        sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", cleaned_content).strip())
        for s_idx, sent in enumerate(sents):
            sent = re.sub(r"^\d+\.\s+", "", sent.strip()).strip()
            if len(sent) < 28 or sent in seen_sentences:
                continue
            # Drop leading lowercase mid-sentence chunk fragments (e.g. "stratagems, must learn...")
            alpha_chars = [c for c in sent if c.isalpha()]
            if s_idx == 0 and alpha_chars and alpha_chars[0].islower():
                continue
            s_low = sent.lower()
            term_hits = sum(1 for t in tokens if t in s_low)
            if term_hits == 0 and h["vector_score"] < 0.45:
                continue
            seen_sentences.add(sent)
            score = term_hits * 2.5 + (4 - rank_idx) * 0.6 + (0.4 if s_idx == 0 else 0.0)
            scored_sentences.append((score, sent, h["citation"]))

    scored_sentences.sort(key=lambda x: x[0], reverse=True)
    chosen = scored_sentences[:3]
    if not chosen:
        if language == "Khmer":
            return f"មិនមានកថាខណ្ឌដែលឆ្លើយសំណួរនេះដោយផ្ទាល់នៅក្នុង {scope_label} ទេ។"
        return (
            f"I could not find a direct passage answering that cleanly in {scope_label}. "
            f"Try naming a specific topic or opening the book directly."
        )

    # Order chosen sentences naturally by citation order for smoother reading
    chosen.sort(key=lambda x: int(x[2][1:]))
    parts = [f"{sent} [{cit}]" for _, sent, cit in chosen]
    body = " ".join(parts)

    if language == "Khmer":
        cites = ", ".join(f"[{h['citation']}] ({h['book_title']} ជំពូក {h['chapter_number']})" for h in hits[:3])
        return (
            f"ផ្អែកតាមអត្ថបទដែលបានដោះសោ ({cites})៖ {body}\n\n"
            "(ចំណាំ៖ កំពុងដំណើរការក្នុង Extractive Search Mode — ភ្ជាប់ Ollama ឬ API key ដើម្បីបកប្រែ និងសង្ខេបជាភាសាខ្មែរពេញលេញ។)"
        )
    return body


async def resolve_provider(
    requested_provider: str,
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
) -> tuple[str, str | None, list[str]]:
    """Return (provider_name, selected_model, available_ollama_models)."""
    req = (requested_provider or "auto").lower()
    ollama_info = await detect_ollama(ollama_base_url)
    ollama_models = ollama_info["models"]

    if req == "extractive":
        return "extractive", None, ollama_models
    if req == "ollama":
        if ollama_info["available"] and ollama_models:
            return "ollama", _pick_ollama_model(ollama_models, ollama_model), ollama_models
        return "extractive", None, ollama_models
    if req == "gemini":
        if gemini_api_key or settings.gemini_api_key:
            return "gemini", settings.gemini_model, ollama_models
        return "extractive", None, ollama_models
    if req == "openai":
        if openai_api_key or settings.openai_api_key:
            return "openai", settings.openai_model, ollama_models
        return "extractive", None, ollama_models

    # Auto chain: Ollama -> Gemini -> OpenAI -> Extractive
    if ollama_info["available"] and ollama_models:
        return "ollama", _pick_ollama_model(ollama_models, ollama_model), ollama_models
    if gemini_api_key or settings.gemini_api_key:
        return "gemini", settings.gemini_model, ollama_models
    if openai_api_key or settings.openai_api_key:
        return "openai", settings.openai_model, ollama_models
    return "extractive", None, ollama_models


async def _call_ollama(
    messages: list[dict[str, str]],
    model: str,
    base_url: str,
) -> str:
    clean_url = base_url.rstrip("/").replace("://localhost:", "://127.0.0.1:")
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=3.0)) as client:
        resp = await client.post(
            f"{clean_url}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.2},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return (data.get("message", {}).get("content") or "").strip()


async def _stream_ollama(
    messages: list[dict[str, str]],
    model: str,
    base_url: str,
) -> AsyncIterator[str]:
    clean_url = base_url.rstrip("/").replace("://localhost:", "://127.0.0.1:")
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=3.0)) as client:
        async with client.stream(
            "POST",
            f"{clean_url}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": True,
                "options": {"temperature": 0.2},
            },
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done"):
                    break


async def _call_gemini(
    messages: list[dict[str, str]],
    api_key: str,
    model: str,
) -> str:
    system_text = "\n".join(m["content"] for m in messages if m["role"] == "system" and m.get("content")).strip()
    contents: list[dict] = []
    for m in messages:
        role = m.get("role")
        text = (m.get("content") or "").strip()
        if role not in ("user", "assistant") or not text:
            continue
        gem_role = "model" if role == "assistant" else "user"
        if not contents and gem_role == "model":
            continue
        if contents and contents[-1]["role"] == gem_role:
            contents[-1]["parts"][0]["text"] += f"\n\n{text}"
        else:
            contents.append({"role": gem_role, "parts": [{"text": text}]})
    if not contents:
        return ""

    payload: dict = {
        "contents": contents,
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1024},
    }
    if system_text:
        payload["system_instruction"] = {"parts": [{"text": system_text}]}

    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
        resp = await client.post(
            endpoint,
            params={"key": api_key},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        cands = data.get("candidates") or []
        if not cands:
            return ""
        parts = cands[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()


async def _call_openai(
    messages: list[dict[str, str]],
    api_key: str,
    base_url: str,
    model: str,
) -> str:
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
        resp = await client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 1024,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("message", {}).get("content") or "").strip()


async def generate_answer(
    query: str,
    search_result: dict,
    language: str = "English",
    scope_label: str = "Entire Library",
    requested_provider: str = "auto",
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
) -> tuple[str, str, str | None]:
    hits = search_result["hits"]
    trace = search_result["trace"]
    catalog_hits = search_result["matching_catalog"]

    if not hits:
        return (
            synthesize_extractive_answer(query, hits, trace, language, scope_label),
            "extractive",
            None,
        )

    provider, model, _ = await resolve_provider(
        requested_provider=requested_provider,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        gemini_api_key=gemini_api_key,
        openai_api_key=openai_api_key,
    )

    if provider == "extractive":
        return (
            synthesize_extractive_answer(query, hits, trace, language, scope_label),
            "extractive",
            None,
        )

    messages = build_rag_prompt(query, hits, catalog_hits, language, scope_label)
    try:
        if provider == "ollama" and model:
            text = await _call_ollama(messages, model, ollama_base_url or settings.ollama_base_url)
            if text:
                return text, f"ollama ({model})", model
        elif provider == "gemini":
            key = gemini_api_key or settings.gemini_api_key
            text = await _call_gemini(messages, key, model or settings.gemini_model)
            if text:
                return text, f"gemini ({model or settings.gemini_model})", model
        elif provider == "openai":
            key = openai_api_key or settings.openai_api_key
            text = await _call_openai(
                messages, key, settings.openai_base_url, model or settings.openai_model
            )
            if text:
                return text, f"openai ({model or settings.openai_model})", model
    except Exception as exc:
        logger.warning("LLM provider %s failed: %s", provider, exc)

    return (
        synthesize_extractive_answer(query, hits, trace, language, scope_label),
        "extractive (fallback)",
        None,
    )


async def stream_answer(
    query: str,
    search_result: dict,
    language: str = "English",
    scope_label: str = "Entire Library",
    requested_provider: str = "auto",
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
) -> AsyncIterator[tuple[str, dict]]:
    """Yield ('token', {'text': ...}) or ('meta', {'provider': ...}) events."""
    hits = search_result["hits"]
    trace = search_result["trace"]
    catalog_hits = search_result["matching_catalog"]

    if not hits:
        text = synthesize_extractive_answer(query, hits, trace, language, scope_label)
        yield "meta", {"provider": "extractive", "model": None}
        yield "token", {"text": text}
        return

    provider, model, _ = await resolve_provider(
        requested_provider=requested_provider,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        gemini_api_key=gemini_api_key,
        openai_api_key=openai_api_key,
    )

    messages = build_rag_prompt(query, hits, catalog_hits, language, scope_label)
    if provider == "ollama" and model:
        emitted = False
        try:
            yield "meta", {"provider": f"ollama ({model})", "model": model}
            async for tok in _stream_ollama(
                messages, model, ollama_base_url or settings.ollama_base_url
            ):
                emitted = True
                yield "token", {"text": tok}
            if emitted:
                return
        except Exception as exc:
            logger.warning("LLM streaming provider ollama (%s) failed: %s", model, exc)
            if emitted:
                return
        text = synthesize_extractive_answer(query, hits, trace, language, scope_label)
        used_provider, used_model = "extractive (fallback)", None
    elif provider == "gemini":
        text = ""
        used_provider, used_model = "extractive (fallback)", None
        try:
            key = gemini_api_key or settings.gemini_api_key
            text = await _call_gemini(messages, key, model or settings.gemini_model)
            if text:
                used_provider, used_model = f"gemini ({model or settings.gemini_model})", model
        except Exception as exc:
            logger.warning("LLM provider gemini failed: %s", exc)
        if not text:
            text = synthesize_extractive_answer(query, hits, trace, language, scope_label)
    elif provider == "openai":
        text = ""
        used_provider, used_model = "extractive (fallback)", None
        try:
            key = openai_api_key or settings.openai_api_key
            text = await _call_openai(
                messages, key, settings.openai_base_url, model or settings.openai_model
            )
            if text:
                used_provider, used_model = f"openai ({model or settings.openai_model})", model
        except Exception as exc:
            logger.warning("LLM provider openai failed: %s", exc)
        if not text:
            text = synthesize_extractive_answer(query, hits, trace, language, scope_label)
    else:
        text = synthesize_extractive_answer(query, hits, trace, language, scope_label)
        used_provider, used_model = "extractive", None

    yield "meta", {"provider": used_provider, "model": used_model}
    # Stream in natural word groups for smooth UI feedback
    words = text.split(" ")
    for i in range(0, len(words), 4):
        piece = " ".join(words[i : i + 4])
        if i + 4 < len(words):
            piece += " "
        yield "token", {"text": piece}
