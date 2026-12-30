"""Comprehensive test suite for The Fog Library backend & Hybrid-RAG engine."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Keep tests fast & offline-deterministic without requiring Ollama/ONNX during pytest
os.environ.setdefault("FOG_DISABLE_FASTEMBED", "1")
os.environ.setdefault("FOG_DISABLE_OLLAMA_EMBED", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.app import config, db
from backend.app.rag.embeddings import embedding_engine


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_fog_library.db"
    new_settings = config.Settings(db_path=test_db, disable_fastembed=True, disable_ollama_embed=True)
    monkeypatch.setattr(config, "settings", new_settings)
    monkeypatch.setattr(db, "settings", new_settings)
    # Reset embedding engine singleton state cleanly per test module/fixture
    embedding_engine._backend_kind = None
    embedding_engine._model_name = "uninitialized"
    embedding_engine.invalidate_cache()

    from backend.app.main import app

    with TestClient(app) as c:
        yield c


def _auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/auth/guest")
    assert resp.status_code == 200
    token = resp.json()["token"]
    return {"X-Session-Token": token}


def test_seed_and_health(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["books"] == 12
    assert data["chapters"] == 67
    assert data["chunks"] >= 67

    books_res = client.get("/api/books")
    assert books_res.status_code == 200
    titles = [b["title"] for b in books_res.json()["books"]]
    assert any("Lord of the Mysteries" in t for t in titles)
    assert any("Sherlock Holmes" in t for t in titles)
    assert any("Transformers" in t for t in titles)
    assert any("Quantitative Thinking" in t for t in titles)


def test_spoiler_shield_blocks_and_unlocks(client: TestClient):
    headers = _auth_headers(client)

    # By default for new users, LotM bookmark is at Chapter 2
    res_locked = client.get(
        "/api/search",
        params={"q": "Ince Zangwill Megose sacrifice", "book_id": "book_lotm_v1", "mode": "hybrid"},
        headers=headers,
    )
    assert res_locked.status_code == 200
    body_locked = res_locked.json()
    assert body_locked["trace"]["held_back_chunks"] > 0
    for hit in body_locked["hits"]:
        assert hit["chapter_number"] <= 2

    # Lexical mode should strictly return 0 hits for Ch. 7 entities when at Ch. 2
    res_lex = client.get(
        "/api/search",
        params={"q": "Ince Zangwill", "book_id": "book_lotm_v1", "mode": "lexical"},
        headers=headers,
    )
    assert res_lex.status_code == 200
    assert len(res_lex.json()["hits"]) == 0

    # Advance bookmark to Chapter 7
    prog = client.put(
        "/api/books/book_lotm_v1/progress",
        json={"current_chapter": 7, "spoiler_shield_enabled": True},
        headers=headers,
    )
    assert prog.status_code == 200
    assert prog.json()["current_chapter"] == 7

    # Now Ince Zangwill is retrievable from Chapter 7
    res_unlocked = client.get(
        "/api/search",
        params={"q": "Ince Zangwill", "book_id": "book_lotm_v1", "mode": "hybrid"},
        headers=headers,
    )
    assert res_unlocked.status_code == 200
    body_unlocked = res_unlocked.json()
    assert body_unlocked["trace"]["held_back_chunks"] == 0
    assert any(h["chapter_number"] == 7 and "Ince Zangwill" in h["content"] for h in body_unlocked["hits"])


def test_book_chapter_and_global_scoping(client: TestClient):
    headers = _auth_headers(client)

    # Global search across all books
    global_res = client.get("/api/search", params={"q": "Reciprocal Rank Fusion BM25"}, headers=headers)
    assert global_res.status_code == 200
    assert any(h["book_id"] == "book_rag_systems" for h in global_res.json()["hits"])

    # Book-level scoping
    frank_res = client.get(
        "/api/search",
        params={"q": "De Lacey Creature", "book_id": "book_frankenstein"},
        headers=headers,
    )
    assert frank_res.status_code == 200
    hits = frank_res.json()["hits"]
    assert len(hits) > 0
    assert all(h["book_id"] == "book_frankenstein" for h in hits)

    # Chapter-level scoping (Ch. 3 of Art of War)
    ch3_res = client.get(
        "/api/search",
        params={
            "q": "without fighting",
            "book_id": "book_art_of_war",
            "chapter_id": "book_art_of_war_ch3",
        },
        headers=headers,
    )
    assert ch3_res.status_code == 200
    ch3_hits = ch3_res.json()["hits"]
    assert len(ch3_hits) > 0
    assert all(h["chapter_id"] == "book_art_of_war_ch3" for h in ch3_hits)


def test_retrieval_modes_punctuation_and_khmer(client: TestClient):
    headers = _auth_headers(client)
    for mode in ("hybrid", "semantic", "lexical"):
        r = client.get(
            "/api/search",
            params={"q": "Who's the 'Fool'? (seq 9) -- test* AND NOT", "book_id": "book_lotm_v1", "mode": mode},
            headers=headers,
        )
        assert r.status_code == 200

    # Khmer query should never fail FTS5 or vector scoring
    khmer_res = client.get(
        "/api/search",
        params={"q": "តើ The Fool ជានរណា?", "book_id": "book_lotm_v1", "mode": "hybrid"},
        headers=headers,
    )
    assert khmer_res.status_code == 200
    assert "trace" in khmer_res.json()


def test_upload_book_and_chapter_lifecycle(client: TestClient):
    headers = _auth_headers(client)
    sample_md = (
        "# Chapter 1: Dawn Over Phnom Penh\n"
        "The Tonle Sap river gleams at sunrise while data science students prepare neural retrieval notes.\n\n"
        "# Chapter 2: Quantum Indexes\n"
        "A mysterious brass compass indexes every forgotten manuscript into vector embeddings.\n"
    ).encode("utf-8")

    up = client.post(
        "/api/books/upload",
        files={"file": ("camtech_notes.md", sample_md, "text/markdown")},
        data={"title": "CamTech Chronicles", "author": "Vuth", "genre": "Notes"},
        headers=headers,
    )
    assert up.status_code == 201
    up_data = up.json()
    book_id = up_data["book_id"]
    assert up_data["chapters_created"] == 2
    assert up_data["chunks_indexed"] >= 2

    # Immediately searchable
    search_res = client.get(
        "/api/search",
        params={"q": "brass compass vector embeddings", "book_id": book_id},
        headers=headers,
    )
    assert search_res.status_code == 200
    assert any("brass compass" in h["content"] for h in search_res.json()["hits"])

    # Add a 3rd chapter manually
    add_ch = client.post(
        f"/api/books/{book_id}/chapters",
        json={
            "title": "The Hidden Library",
            "content": "Behind the third bookshelf lies a secret archive powered by SQLite FTS5.",
        },
        headers=headers,
    )
    assert add_ch.status_code == 201
    ch3_id = add_ch.json()["chapter_id"]
    assert add_ch.json()["chapter_number"] == 3

    # Search the newly added chapter
    s3 = client.get(
        "/api/search",
        params={"q": "secret archive SQLite FTS5", "book_id": book_id, "chapter_id": ch3_id},
        headers=headers,
    )
    assert s3.status_code == 200
    assert len(s3.json()["hits"]) == 1

    # Delete chapter & book cleanly
    del_ch = client.delete(f"/api/books/{book_id}/chapters/{ch3_id}", headers=headers)
    assert del_ch.status_code == 200
    del_bk = client.delete(f"/api/books/{book_id}", headers=headers)
    assert del_bk.status_code == 200


def test_auth_and_persistence(client: TestClient):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Vuth", "email": "vuth@example.com", "password": "secret123"},
    )
    assert reg.status_code == 200
    token = reg.json()["token"]
    headers = {"X-Session-Token": token}

    # Update LotM bookmark to Ch. 5
    put = client.put(
        "/api/books/book_lotm_v1/progress",
        json={"current_chapter": 5, "spoiler_shield_enabled": True},
        headers=headers,
    )
    assert put.status_code == 200

    # Login fresh and confirm bookmark persisted
    login = client.post(
        "/api/auth/login",
        json={"email": "vuth@example.com", "password": "secret123"},
    )
    assert login.status_code == 200
    login_headers = {"X-Session-Token": login.json()["token"]}
    book_detail = client.get("/api/books/book_lotm_v1", headers=login_headers)
    assert book_detail.status_code == 200
    assert book_detail.json()["book"]["current_chapter"] == 5


def test_rag_ask_and_sse_stream(client: TestClient):
    headers = _auth_headers(client)

    # Non-streaming extractive Q&A
    ask_res = client.post(
        "/api/rag/ask",
        json={
            "query": "Who is The Fool?",
            "book_id": "book_lotm_v1",
            "language": "English",
            "mode": "hybrid",
            "provider": "extractive",
        },
        headers=headers,
    )
    assert ask_res.status_code == 200
    data = ask_res.json()
    assert "[C1]" in data["answer"] or "[C2]" in data["answer"]
    assert data["provider"] == "extractive"
    assert len(data["hits"]) >= 1

    # Streaming SSE Q&A
    with client.stream(
        "POST",
        "/api/rag/ask/stream",
        json={
            "query": "What are the five constant factors?",
            "book_id": "book_art_of_war",
            "language": "English",
            "mode": "hybrid",
            "provider": "extractive",
        },
        headers=headers,
    ) as stream_resp:
        assert stream_resp.status_code == 200
        raw_sse = "".join(stream_resp.iter_text())
        assert "event: trace" in raw_sse
        assert "event: meta" in raw_sse
        assert "event: token" in raw_sse
        assert "event: done" in raw_sse

    # History endpoint recorded the questions
    hist = client.get("/api/history", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()["history"]) >= 2


def test_reading_recent_tracking(client: TestClient):
    headers = _auth_headers(client)

    # Open Chapter 3 of Sherlock Holmes
    ch_res = client.get(
        "/api/books/book_sherlock/chapters/book_sherlock_ch3",
        headers=headers,
    )
    assert ch_res.status_code == 200
    assert ch_res.json()["chapter"]["title"] == "A Case of Identity"

    recent = client.get("/api/reading/recent", headers=headers)
    assert recent.status_code == 200
    items = recent.json()["recent"]
    assert len(items) == 12
    assert items[0]["book_id"] == "book_sherlock"
    assert items[0]["last_chapter_id"] == "book_sherlock_ch3"
    assert items[0]["last_chapter_number"] == 3


def test_multi_turn_chat_and_persistence(client: TestClient):
    headers = _auth_headers(client)

    conv_res = client.post(
        "/api/chat/conversations",
        json={"title": "New chat"},
        headers=headers,
    )
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["conversation"]["id"]

    # Turn 1: Conversational discovery
    with client.stream(
        "POST",
        f"/api/chat/conversations/{conv_id}/messages/stream",
        json={"message": "Hi! What books do you recommend I read?", "provider": "extractive"},
        headers=headers,
    ) as resp1:
        assert resp1.status_code == 200
        sse1 = "".join(resp1.iter_text())
        assert "event: trace" in sse1
        assert "event: meta" in sse1
        assert "chat_discovery" in sse1
        assert "event: done" in sse1

    # Turn 2: Spoiler-safe RAG query on LotM while at default Ch. 2
    with client.stream(
        "POST",
        f"/api/chat/conversations/{conv_id}/messages/stream",
        json={
            "message": "What happens to Ince Zangwill?",
            "book_id": "book_lotm_v1",
            "provider": "extractive",
        },
        headers=headers,
    ) as resp2:
        assert resp2.status_code == 200
        sse2 = "".join(resp2.iter_text())
        assert "event: done" in sse2
        assert "Ch. 7" not in sse2

    # Conversation persisted both user and assistant messages (4 total)
    detail = client.get(f"/api/chat/conversations/{conv_id}", headers=headers)
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert len(msgs) == 4
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["intent"] == "chat_discovery"

    # Delete conversation
    del_res = client.delete(f"/api/chat/conversations/{conv_id}", headers=headers)
    assert del_res.status_code == 200


def test_legacy_db_migration(tmp_path: Path):
    import sqlite3
    from backend.app import seed

    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE, password_hash TEXT NOT NULL, salt TEXT NOT NULL, is_guest INTEGER DEFAULT 0, created_at TEXT NOT NULL);
        CREATE TABLE books (id TEXT PRIMARY KEY, slug TEXT UNIQUE NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL, subtitle TEXT DEFAULT '', genre TEXT DEFAULT '', cover_accent TEXT DEFAULT '#000', description TEXT DEFAULT '', is_seed INTEGER DEFAULT 0, has_pathway INTEGER DEFAULT 0, pathway_json TEXT DEFAULT '[]', suggested_questions_json TEXT DEFAULT '[]', default_bookmark INTEGER, created_at TEXT NOT NULL);
        CREATE TABLE reading_progress (user_id TEXT NOT NULL, book_id TEXT NOT NULL, current_chapter INTEGER NOT NULL, spoiler_shield_enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL, PRIMARY KEY(user_id, book_id));
        """
    )
    conn.close()

    db.init_db(legacy_db)
    with db.db_session(legacy_db) as migrated:
        cols = {r["name"] for r in migrated.execute("PRAGMA table_info(reading_progress)").fetchall()}
        assert "last_chapter_id" in cols
        assert "last_read_at" in cols
        seed.seed_database(migrated)
        count = migrated.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        assert count == 12


