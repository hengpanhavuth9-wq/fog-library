/** Safe DOM rendering helpers for The Fog Library. */

import { state } from "./state.js";

export const $ = (id) => document.getElementById(id);

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function appendInlineFormatted(parent, text, hits, onJumpHit) {
  // Tokenize citations [C1], bold **text**, and inline `code` safely via DOM nodes
  const pattern = /(\[C\d+\]|\*\*[^*]+\*\*|`[^`]+`)/g;
  let lastIdx = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIdx) {
      parent.append(document.createTextNode(text.slice(lastIdx, match.index)));
    }
    const token = match[0];
    if (token.startsWith("[C") && token.endsWith("]")) {
      const code = token.slice(1, -1);
      const hit = (hits || []).find((h) => h.citation === code);
      if (hit) {
        const btn = el("button", "cite-btn", `${hit.citation} · Ch.${hit.chapter_number}`);
        btn.type = "button";
        btn.title = `${hit.book_title} — ${hit.chapter_title}`;
        btn.onclick = () => onJumpHit(hit);
        parent.append(btn);
      } else {
        parent.append(document.createTextNode(token));
      }
    } else if (token.startsWith("**") && token.endsWith("**")) {
      parent.append(el("strong", null, token.slice(2, -2)));
    } else if (token.startsWith("`") && token.endsWith("`")) {
      parent.append(el("code", null, token.slice(1, -1)));
    }
    lastIdx = pattern.lastIndex;
  }
  if (lastIdx < text.length) {
    parent.append(document.createTextNode(text.slice(lastIdx)));
  }
}

export function renderRichProse(container, rawText, hits, onJumpHit) {
  container.replaceChildren();
  const blocks = (rawText || "").split(/\n\s*\n/);
  for (const block of blocks) {
    const trimmed = block.trim();
    if (!trimmed) continue;
    const lines = trimmed.split(/\n/);
    const isList = lines.every((l) => /^[-*•]\s+/.test(l.trim()));
    if (isList) {
      const ul = el("ul");
      for (const l of lines) {
        const li = el("li");
        appendInlineFormatted(li, l.trim().replace(/^[-*•]\s+/, ""), hits, onJumpHit);
        ul.append(li);
      }
      container.append(ul);
    } else {
      const p = el("p");
      lines.forEach((line, idx) => {
        if (idx > 0) p.append(document.createElement("br"));
        appendInlineFormatted(p, line, hits, onJumpHit);
      });
      container.append(p);
    }
  }
}

const COVER_PALETTE = ["#7c2d3a", "#1f4e79", "#2f5d50", "#6b4c9a", "#8a5a19", "#24515e", "#5b2a6e", "#3d4f2a", "#7a3b1d", "#2c3e66"];

function hashStr(str) {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) | 0;
  return Math.abs(h);
}

/** Book cover: real image when available, otherwise a typeset fallback cover. */
export function bookCover(book) {
  const wrap = el("div", "book-cover");
  const accent = book.cover_accent && book.cover_accent !== "#8c1f33" ? book.cover_accent : COVER_PALETTE[hashStr(book.title || "") % COVER_PALETTE.length];
  wrap.style.setProperty("--cover-accent", accent);
  const fallback = () => {
    wrap.classList.add("fallback");
    wrap.replaceChildren(el("span", "fc-rule"), el("span", "fc-title", book.title), el("span", "fc-author", book.author || ""));
  };
  if (book.cover_url) {
    const img = el("img");
    img.loading = "lazy";
    img.alt = `${book.title} cover`;
    img.src = book.cover_url;
    img.onerror = fallback;
    wrap.append(img);
  } else {
    fallback();
  }
  return wrap;
}

let starterCache = null;
export function forceRefreshStarters() {
  starterCache = null;
}

function pickStarterQuestions() {
  const scoped = state.scopedBookDetail?.book?.suggested_questions;
  if (scoped?.length) return scoped.slice(0, 2);
  if (starterCache && starterCache.n === state.books.length) return starterCache.q;
  const pool = [];
  for (const b of state.books) for (const q of b.suggested_questions || []) pool.push(q);
  pool.push("What books do you recommend for me to read?", "Which books here are about Cambodia?");
  const picked = [];
  while (picked.length < 2 && pool.length) {
    const q = pool.splice(Math.floor(Math.random() * pool.length), 1)[0];
    if (!picked.includes(q)) picked.push(q);
  }
  starterCache = { n: state.books.length, q: picked };
  return picked;
}

export function renderHeaderAndAccount() {
  document.documentElement.setAttribute("data-theme", state.theme);
  document.documentElement.setAttribute("data-bg", state.bgStyle || "art");
  document.documentElement.setAttribute("data-festive", state.festive ? "on" : "off");
  $("langPillText").textContent = state.language === "Khmer" ? "ខ្មែរ" : "EN";
  $("retrievalModeSelect").value = state.retrievalMode;
  $("navBooksCount").textContent = String(state.books.length);

  if (state.user) {
    const name = state.user.name || "Reader";
    $("accountNameText").textContent = name;
    $("accountAvatar").textContent = name.slice(0, 1).toUpperCase();
  }

  const prov = state.providersInfo;
  const ollamaModels = prov?.ollama?.models || [];
  const ollamaUp = Boolean(prov?.ollama?.available && ollamaModels.length);
  const pickedOllama = ollamaModels.includes(state.settings.ollamaModel)
    ? state.settings.ollamaModel
    : prov?.ollama?.default_model || ollamaModels[0] || "Ollama";
  let activeModel = "Offline Search";
  if ((state.settings.provider === "ollama" || state.settings.provider === "auto") && ollamaUp) {
    activeModel = pickedOllama;
  } else if (state.settings.provider === "gemini" || (state.settings.provider === "auto" && (state.settings.geminiApiKey || prov?.gemini_env_configured))) {
    activeModel = "Gemini";
  } else if (state.settings.provider === "openai" || (state.settings.provider === "auto" && (state.settings.openaiApiKey || prov?.openai_env_configured))) {
    activeModel = "OpenAI";
  }
  $("modelPillLabel").textContent = activeModel;
  $("accountSubText").textContent = state.user?.is_guest ? `Guest · ${activeModel}` : activeModel;
}

export function renderSidebar(handlers) {
  $("navNewChat").classList.toggle("active", state.view === "chat" && !state.activeConversationId);
  $("navLibrary").classList.toggle("active", state.view === "library");

  // Books Read history list (only books the reader has actually opened)
  const booksSection = $("booksReadSection");
  const booksList = $("booksReadList");
  const readBooks = state.recentBooks.filter((item) => Boolean(item.last_read_at)).slice(0, 8);
  if (booksSection && booksList) {
    booksSection.hidden = readBooks.length === 0;
    booksList.replaceChildren();
    for (const item of readBooks) {
      const isActive = state.view === "reader" && state.readerChapterData?.book_id === item.book_id;
      const row = el("div", `side-row${isActive ? " active" : ""}`);

      const mainBtn = el("button", "side-row-main");
      mainBtn.type = "button";
      mainBtn.title = `${item.title} — Continue Ch. ${item.last_chapter_number}`;
      mainBtn.onclick = () => handlers.onOpenBookLastRead(item);

      const dot = el("span", "spine-dot");
      dot.style.background = item.cover_accent || "var(--accent)";
      mainBtn.append(
        dot,
        el("span", "side-row-title", item.title),
        el("span", "chap-tag", `Ch.${item.last_chapter_number}`)
      );

      const chatBtn = el("button", "side-row-action", "💬");
      chatBtn.type = "button";
      chatBtn.title = `Ask AI about ${item.title}`;
      chatBtn.onclick = (e) => {
        e.stopPropagation();
        handlers.onScopeBookAndChat(item.book_id);
      };

      row.append(mainBtn, chatBtn);
      booksList.append(row);
    }
  }

  // Recent Chats list
  const chatsList = $("recentChatsList");
  chatsList.replaceChildren();
  if (!state.conversations.length) {
    chatsList.append(el("p", "muted small", "No chats yet"));
    return;
  }
  for (const conv of state.conversations) {
    const isActive = state.view === "chat" && state.activeConversationId === conv.id;
    const row = el("div", `side-row${isActive ? " active" : ""}`);

    const mainBtn = el("button", "side-row-main");
    mainBtn.type = "button";
    mainBtn.onclick = () => handlers.onOpenConversation(conv.id);
    mainBtn.append(el("span", "side-row-title", conv.title));

    const delBtn = el("button", "side-row-action", "×");
    delBtn.type = "button";
    delBtn.title = "Delete chat";
    delBtn.onclick = (e) => {
      e.stopPropagation();
      handlers.onDeleteConversation(conv.id);
    };

    row.append(mainBtn, delBtn);
    chatsList.append(row);
  }
}

export function renderViewVisibility() {
  $("view-chat").hidden = state.view !== "chat";
  $("view-library").hidden = state.view !== "library";
  $("view-reader").hidden = state.view !== "reader";
}

export function renderComposerControls() {
  const bookSel = $("scopeBookSelect");
  const prevBook = state.scopeBookId;
  bookSel.replaceChildren(el("option", null, "All Books"));
  bookSel.firstChild.value = "";
  for (const b of state.books) {
    const opt = el("option", null, b.title);
    opt.value = b.id;
    bookSel.append(opt);
  }
  bookSel.value = prevBook || "";

  const chapSel = $("scopeChapterSelect");
  const spoilerBtn = $("spoilerPillBtn");
  if (!state.scopeBookId || !state.scopedBookDetail) {
    chapSel.hidden = true;
    spoilerBtn.hidden = true;
  } else {
    const detail = state.scopedBookDetail;
    const book = detail.book;
    chapSel.hidden = false;
    chapSel.replaceChildren(el("option", null, "All Unlocked Chapters"));
    chapSel.firstChild.value = "";
    for (const ch of detail.chapters || []) {
      const label = ch.unlocked
        ? `Ch. ${ch.chapter_number}: ${ch.title}`
        : `🔒 Ch. ${ch.chapter_number}: ${ch.title}`;
      const opt = el("option", null, label);
      opt.value = ch.id;
      opt.disabled = !ch.unlocked;
      chapSel.append(opt);
    }
    chapSel.value = state.scopeChapterId || "";

    spoilerBtn.hidden = false;
    $("spoilerPillText").textContent = book.spoiler_shield_enabled
      ? `Bookmark Ch. ${book.current_chapter}/${book.chapter_count}`
      : "Shield OFF";
  }

  const sendBtn = $("composerSendBtn");
  const icon = $("sendIcon");
  if (state.isStreaming) {
    sendBtn.title = "Stop generating";
    icon.innerHTML = '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>';
  } else {
    sendBtn.title = "Send message";
    icon.innerHTML = '<path d="M12 19V5"/><path d="m5 12 7-7 7 7"/>';
  }
}

export function renderChatView(handlers) {
  const chatView = $("view-chat");
  const isHero = state.messages.length === 0;
  chatView.classList.toggle("is-hero", isHero);

  if (isHero) {
    const starterWrap = $("starterPrompts");
    starterWrap.replaceChildren();
    for (const p of pickStarterQuestions()) {
      const btn = el("button", "prompt-pill", p);
      btn.type = "button";
      btn.onclick = () => handlers.onStarterPrompt(p);
      starterWrap.append(btn);
    }

    const contWrap = $("continueStrip");
    contWrap.replaceChildren();
    const readIds = new Set();
    const shelf = [];
    for (const item of state.recentBooks) {
      if (item.last_read_at && shelf.length < 8) {
        shelf.push(item);
        readIds.add(item.book_id);
      }
    }
    $("shelfLabel").textContent = shelf.length ? "Continue reading" : "Featured books";
    const featured = [...state.books].sort((x, y) => (y.cover_url ? 1 : 0) - (x.cover_url ? 1 : 0));
    for (const b of featured) {
      if (shelf.length >= 8) break;
      if (readIds.has(b.id)) continue;
      const rec = state.recentBooks.find((r) => r.book_id === b.id);
      if (rec) shelf.push(rec);
    }
    for (const item of shelf) {
      const book = state.books.find((b) => b.id === item.book_id) || item;
      const card = el("div", "shelf-card");
      card.setAttribute("role", "button");
      card.tabIndex = 0;
      card.title = `${item.title} — ${item.last_read_at ? `continue Ch. ${item.last_chapter_number}` : "start reading"}`;
      card.onclick = () => (item.last_read_at ? handlers.onOpenBookLastRead(item) : handlers.onOpenBook(item.book_id));
      card.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          card.click();
        }
      };
      const coverWrap = el("div", "shelf-cover-wrap");
      coverWrap.append(bookCover(book));
      const askChip = el("button", "shelf-ask-chip", "Ask AI");
      askChip.type = "button";
      askChip.title = `Ask AI about ${item.title}`;
      askChip.onclick = (e) => {
        e.stopPropagation();
        handlers.onScopeBookAndChat(item.book_id);
      };
      coverWrap.append(askChip);
      card.append(
        coverWrap,
        el("strong", "shelf-title", item.title),
        el("span", "shelf-meta", item.last_read_at ? `Ch. ${item.last_chapter_number} of ${item.chapter_count}` : item.author)
      );
      contWrap.append(card);
    }
    return;
  }

  const list = $("chatMessages");
  list.replaceChildren();
  for (const msg of state.messages) {
    const row = el("div", `msg-row ${msg.role}`);
    if (msg.role === "user") {
      row.append(el("div", "msg-bubble-user", msg.content));
      list.append(row);
      continue;
    }

    const wrap = el("div", "msg-assistant");
    const meta = el("div", "msg-meta-bar");
    meta.append(el("strong", null, "Fog Librarian"));
    if (msg.provider) meta.append(el("span", "msg-meta-badge", msg.provider));
    if (msg.latency_ms) meta.append(el("span", null, `${Math.round(msg.latency_ms)} ms`));
    wrap.append(meta);

    const prose = el("div", "msg-prose");
    if (!msg.content && state.isStreaming) {
      prose.append(el("p", "muted", "Thinking…"));
    } else {
      renderRichProse(prose, msg.content, msg.hits, handlers.onJumpHit);
    }
    wrap.append(prose);

    if (msg.hits && msg.hits.length > 0) {
      const det = el("details", "sources-details");
      const heldBack = msg.trace?.held_back_chunks || 0;
      const summaryLabel = heldBack > 0
        ? `Sources (${msg.hits.length} passages cited · ${heldBack} later passages hidden by bookmark)`
        : `Sources (${msg.hits.length} passages cited)`;
      det.append(el("summary", null, summaryLabel));

      const sList = el("div", "sources-list");
      for (const h of msg.hits) {
        const card = el("div", "source-card");
        const top = el("div", "row between");
        top.append(
          el("strong", "small", `[${h.citation}] ${h.book_title} — Ch. ${h.chapter_number}: ${h.chapter_title}`),
          el("span", "muted small", `Score ${h.rrf_score}`)
        );
        const ex = el("p", "muted small", h.excerpt);
        const jumpBtn = el("button", "btn-ghost sm", `Read Ch. ${h.chapter_number} →`);
        jumpBtn.type = "button";
        jumpBtn.onclick = () => handlers.onJumpHit(h);
        card.append(top, ex, jumpBtn);
        sList.append(card);
      }
      det.append(sList);
      wrap.append(det);
    }

    row.append(wrap);
    list.append(row);
  }
  list.scrollTop = list.scrollHeight;
}

export function renderLibraryView(handlers) {
  const genres = ["ALL", ...new Set(state.books.map((b) => b.genre))];
  const chips = $("genreChips");
  chips.replaceChildren();
  for (const g of genres) {
    const count = g === "ALL" ? state.books.length : state.books.filter((b) => b.genre === g).length;
    const b = el("button", `genre-chip${state.libraryGenre === g ? " active" : ""}`, `${g === "ALL" ? "All" : g} · ${count}`);
    b.type = "button";
    b.onclick = () => handlers.onFilterGenre(g);
    chips.append(b);
  }

  const progressOf = (bookId) => {
    const r = state.recentBooks.find((x) => x.book_id === bookId);
    if (!r || !r.last_read_at || !r.chapter_count) return null;
    return { pct: Math.round((r.last_chapter_number / r.chapter_count) * 100), chap: r.last_chapter_number, rec: r };
  };

  const q = state.librarySearch.trim().toLowerCase();
  let filtered = state.books.filter((b) => {
    if (state.libraryGenre !== "ALL" && b.genre !== state.libraryGenre) return false;
    if (!q) return true;
    return `${b.title} ${b.author} ${b.genre}`.toLowerCase().includes(q);
  });
  const sort = state.librarySort || "default";
  if (sort === "title") filtered = [...filtered].sort((a, b) => a.title.localeCompare(b.title));
  if (sort === "author") filtered = [...filtered].sort((a, b) => a.author.localeCompare(b.author));
  if (sort === "progress") filtered = filtered.filter((b) => progressOf(b.id));

  $("libraryCountLine").textContent = `${state.books.length} books · ${filtered.length} shown`;
  const grid = $("libraryGrid");
  grid.replaceChildren();
  if (!filtered.length) {
    grid.append(el("p", "muted", "No books match that filter."));
    return;
  }

  for (const b of filtered) {
    const prog = progressOf(b.id);
    const card = el("article", "lib-card");
    const coverBtn = el("button", "lib-cover-btn");
    coverBtn.type = "button";
    coverBtn.title = prog ? `Continue Ch. ${prog.chap}` : "Start reading";
    coverBtn.onclick = () => (prog ? handlers.onOpenBookLastRead(prog.rec) : handlers.onOpenBook(b.id));
    coverBtn.append(bookCover(b));
    if (prog) {
      const track = el("div", "cover-progress");
      const fill = el("i");
      fill.style.width = `${Math.max(4, prog.pct)}%`;
      track.append(fill);
      coverBtn.append(track);
    }
    const hover = el("div", "lib-cover-hover");
    hover.append(el("span", "lib-hover-cta", prog ? `Continue · Ch. ${prog.chap}` : "Read"));
    coverBtn.append(hover);

    const meta = el("div", "lib-meta");
    meta.append(
      el("h3", "lib-title", b.title),
      el("div", "lib-author", b.author),
      el("div", "lib-sub", `${b.genre} · ${b.chapter_count} ch${b.word_count ? ` · ${Math.max(1, Math.round(b.word_count / 1000))}k words` : ""}${b.image_count ? ` · ${b.image_count} pics` : ""}`)
    );

    const actions = el("div", "lib-actions");
    const askBtn = el("button", "mini-btn", "Ask AI");
    askBtn.type = "button";
    askBtn.onclick = () => handlers.onScopeBookAndChat(b.id);
    const bmBtn = el("button", "mini-btn", "Bookmark");
    bmBtn.type = "button";
    bmBtn.onclick = () => handlers.onOpenBookmarkModal(b.id);
    actions.append(askBtn, bmBtn);
    if (!b.is_seed && !String(b.id).startsWith("book_pg")) {
      const delBtn = el("button", "mini-btn danger", "Delete");
      delBtn.type = "button";
      delBtn.onclick = () => handlers.onDeleteBook(b.id, b.title);
      actions.append(delBtn);
    }
    meta.append(actions);
    card.append(coverBtn, meta);
    grid.append(card);
  }
}

function isSafeImageUrl(url) {
  if (!url || typeof url !== "string") return false;
  const trimmed = url.trim();
  return trimmed.startsWith("/media/") || trimmed.startsWith("/covers/") || /^https:\/\//i.test(trimmed);
}

function openLightbox(url, caption) {
  if (!isSafeImageUrl(url)) return;
  const modal = $("imageLightboxModal");
  const img = $("lightboxImg");
  const cap = $("lightboxCaption");
  if (!modal || !img) return;
  img.src = url;
  img.alt = caption || "Book picture";
  if (cap) cap.textContent = caption || "Book illustration";
  modal.showModal();
}

function buildFigureNode(imgItem, handlers) {
  const fig = el("figure", "reader-figure");
  if (isSafeImageUrl(imgItem.image_url)) {
    const img = el("img");
    img.loading = "lazy";
    img.src = imgItem.image_url;
    img.alt = imgItem.caption || "Chapter illustration";
    img.title = "Click to enlarge";
    img.onclick = () => openLightbox(imgItem.image_url, imgItem.caption);
    fig.append(img);
  }
  const bar = el("figcaption", "reader-figcaption");
  const labelText = imgItem.caption || (imgItem.page_number ? `Page ${imgItem.page_number} illustration` : "Illustration");
  bar.append(el("span", null, labelText));
  if (imgItem.id && imgItem.book_id && imgItem.chapter_id && handlers?.onDeleteChapterImage) {
    const del = el("button", "figure-del-btn", "Remove");
    del.type = "button";
    del.title = "Remove picture";
    del.onclick = () => handlers.onDeleteChapterImage(imgItem.book_id, imgItem.chapter_id, imgItem.id);
    bar.append(del);
  }
  fig.append(bar);
  return fig;
}

function _appendTextWithUserHighlights(parent, text, absOffset, userNotes, onNoteClick) {
  if (!userNotes?.length || !text) {
    parent.append(document.createTextNode(text));
    return;
  }
  const segEnd = absOffset + text.length;
  const spans = [];
  for (const n of userNotes) {
    if (!n.quote) continue;
    let s = Number(n.char_start) || 0;
    let e = Number(n.char_end) || 0;
    if (e <= s) {
      const idx = text.indexOf(n.quote);
      if (idx !== -1) {
        s = absOffset + idx;
        e = s + n.quote.length;
      } else {
        continue;
      }
    }
    const os = Math.max(absOffset, s);
    const oe = Math.min(segEnd, e);
    if (oe > os) spans.push({ start: os - absOffset, end: oe - absOffset, note: n });
  }
  if (!spans.length) {
    parent.append(document.createTextNode(text));
    return;
  }
  spans.sort((a, b) => a.start - b.start);
  let cursor = 0;
  for (const sp of spans) {
    if (sp.start < cursor) continue;
    if (sp.start > cursor) parent.append(document.createTextNode(text.slice(cursor, sp.start)));
    const mark = el("mark", `user-highlight hl-${sp.note.color || "amber"}`, text.slice(sp.start, sp.end));
    mark.title = sp.note.note ? `Note: ${sp.note.note}` : "Highlighted passage (click to view notes)";
    mark.onclick = (ev) => {
      ev.stopPropagation();
      if (onNoteClick) onNoteClick(sp.note);
    };
    parent.append(mark);
    cursor = sp.end;
  }
  if (cursor < text.length) parent.append(document.createTextNode(text.slice(cursor)));
}

function _buildParaBlock(blockText, absOffset, handlers) {
  const leadTrim = blockText.length - blockText.trimStart().length;
  const t = blockText.trim();
  if (!t) return null;
  const mdImg = t.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
  if (mdImg && isSafeImageUrl(mdImg[2])) {
    return buildFigureNode({ image_url: mdImg[2], caption: mdImg[1].trim() }, handlers);
  }
  const p = el("p");
  p.dataset.charStart = String(absOffset + leadTrim);
  _appendTextWithUserHighlights(p, t, absOffset + leadTrim, state.readerNotes || [], handlers?.onOpenNote);
  return p;
}

export function renderReaderView(handlers) {
  const ch = state.readerChapterData;
  const detail = state.readerBookDetail;
  const wrap = $("readerContentWrap");
  const chapSel = $("readerChapterSelect");
  const bmBtn = $("readerBookmarkBtn");
  const addImgBtn = $("readerAddImgBtn");
  const notesBtn = $("readerNotesBtn");

  if (!ch || !detail) {
    chapSel.replaceChildren();
    bmBtn.hidden = true;
    if (addImgBtn) addImgBtn.hidden = true;
    if (notesBtn) notesBtn.textContent = "Notes";
    wrap.replaceChildren(el("p", "muted", "Choose any book from Books Read or Library to start reading."));
    return;
  }

  chapSel.replaceChildren();
  for (const item of detail.chapters || []) {
    const picTag = item.unlocked && item.image_count > 0 ? " 🖼" : "";
    const label = item.unlocked
      ? `Ch. ${item.chapter_number}: ${item.title}${picTag}`
      : `🔒 Ch. ${item.chapter_number}: ${item.title}`;
    const opt = el("option", null, label);
    opt.value = item.id;
    chapSel.append(opt);
  }
  chapSel.value = ch.id;

  if (ch.chapter_number > ch.current_bookmark) {
    bmBtn.hidden = false;
    bmBtn.textContent = `Set Bookmark to Ch. ${ch.chapter_number}`;
    bmBtn.onclick = () => handlers.onSetBookmark(ch.book_id, ch.chapter_number);
  } else {
    bmBtn.hidden = true;
  }
  if (addImgBtn) {
    addImgBtn.hidden = ch.locked && !ch.peeking;
  }
  if (notesBtn) {
    const nc = (state.readerNotes || []).length;
    notesBtn.textContent = nc > 0 ? `Notes (${nc})` : "Notes";
  }

  const art = el("article", `reader-article font-${state.readerFontFamily || "sans"} lh-${state.readerLineHeight || "cozy"}`);
  art.style.setProperty("--reader-size", `${state.readerFontSize}px`);

  const headerCard = el("div", "reader-header-card");
  if (isSafeImageUrl(ch.book_cover_url)) {
    const cov = el("img", "reader-cover-thumb");
    cov.src = ch.book_cover_url;
    cov.alt = `${ch.book_title} cover`;
    cov.title = "Click to view full cover";
    cov.onclick = () => openLightbox(ch.book_cover_url, `${ch.book_title} — Cover`);
    headerCard.append(cov);
  }
  const headText = el("div", "reader-header-text");
  const imgCount = (ch.images || []).length;
  const estMin = Math.max(1, Math.round((ch.word_count || 0) / 220));
  headText.append(
    el("div", "muted small", `${ch.book_title} · by ${ch.book_author} · Chapter ${ch.chapter_number} (${ch.word_count} words · ~${estMin} min read${imgCount ? ` · ${imgCount} pictures` : ""})`),
    el("h1", null, ch.title)
  );
  headerCard.append(headText);
  art.append(headerCard);

  if (ch.locked && !ch.peeking) {
    const box = el("div", "spoiler-box");
    box.append(
      el("h3", null, "Chapter Locked by Spoiler Shield"),
      el("p", "muted", `Your bookmark is currently on Chapter ${ch.current_bookmark}. Advance your bookmark or peek once to read Chapter ${ch.chapter_number}.`)
    );
    const btns = el("div", "row");
    const adv = el("button", "btn-primary", `Unlock & Move Bookmark to Ch. ${ch.chapter_number}`);
    adv.type = "button";
    adv.onclick = () => handlers.onSetBookmark(ch.book_id, ch.chapter_number);
    const peek = el("button", "btn-ghost", "Peek Once");
    peek.type = "button";
    peek.onclick = () => handlers.onOpenChapter(ch.book_id, ch.id, true);
    btns.append(adv, peek);
    box.append(btns);
    art.append(box);
    wrap.replaceChildren(art);
    return;
  }

  if (ch.summary) {
    art.append(el("div", "reader-summary-box", ch.summary));
  }

  const prose = el("div", "reader-prose");
  const raw = ch.content || "";
  let hl = state.highlightSpan && state.highlightSpan.chapterId === ch.id ? state.highlightSpan : null;
  let hlStart = -1;
  let hlEnd = -1;
  if (hl) {
    if (hl.end > hl.start && hl.start >= 0 && hl.end <= raw.length) {
      hlStart = hl.start;
      hlEnd = hl.end;
    } else if (hl.snippet) {
      const needle = hl.snippet.replace(/^…|…$/g, "").trim().slice(0, 80);
      const pos = needle ? raw.indexOf(needle) : -1;
      if (pos !== -1) {
        hlStart = pos;
        hlEnd = Math.min(raw.length, pos + needle.length);
      }
    }
  }
  if (hl && hlEnd > hlStart) {
    const banner = el("div", "cite-banner");
    banner.append(el("span", null, `Showing cited passage${hl.citation ? ` [${hl.citation}]` : ""}`));
    const clearBtn = el("button", "btn-ghost sm", "Clear");
    clearBtn.type = "button";
    clearBtn.onclick = () => handlers.onClearHighlight?.();
    banner.append(clearBtn);
    art.append(banner);
  }

  let markNode = null;
  const paraNodes = [];
  const pushSplitBlocks = (sliceText, baseOffset) => {
    let offset = 0;
    const parts = sliceText.split(/(\n\s*\n)/);
    for (let i = 0; i < parts.length; i++) {
      const chunk = parts[i];
      if (i % 2 === 0 && chunk.trim()) {
        const node = _buildParaBlock(chunk, baseOffset + offset, handlers);
        if (node) paraNodes.push(node);
      }
      offset += chunk.length;
    }
  };

  if (hlEnd > hlStart) {
    pushSplitBlocks(raw.slice(0, hlStart), 0);
    const p = el("p");
    p.dataset.charStart = String(hlStart);
    markNode = el("mark", "cite-highlight cite-pulse", raw.slice(hlStart, hlEnd));
    p.append(markNode);
    paraNodes.push(p);
    pushSplitBlocks(raw.slice(hlEnd), hlEnd);
  } else {
    pushSplitBlocks(raw, 0);
  }

  // Interleave chapter_images cleanly according to placement_ratio without disturbing text offsets
  const chImages = (ch.images || []).map((img) => ({ ...img, book_id: ch.book_id, chapter_id: ch.id }));
  const bucketBefore = new Map();
  const tailImages = [];
  for (const img of chImages) {
    const ratio = Number.isFinite(img.placement_ratio) ? img.placement_ratio : 1.0;
    if (ratio >= 0.96 || paraNodes.length === 0) {
      tailImages.push(img);
    } else {
      const slot = Math.min(paraNodes.length - 1, Math.max(0, Math.round(ratio * paraNodes.length)));
      if (!bucketBefore.has(slot)) bucketBefore.set(slot, []);
      bucketBefore.get(slot).push(img);
    }
  }

  paraNodes.forEach((node, idx) => {
    if (bucketBefore.has(idx)) {
      for (const img of bucketBefore.get(idx)) prose.append(buildFigureNode(img, handlers));
    }
    prose.append(node);
  });
  for (const img of tailImages) {
    prose.append(buildFigureNode(img, handlers));
  }
  art.append(prose);

  const foot = el("div", "reader-nav-foot");
  const prevBtn = el("button", "btn-ghost", ch.prev_chapter ? `← Ch. ${ch.prev_chapter.chapter_number}: ${ch.prev_chapter.title}` : "← Start of Book");
  prevBtn.type = "button";
  prevBtn.disabled = !ch.prev_chapter;
  if (ch.prev_chapter) prevBtn.onclick = () => handlers.onOpenChapter(ch.book_id, ch.prev_chapter.id);

  const nextBtn = el("button", "btn-primary", ch.next_chapter ? `Ch. ${ch.next_chapter.chapter_number}: ${ch.next_chapter.title} →` : "End of Book");
  nextBtn.type = "button";
  nextBtn.disabled = !ch.next_chapter;
  if (ch.next_chapter) {
    nextBtn.onclick = () => handlers.onOpenChapter(ch.book_id, ch.next_chapter.id);
  }

  foot.append(prevBtn, nextBtn);
  art.append(foot);
  wrap.replaceChildren(art);

  if (markNode) {
    requestAnimationFrame(() => markNode.scrollIntoView({ behavior: "smooth", block: "center" }));
  } else {
    wrap.scrollTop = 0;
  }
}

export function renderQuickSearchModal(data, handlers) {
  const container = $("quickSearchResults");
  container.replaceChildren();
  const hasBooks = data.matching_books?.length > 0;
  const hasChaps = data.matching_chapters?.length > 0;
  const hasHits = data.hits?.length > 0;

  if (!hasBooks && !hasChaps && !hasHits) {
    container.append(el("p", "muted", "No unlocked books, chapters, or passages match that query."));
    return;
  }

  if (hasBooks) {
    container.append(el("div", "side-section-label", "Books"));
    for (const b of data.matching_books) {
      const btn = el("button", "quick-hit-btn");
      btn.type = "button";
      btn.onclick = () => handlers.onQuickOpenBook(b.id);
      btn.append(el("span", null, `${b.title} — ${b.author}`), el("span", "chap-tag", `${b.chapter_count} ch`));
      container.append(btn);
    }
  }

  if (hasChaps) {
    container.append(el("div", "side-section-label", "Chapters"));
    for (const ch of data.matching_chapters) {
      const btn = el("button", "quick-hit-btn");
      btn.type = "button";
      btn.onclick = () => handlers.onQuickOpenChapter(ch.book_id, ch.id);
      btn.append(el("span", null, `${ch.book_title} · Ch. ${ch.chapter_number}: ${ch.title}`), el("span", "chap-tag", "Read →"));
      container.append(btn);
    }
  }

  if (hasHits) {
    container.append(el("div", "side-section-label", "Passages"));
    for (const h of data.hits) {
      const btn = el("button", "quick-hit-btn");
      btn.type = "button";
      btn.onclick = () => handlers.onQuickOpenHit(h);
      btn.append(el("span", "small", `${h.book_title} (Ch. ${h.chapter_number}): ${h.excerpt}`), el("span", "chap-tag", "Jump →"));
      container.append(btn);
    }
  }
}

export function renderNotesList(notes, handlers) {
  const body = $("notesListBody");
  if (!body) return;
  body.replaceChildren();
  if (!notes?.length) {
    body.append(el("p", "muted small", "No highlights or notes saved here yet. Select text in the chapter to highlight it."));
    return;
  }
  for (const n of notes) {
    const card = el("div", `note-card hl-${n.color || "amber"}`);
    const top = el("div", "row between");
    top.append(
      el("span", "chap-tag", `Ch. ${n.chapter_number}${n.chapter_title ? ` · ${n.chapter_title}` : ""}`),
      (() => {
        const acts = el("div", "row");
        const jump = el("button", "mini-btn", "Jump →");
        jump.type = "button";
        jump.onclick = () => handlers.onJumpNote(n);
        const del = el("button", "mini-btn danger", "Delete");
        del.type = "button";
        del.onclick = () => handlers.onDeleteNote(n.id);
        acts.append(jump, del);
        return acts;
      })()
    );
    card.append(top);
    if (n.quote) card.append(el("blockquote", "note-quote", `“${n.quote}”`));
    if (n.note) card.append(el("p", "small", n.note));
    body.append(card);
  }
}

export function renderRecapModal(data) {
  $("recapTitle").textContent = `Previously in ${data.title}`;
  $("recapScopeLine").textContent = data.up_to_chapter > 0
    ? `Chapters 1–${data.up_to_chapter} of ${data.total_chapters} · ${data.spoiler_shield_enabled ? "Spoiler Shield ON" : "All Unlocked"} · ${data.provider}`
    : `No chapters unlocked yet · Spoiler-free premise`;

  const body = $("recapBody");
  body.replaceChildren();

  const prose = el("div", "recap-prose");
  renderRichProse(prose, data.recap || "", [], () => {});
  body.append(prose);

  if (data.characters?.length) {
    body.append(el("div", "side-section-label", "Characters & Key Terms (Unlocked)"));
    const chips = el("div", "recap-chips");
    for (const c of data.characters) {
      chips.append(el("span", "recap-chip", `${c.name}${c.chapter ? ` · Ch.${c.chapter}` : ""}`));
    }
    body.append(chips);
  }

  if (data.chapter_highlights?.length) {
    const det = el("details", "advanced-box");
    det.append(el("summary", null, `Chapter Digest (${data.chapter_highlights.length} unlocked)`));
    const list = el("div", "recap-digest");
    list.style.marginTop = "10px";
    for (const h of data.chapter_highlights) {
      const row = el("div", "recap-chap-row");
      row.append(
        el("strong", "small", `Ch. ${h.chapter_number}: ${h.title}`),
        el("p", "muted small", h.summary || "")
      );
      list.append(row);
    }
    det.append(list);
    body.append(det);
  }
}

export function renderBenchmarkTable(data) {
  const box = $("benchmarkResultsBox");
  if (!box) return;
  box.hidden = false;
  box.replaceChildren();
  const corp = data.corpus || {};
  box.append(
    el(
      "div",
      "muted small",
      `${corp.books || 0} books · ${corp.chunks || 0} chunks · ${corp.embedding_model || ""} · k=${data.top_k}`
    )
  );
  const table = el("table", "bench-table");
  const thead = el("thead");
  const hr = el("tr");
  for (const label of ["Mode", "R@1", `R@${data.top_k}`, "MRR", "NDCG", "Leaks", "Avg ms"]) {
    hr.append(el("th", null, label));
  }
  thead.append(hr);
  table.append(thead);

  const tbody = el("tbody");
  for (const [name, m] of Object.entries(data.modes || {})) {
    const tr = el("tr");
    tr.append(
      el("td", null, name),
      el("td", null, `${(m.recall_at_1 * 100).toFixed(0)}%`),
      el("td", null, `${(m.recall_at_k * 100).toFixed(0)}%`),
      el("td", null, m.mrr.toFixed(3)),
      el("td", null, (m.ndcg_at_k ?? 0).toFixed(3)),
      el("td", null, `${m.spoiler_leaks}/${m.spoiler_tests_total}`),
      el("td", null, `${m.avg_ms.toFixed(1)}`)
    );
    tbody.append(tr);
  }
  table.append(tbody);
  box.append(table);
}