def test_unread_starts_at_ch1_and_progress_intents(client: TestClient):
    headers = _auth_headers(client)

    # Unread books must start at Chapter 1 (not last chapter) and show 0 chapters read
    recent_before = client.get("/api/reading/recent", headers=headers).json()["recent"]
    art_of_war = next(r for r in recent_before if r["book_id"] == "book_art_of_war")
    assert art_of_war["current_chapter"] == 0
    assert art_of_war["last_chapter_number"] == 1
    assert art_of_war["last_read_at"] is None

    # Open Chapter 1 and Chapter 2 of Art of War -> progress advances naturally
    client.get("/api/books/book_art_of_war/chapters/book_art_of_war_ch1", headers=headers)
    client.get("/api/books/book_art_of_war/chapters/book_art_of_war_ch2", headers=headers)
    recent_after = client.get("/api/reading/recent", headers=headers).json()["recent"]
    assert recent_after[0]["book_id"] == "book_art_of_war"
    assert recent_after[0]["current_chapter"] == 2
    assert recent_after[0]["last_chapter_number"] == 2

    # Create a conversation and test reading_progress + book_overview intents
    conv_id = client.post("/api/chat/conversations", json={"title": "New chat"}, headers=headers).json()["conversation"]["id"]

    with client.stream(
        "POST",
        f"/api/chat/conversations/{conv_id}/messages/stream",
        json={"message": "how many chapter did i read so far", "provider": "extractive"},
        headers=headers,
    ) as r_prog:
        assert r_prog.status_code == 200
        sse_prog = "".join(r_prog.iter_text())
        assert "reading_progress" in sse_prog
        assert "The Art of War" in sse_prog
        assert "Ch. 2 / 6" in sse_prog

    # Put Sherlock at Ch. 0 with Spoiler Shield ON and ask what it is about -> Stage 0 blurb
    client.put(
        "/api/books/book_sherlock/progress",
        json={"current_chapter": 0, "spoiler_shield_enabled": True},
        headers=headers,
    )
    with client.stream(
        "POST",
        f"/api/chat/conversations/{conv_id}/messages/stream",
        json={"message": "The Adventures of Sherlock Holmes what is it", "provider": "extractive"},
        headers=headers,
    ) as r_over:
        assert r_over.status_code == 200
        sse_over = "".join(r_over.iter_text())
        assert "book_overview" in sse_over
        assert "Arthur Conan Doyle" in sse_over
        assert "Ch. 0 / 6" in sse_over


def _make_sample_image_bytes(fmt: str = "PNG", color: tuple[int, int, int] = (140, 31, 51)) -> bytes:
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buf, format=fmt)
    return buf.getvalue()


def _make_illustrated_pdf_bytes() -> bytes:
    """Build a valid 2-page PDF containing readable chapter text and embedded JPEG images."""
    jpg1 = _make_sample_image_bytes("JPEG", (140, 31, 51))
    jpg2 = _make_sample_image_bytes("JPEG", (31, 78, 121))

    objs: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    objs.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objs.append(b"2 0 obj\n<< /Type /Pages /Kids [4 0 R 7 0 R] /Count 2 >>\nendobj\n")
    objs.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    # Page 1 (objs 4, 5, 6)
    c1 = b"BT /F1 12 Tf 72 720 Td (Chapter 1: Illustrated Arrival) Tj 0 -20 Td (A lantern lit the quiet stone corridor.) Tj ET q 64 0 0 64 72 600 cm /Im1 Do Q"
    objs.append(b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> /XObject << /Im1 6 0 R >> >> /Contents 5 0 R >>\nendobj\n")
    objs.append(f"5 0 obj\n<< /Length {len(c1)} >>\nstream\n".encode("ascii") + c1 + b"\nendstream\nendobj\n")
    objs.append(
        f"6 0 obj\n<< /Type /XObject /Subtype /Image /Width 64 /Height 64 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg1)} >>\nstream\n".encode("ascii")
        + jpg1
        + b"\nendstream\nendobj\n"
    )

    # Page 2 (objs 7, 8, 9)
    c2 = b"BT /F1 12 Tf 72 720 Td (Chapter 2: Locked Vault) Tj 0 -20 Td (The secret vault contained a crimson chart.) Tj ET q 64 0 0 64 72 600 cm /Im2 Do Q"
    objs.append(b"7 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> /XObject << /Im2 9 0 R >> >> /Contents 8 0 R >>\nendobj\n")
    objs.append(f"8 0 obj\n<< /Length {len(c2)} >>\nstream\n".encode("ascii") + c2 + b"\nendstream\nendobj\n")
    objs.append(
        f"9 0 obj\n<< /Type /XObject /Subtype /Image /Width 64 /Height 64 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg2)} >>\nstream\n".encode("ascii")
        + jpg2
        + b"\nendstream\nendobj\n"
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def test_pdf_image_extraction_and_spoiler_shield(client: TestClient):
    headers = _auth_headers(client)
    pdf_bytes = _make_illustrated_pdf_bytes()
    up = client.post(
        "/api/books/upload",
        data={"title": "Illustrated PDF Test", "author": "Test Author", "genre": "Mystery"},
        files={"file": ("illustrated.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up.status_code == 201
    up_data = up.json()
    book_id = up_data["book_id"]
    assert up_data["chapters_created"] == 2
    assert up_data["images_extracted"] == 2

    detail = client.get(f"/api/books/{book_id}", headers=headers).json()
    assert detail["book"]["image_count"] == 2
    assert detail["book"]["cover_url"].startswith(f"/media/{book_id}/")
    ch1 = detail["chapters"][0]
    ch2 = detail["chapters"][1]

    # Chapter 1 is readable and returns its extracted picture + serves 200 over /media/
    res1 = client.get(f"/api/books/{book_id}/chapters/{ch1['id']}", headers=headers)
    assert res1.status_code == 200
    chap1_data = res1.json()["chapter"]
    assert len(chap1_data["images"]) == 1
    media_url = chap1_data["images"][0]["image_url"]
    assert media_url.startswith(f"/media/{book_id}/")
    media_resp = client.get(media_url)
    assert media_resp.status_code == 200
    assert media_resp.content[:3] == b"\xff\xd8\xff"

    # Enable Spoiler Shield at Chapter 1 -> Chapter 2 content AND images must be hidden
    client.put(
        f"/api/books/{book_id}/progress",
        json={"current_chapter": 1, "spoiler_shield_enabled": True},
        headers=headers,
    )
    res2_locked = client.get(f"/api/books/{book_id}/chapters/{ch2['id']}", headers=headers)
    assert res2_locked.status_code == 200
    chap2_locked = res2_locked.json()["chapter"]
    assert chap2_locked["locked"] is True
    assert chap2_locked["content"] == ""
    assert chap2_locked["images"] == []


def test_manual_chapter_image_upload_and_delete(client: TestClient):
    headers = _auth_headers(client)
    png_bytes = _make_sample_image_bytes("PNG", (47, 93, 80))

    up_img = client.post(
        "/api/books/book_art_of_war/chapters/book_art_of_war_ch1/images",
        data={"caption": "Tactical disposition diagram", "placement_ratio": "0.5"},
        files={"file": ("diagram.png", png_bytes, "image/png")},
        headers=headers,
    )
    assert up_img.status_code == 201
    img_info = up_img.json()["image"]
    assert img_info["caption"] == "Tactical disposition diagram"
    assert img_info["image_url"].startswith("/media/book_art_of_war/")

    # Picture appears in chapter reader response and serves bytes cleanly
    media_resp = client.get(img_info["image_url"])
    assert media_resp.status_code == 200
    assert media_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

    chap_resp = client.get("/api/books/book_art_of_war/chapters/book_art_of_war_ch1", headers=headers).json()["chapter"]
    assert any(im["id"] == img_info["id"] for im in chap_resp["images"])

    # Delete picture and verify cleanup
    del_resp = client.delete(
        f"/api/books/book_art_of_war/chapters/book_art_of_war_ch1/images/{img_info['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 200
    assert client.get(img_info["image_url"]).status_code == 404
    chap_after = client.get("/api/books/book_art_of_war/chapters/book_art_of_war_ch1", headers=headers).json()["chapter"]
    assert all(im["id"] != img_info["id"] for im in chap_after["images"])


def test_followup_pronoun_scoping_no_unrelated_books(client: TestClient):
    from backend.app.rag.chatbot import (
        _resolve_referenced_books,
        build_transformer_chat_messages,
        classify_user_intent,
    )
    from backend.app.rag.retriever import search_library

    headers = _auth_headers(client)
    books = client.get("/api/books", headers=headers).json()["books"]

    # Simulate an assistant reply recommending Frankenstein and The Time Machine (plus an outside book)
    prior_reply = (
        "Here are some speculative picks:\n"
        "1. Frankenstein by Mary Shelley\n"
        "2. The Time Machine by H. G. Wells\n"
        "3. The Chronicles of Narnia by C. S. Lewis\n"
    )
    history = [
        {"role": "user", "content": "recommend me a speculative book"},
        {"role": "assistant", "content": prior_reply},
    ]

    refs = _resolve_referenced_books("who are these main character?", history, books, None)
    ref_ids = [b["id"] for b in refs]
    assert ref_ids == ["book_frankenstein", "book_time_machine"]

    intent, _ = classify_user_intent("who are these main character?", books, None)
    assert intent == "book_rag"

    # Multi-book search must NEVER return passages or catalog entries from unrelated books (LotM, Pride, etc.)
    with db.db_session() as conn:
        res = search_library(
            conn=conn,
            user_id=None,
            query="who are these main character?",
            book_ids=ref_ids,
            top_k=6,
        )
    for hit in res["hits"]:
        assert hit["book_id"] in ref_ids
    for cat in res["matching_catalog"]:
        assert cat["book_id"] in ref_ids

    msgs = build_transformer_chat_messages(
        user_message="who are these main character?",
        history=history,
        books=books,
        search_result=res,
        intent=intent,
        language="English",
        scope_label="Frankenstein, The Time Machine",
        referenced_books=refs,
    )
    assert "BOOKS CURRENTLY BEING DISCUSSED (ANSWER STRICTLY ABOUT THESE BOOKS ONLY)" in msgs[-1]["content"]
    assert "ONLY recommend, list, or cite books that appear verbatim in LIBRARY BOOKSHELF" in msgs[0]["content"]


def test_discovery_grounding_and_catalog_no_false_character_match(client: TestClient):
    import json
    from backend.app.rag.chatbot import classify_user_intent
    from backend.app.rag.retriever import search_library

    headers = _auth_headers(client)
    books = client.get("/api/books", headers=headers).json()["books"]

    intent, det = classify_user_intent("recommend me a fantasy book", books, None)
    assert intent == "chat_discovery"
    assert det is None

    # Unscoped query containing generic word "character" must NOT match entry_type='character' from LotM/Pride
    with db.db_session() as conn:
        unscoped = search_library(conn=conn, user_id=None, query="who are these main character?", book_id=None, top_k=4)
    assert unscoped["matching_catalog"] == []

    # Streaming discovery chat should return zero RAG hits/catalog notes and stay strictly in library
    conv_id = client.post("/api/chat/conversations", json={"title": "Fantasy"}, headers=headers).json()["conversation"]["id"]
    with client.stream(
        "POST",
        f"/api/chat/conversations/{conv_id}/messages/stream",
        json={"message": "recommend me a fantasy book", "provider": "extractive"},
        headers=headers,
    ) as r:
        assert r.status_code == 200
        raw_sse = "".join(r.iter_text())
    assert '"intent": "chat_discovery"' in raw_sse
    # Trace event must have empty hits and empty matching_catalog during discovery
    trace_line = next(ln for ln in raw_sse.splitlines() if ln.startswith("data:") and '"matching_catalog"' in ln)
    trace_data = json.loads(trace_line[5:].strip())
    assert trace_data["hits"] == []
    assert trace_data["matching_catalog"] == []


def test_ollama_embeddinggemma_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import httpx
    import numpy as np
    from backend.app.rag import embeddings

    seen_inputs: list[list[str]] = []

    def _fake_vec(text: str) -> list[float]:
        # Deterministic 768-dim vector hashed from text tokens so similarity is non-zero
        rng = np.random.default_rng(abs(hash(text)) % (2**31))
        v = rng.normal(size=768).astype(np.float32)
        if "wolf" in text.lower() or "jungle" in text.lower():
            v[:8] += 4.0
        return (v / np.linalg.norm(v)).tolist()

    class _FakeResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=None, response=None)

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str):
            return _FakeResp(200, {"models": [{"name": "embeddinggemma:latest"}]})

        def post(self, url: str, json: dict):
            inputs = list(json["input"])
            seen_inputs.append(inputs)
            return _FakeResp(200, {"embeddings": [_fake_vec(t) for t in inputs]})

    test_db = tmp_path / "gemma_test.db"
    monkeypatch.setattr(
        config,
        "settings",
        config.Settings(
            db_path=test_db,
            ollama_embedding_model="embeddinggemma",
            embedding_dim=256,
            disable_ollama_embed=False,
            disable_fastembed=True,
        ),
    )
    monkeypatch.setattr(db, "settings", config.settings)
    monkeypatch.setattr(embeddings.httpx, "Client", _FakeClient)

    db.init_db(test_db)
    with db.db_session(test_db) as conn:
        from backend.app import seed
        seed.seed_database(conn)

        engine = embeddings.EmbeddingEngine()
        engine.ensure_corpus_embeddings(conn)
        assert engine.backend_kind == "ollama"
        assert engine.model_name == "embeddinggemma:latest"
        assert engine.dimension == 256

        meta_row = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
        assert meta_row["value"] == "ollama:embeddinggemma:latest:256"

        qvec = engine.embed_query("young boy raised by wolves")
        assert qvec.shape == (256,)
        assert abs(float(np.linalg.norm(qvec)) - 1.0) < 1e-4

        # Verify EmbeddingGemma asymmetric prompt prefixes were sent
        assert any(s.startswith("title: none | text: ") for batch in seen_inputs for s in batch)
        assert any(s == "task: search result | query: young boy raised by wolves" for batch in seen_inputs for s in batch)

        ids = [r[0] for r in conn.execute("SELECT id FROM chunks LIMIT 5").fetchall()]
        scores = engine.score_subset(conn, "young boy raised by wolves", ids)
        assert len(scores) == len(ids)


def test_ollama_chat_filter_and_what_about_overview(client: TestClient):
    from backend.app.rag.chatbot import classify_user_intent
    from backend.app.rag.generator import _is_embedding_model, _pick_ollama_model, synthesize_extractive_answer

    assert _is_embedding_model("embeddinggemma-2:latest") is True
    assert _is_embedding_model("nomic-embed-text:latest") is True
    assert _is_embedding_model("llama3:latest") is False
    assert _is_embedding_model("mistral:latest") is False

    picked = _pick_ollama_model(
        ["embeddinggemma-2:latest", "mistral:latest", "llama3-groq-tool-use:latest", "llama3:latest"],
        requested="embeddinggemma-2:latest",
    )
    assert picked == "llama3:latest"

    headers = _auth_headers(client)
    books = client.get("/api/books", headers=headers).json()["books"]
    intent, det = classify_user_intent("what about the art of war", books, None)
    assert intent == "book_overview"
    assert det == "book_art_of_war"

    # Broken mid-sentence chunk lead-ins starting with lowercase must be skipped
    sample_hits = [
        {
            "citation": "C1",
            "book_title": "The Art of War",
            "chapter_number": 3,
            "chapter_title": "Attack by Stratagem",
            "vector_score": 0.65,
            "bm25_score": 1.2,
            "content": "stratagems, must learn the art of war. Sun Tzu wrote that supreme excellence consists in breaking resistance without fighting.",
            "excerpt": "stratagems, must learn the art of war.",
        }
    ]
    ans = synthesize_extractive_answer(
        query="what is supreme excellence in the art of war",
        hits=sample_hits,
        trace={"held_back_chunks": 0, "unlocked_chunks": 1},
        language="English",
        scope_label="The Art of War",
    )
    assert not ans.startswith("stratagems,")
    assert "supreme excellence" in ans


def test_short_chat_title_generation(client: TestClient):
    from backend.app.main import _make_short_chat_title

    headers = _auth_headers(client)
    books = client.get("/api/books", headers=headers).json()["books"]

    assert _make_short_chat_title("hi", books) == "Quick Chat"
    assert _make_short_chat_title("how many chapters did i read", books, intent="reading_progress") == "Reading Progress"

    t1 = _make_short_chat_title("can you find a fantasy books for me", books)
    assert len(t1) <= 26 and "Fantasy" in t1

    t2 = _make_short_chat_title("The art of war what is it", books, book_id="book_art_of_war")
    assert t2 == "Art of War"

    t3 = _make_short_chat_title("Which books are about Cambodia?\\", books)
    assert "\\" not in t3 and len(t3) <= 26 and "Cambodia" in t3

    t4 = _make_short_chat_title("Why does Victor abandon his creature?", books)
    assert len(t4) <= 26 and "Victor" in t4


def test_locked_chapter_summary_masked_in_chapter_list(client: TestClient):
    headers = _auth_headers(client)
    # Default bookmark for LotM is Chapter 2
    resp = client.get("/api/books/book_lotm_v1/chapters", headers=headers)
    assert resp.status_code == 200
    chapters = resp.json()["chapters"]
    locked = [c for c in chapters if not c["unlocked"]]
    assert locked
    for c in locked:
        assert c["summary"] == "Locked behind your reading bookmark."

    # Unlock through chapter 7 and verify summary is no longer masked
    prog = client.put(
        "/api/books/book_lotm_v1/progress",
        json={"current_chapter": 7, "spoiler_shield_enabled": True},
        headers=headers,
    )
    assert prog.status_code == 200
    resp2 = client.get("/api/books/book_lotm_v1/chapters", headers=headers)
    assert resp2.status_code == 200
    ch7 = next(c for c in resp2.json()["chapters"] if c["chapter_number"] == 7)
    assert ch7["unlocked"] is True
    assert ch7["summary"] != "Locked behind your reading bookmark."


def test_delete_chapter_cleans_up_image_files(client: TestClient):
    import base64

    headers = _auth_headers(client)
    sample_md = b"# Chapter 1: First\nHello world.\n\n# Chapter 2: Second\nAnother chapter with image.\n"
    up = client.post(
        "/api/books/upload",
        files={"file": ("img_cleanup.md", sample_md, "text/markdown")},
        data={"title": "Cleanup Test Book"},
        headers=headers,
    )
    assert up.status_code == 201
    book_id = up.json()["book_id"]

    chs = client.get(f"/api/books/{book_id}/chapters", headers=headers).json()["chapters"]
    ch2_id = chs[1]["id"]
    tiny_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    img_res = client.post(
        f"/api/books/{book_id}/chapters/{ch2_id}/images",
        files={"file": ("dot.png", tiny_png, "image/png")},
        data={"caption": "Cleanup dot", "placement_ratio": "0.5"},
        headers=headers,
    )
    assert img_res.status_code == 201
    rel_url = img_res.json()["image"]["image_url"]
    disk_path = Path(config.settings.db_path).parent / "media" / rel_url.removeprefix("/media/")
    assert disk_path.exists()

    del_res = client.delete(f"/api/books/{book_id}/chapters/{ch2_id}", headers=headers)
    assert del_res.status_code == 200
    assert not disk_path.exists()


def test_corrupt_pdf_upload_returns_400_and_invalid_placement_ratio(client: TestClient):
    import base64

    headers = _auth_headers(client)
    bad_pdf = client.post(
        "/api/books/upload",
        files={"file": ("broken.pdf", b"not-a-real-pdf-header-garbage", "application/pdf")},
        data={"title": "Broken PDF"},
        headers=headers,
    )
    assert bad_pdf.status_code == 400

    chs = client.get("/api/books/book_art_of_war/chapters", headers=headers).json()["chapters"]
    ch1_id = chs[0]["id"]
    tiny_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    img_res = client.post(
        f"/api/books/book_art_of_war/chapters/{ch1_id}/images",
        files={"file": ("nan.png", tiny_png, "image/png")},
        data={"caption": "NaN ratio", "placement_ratio": "nan"},
        headers=headers,
    )
    assert img_res.status_code == 201
    assert img_res.json()["image"]["placement_ratio"] == 1.0


def test_fts5_lexical_title_boost_and_spoiler_shield(client: TestClient):
    headers = _auth_headers(client)
    res = client.get(
        "/api/search",
        params={"q": "Crimson", "book_id": "book_lotm_v1", "mode": "lexical"},
        headers=headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["hits"]
    assert all(h["chapter_number"] <= 2 for h in data["hits"])
    assert all(h["bm25_score"] > 0 for h in data["hits"])


def test_ollama_embed_runtime_failure_falls_back_to_lexical(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    import httpx

    headers = _auth_headers(client)

    def _boom(_query: str):
        raise httpx.ConnectError("Ollama offline")

    monkeypatch.setattr(embedding_engine, "embed_query", _boom)
    res = client.get(
        "/api/search",
        params={"q": "Reciprocal Rank Fusion BM25", "mode": "hybrid"},
        headers=headers,
    )
    assert res.status_code == 200
    hits = res.json()["hits"]
    assert hits
    assert any(h["bm25_score"] > 0 for h in hits)
    assert all(h["vector_score"] == 0.0 for h in hits)


def test_gemini_multiturn_payload_preserves_assistant_turns(monkeypatch: pytest.MonkeyPatch):
    import asyncio
    import httpx
    from backend.app.rag.generator import _call_gemini

    captured: dict = {}

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Grounded reply."}]}}]}

    async def _fake_post(self, url, params=None, json=None, **kwargs):
        captured["url"] = url
        captured["json"] = json
        return _FakeResp()

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    out = asyncio.run(
        _call_gemini(
            messages=[
                {"role": "system", "content": "Be spoiler-safe."},
                {"role": "user", "content": "Recommend a fantasy book."},
                {"role": "assistant", "content": "Try The Jungle Book."},
                {"role": "user", "content": "Who is the main character?"},
            ],
            api_key="test-key",
            model="gemini-2.5-flash",
        )
    )
    assert out == "Grounded reply."
    contents = captured["json"]["contents"]
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    assert contents[1]["parts"][0]["text"] == "Try The Jungle Book."
    assert captured["json"]["generationConfig"]["maxOutputTokens"] >= 1024


def test_recent_reading_batched_query(client: TestClient):
    headers = _auth_headers(client)
    # Open chapter 3 of Art of War
    chs = client.get("/api/books/book_art_of_war/chapters", headers=headers).json()["chapters"]
    ch3 = next(c for c in chs if c["chapter_number"] == 3)
    assert client.get(f"/api/books/book_art_of_war/chapters/{ch3['id']}", headers=headers).status_code == 200

    rec = client.get("/api/reading/recent", headers=headers)
    assert rec.status_code == 200
    items = rec.json()["recent"]
    assert len(items) == 12
    assert items[0]["book_id"] == "book_art_of_war"
    assert items[0]["last_chapter_number"] == 3

    unread = next(i for i in items if i["book_id"] == "book_frankenstein")
    assert unread["last_chapter_number"] == 1
    assert unread["last_read_at"] is None


def test_reranker_improves_or_preserves_hybrid_ranking_and_trace(client: TestClient):
    headers = _auth_headers(client)
    res_on = client.get(
        "/api/search",
        params={"q": "supreme excellence without fighting", "mode": "hybrid", "rerank": "true"},
        headers=headers,
    )
    assert res_on.status_code == 200
    d_on = res_on.json()
    assert d_on["trace"]["reranker"] == "pairwise-hybrid-v1"
    assert d_on["trace"]["reranked_pool"] >= 1
    assert d_on["hits"]
    assert all("rerank_score" in h and h["rerank_score"] > 0 for h in d_on["hits"])

    res_off = client.get(
        "/api/search",
        params={"q": "supreme excellence without fighting", "mode": "hybrid", "rerank": "false"},
        headers=headers,
    )
    assert res_off.status_code == 200
    d_off = res_off.json()
    assert d_off["trace"]["reranker"] == "none"
    assert all(h["rerank_score"] == 0.0 for h in d_off["hits"])


def test_epub_upload_extracts_chapters_and_images(client: TestClient):
    import base64
    import io
    import zipfile

    headers = _auth_headers(client)
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            '</container>',
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:title>Mekong Signal</dc:title><dc:creator>Sokha</dc:creator>'
            '</metadata><manifest>'
            '<item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="ch2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="img1" href="images/map.png" media-type="image/png"/>'
            '</manifest><spine><itemref idref="ch1"/><itemref idref="ch2"/></spine></package>',
        )
        zf.writestr(
            "OEBPS/text/ch1.xhtml",
            '<html><body><h1>Arrival at the Lantern Pier</h1>'
            '<p>The night ferry drifted past Phnom Penh while rain traced bright silver patterns on the brass lantern compass.</p>'
            '<p>Sokha unfolded a river chart showing forgotten stone docks along the Tonle Sap channel.</p>'
            '<img src="../images/map.png" alt="River map"/></body></html>',
        )
        zf.writestr(
            "OEBPS/text/ch2.xhtml",
            '<html><body><h1>The Observatory Key</h1>'
            '<p>Inside the old cedar library stood a bronze astrolabe tuned to monsoon starlight and archival index cards.</p>'
            '<p>Every brass dial clicked softly when a reader whispered the correct chapter citation.</p></body></html>',
        )
        zf.writestr("OEBPS/images/map.png", png_bytes)

    up = client.post(
        "/api/books/upload",
        files={"file": ("mekong_signal.epub", buf.getvalue(), "application/epub+zip")},
        data={"genre": "Mystery"},
        headers=headers,
    )
    assert up.status_code == 201
    data = up.json()
    book_id = data["book_id"]
    assert data["title"] == "Mekong Signal"
    assert data["author"] == "Sokha"
    assert data["chapters_created"] == 2
    assert data["images_extracted"] == 1

    ch_list = client.get(f"/api/books/{book_id}/chapters", headers=headers).json()["chapters"]
    assert ch_list[0]["title"] == "Arrival at the Lantern Pier"
    assert ch_list[1]["title"] == "The Observatory Key"

    ch1 = client.get(f"/api/books/{book_id}/chapters/{ch_list[0]['id']}", headers=headers).json()["chapter"]
    assert len(ch1["images"]) == 1
    assert ch1["images"][0]["caption"] == "River map"
    media_res = client.get(ch1["images"][0]["image_url"])
    assert media_res.status_code == 200

    s_res = client.get("/api/search", params={"q": "bronze astrolabe monsoon starlight", "book_id": book_id}, headers=headers)
    assert s_res.status_code == 200
    assert any(h["chapter_number"] == 2 for h in s_res.json()["hits"])


def test_reading_notes_crud_and_ai_chat_recall(client: TestClient):
    import json

    headers = _auth_headers(client)
    ch1 = client.get("/api/books/book_art_of_war/chapters", headers=headers).json()["chapters"][0]

    created = client.post(
        f"/api/books/book_art_of_war/chapters/{ch1['id']}/notes",
        json={
            "quote": "The art of war is of vital importance to the State.",
            "note": "Remember this core thesis for the midterm exam!",
            "char_start": 0,
            "char_end": 50,
            "color": "blue",
        },
        headers=headers,
    )
    assert created.status_code == 201
    note_id = created.json()["note"]["id"]
    assert created.json()["note"]["color"] == "blue"

    listed = client.get("/api/notes", params={"book_id": "book_art_of_war"}, headers=headers)
    assert listed.status_code == 200
    assert any(n["id"] == note_id for n in listed.json()["notes"])

    upd = client.put(
        f"/api/notes/{note_id}",
        json={"note": "Key thesis for midterm and essay!", "color": "green"},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["color"] == "green"

    # Ask the AI Librarian offline about personal highlights/notes
    conv = client.post("/api/chat/conversations", json={"book_id": "book_art_of_war"}, headers=headers).json()["conversation"]
    stream_res = client.post(
        f"/api/chat/conversations/{conv['id']}/messages/stream",
        json={"message": "What did I highlight in my notes?", "book_id": "book_art_of_war", "provider": "extractive"},
        headers=headers,
    )
    assert stream_res.status_code == 200
    assert "midterm and essay" in stream_res.text or "vital importance" in stream_res.text

    deleted = client.delete(f"/api/notes/{note_id}", headers=headers)
    assert deleted.status_code == 200
    listed_after = client.get("/api/notes", params={"book_id": "book_art_of_war"}, headers=headers).json()["notes"]
    assert all(n["id"] != note_id for n in listed_after)


def test_spoiler_safe_book_recap_respects_bookmark(client: TestClient):
    headers = _auth_headers(client)
    res = client.post(
        "/api/books/book_lotm_v1/recap",
        json={"language": "English", "provider": "extractive"},
        headers=headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["up_to_chapter"] == 2
    assert data["spoiler_shield_enabled"] is True
    assert len(data["chapter_highlights"]) == 2
    assert "ince zangwill" not in data["recap"].lower()
    assert "megose" not in data["recap"].lower()
    assert len(data["characters"]) >= 1


def test_background_upload_job_and_sse_stream(client: TestClient):
    import json

    headers = _auth_headers(client)
    sample = (
        b"# Chapter 1: Harbor Lights\n"
        b"Signal lamps flickered over the harbor as librarians indexed new volumes into the catalog.\n\n"
        b"# Chapter 2: Archive Bell\n"
        b"At dusk the copper archive bell rang twice across the courtyard.\n"
    )
    start = client.post(
        "/api/jobs/upload-book",
        files={"file": ("harbor_notes.md", sample, "text/markdown")},
        data={"title": "Harbor Notes", "author": "Reader", "genre": "Notes"},
        headers=headers,
    )
    assert start.status_code == 202
    job_id = start.json()["job_id"]

    stream = client.get(f"/api/jobs/{job_id}/stream", headers=headers)
    assert stream.status_code == 200
    assert "event: done" in stream.text
    done_book_id = None
    for block in stream.text.strip().split("\n\n"):
        if block.startswith("event: done"):
            for line in block.splitlines():
                if line.startswith("data:"):
                    done_book_id = json.loads(line[5:].strip())["result"]["book_id"]
    assert done_book_id
    bk = client.get(f"/api/books/{done_book_id}", headers=headers)
    assert bk.status_code == 200
    assert bk.json()["book"]["chapter_count"] == 2


def test_rag_eval_benchmark_endpoint_zero_spoiler_leaks(client: TestClient):
    res = client.get("/api/eval/benchmark", params={"top_k": 5})
    assert res.status_code == 200
    data = res.json()
    assert set(data["modes"].keys()) == {"lexical", "semantic", "hybrid_rrf", "hybrid_rerank"}
    for m_name, metrics in data["modes"].items():
        assert metrics["spoiler_leak_rate"] == 0.0, f"Spoiler leak in {m_name}"
        assert metrics["spoiler_leaks"] == 0
        assert metrics["spoiler_tests_total"] >= 4
        assert 0.0 <= metrics["ndcg_at_k"] <= 1.0
        assert "by_bucket" in metrics and "spoiler_shield" in metrics["by_bucket"]
    assert data["modes"]["hybrid_rerank"]["recall_at_k"] > 0.5


def test_query_embedding_cache_and_vectorized_spoiler_mask(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from backend.app import db
    from backend.app.rag.retriever import search_library

    embedding_engine.clear_query_cache()
    orig_embed = embedding_engine.embed_texts
    calls = {"n": 0}

    def _counting_embed(texts, titles=None):
        calls["n"] += 1
        return orig_embed(texts, titles=titles)

    monkeypatch.setattr(embedding_engine, "embed_texts", _counting_embed)
    v1 = embedding_engine.embed_query("supreme excellence without fighting")
    v2 = embedding_engine.embed_query("supreme excellence without fighting")
    assert calls["n"] == 1
    assert (v1 == v2).all()

    embedding_engine.clear_query_cache()
    _ = embedding_engine.embed_query("supreme excellence without fighting")
    assert calls["n"] == 2

    # Verify progress_override strictly enforces Spoiler Shield without persisting to DB
    with db.db_session() as conn:
        res = search_library(
            conn=conn,
            user_id=None,
            query="Arctic ice Walton Clerval Elizabeth wedding murder",
            book_id="book_frankenstein",
            mode="hybrid",
            respect_spoilers=True,
            top_k=5,
            progress_override={"book_frankenstein": (2, True)},
        )
        assert res["trace"]["held_back_chunks"] > 0
        assert all(h["chapter_number"] <= 2 for h in res["hits"])
        assert conn.execute("SELECT COUNT(*) FROM reading_progress").fetchone()[0] == 0
