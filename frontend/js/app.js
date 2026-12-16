/** Application controller for The Fog Library. */

import { api, getToken, setToken } from "./api.js";
import {
  $,
  el,
  renderChatView,
  renderComposerControls,
  renderHeaderAndAccount,
  renderLibraryView,
  renderQuickSearchModal,
  renderReaderView,
  renderSidebar,
  renderViewVisibility,
} from "./render.js";
import { saveSettings, state } from "./state.js";

let streamAbort = null;
let gateMode = "login";
let quickSearchTimer = null;
let activeBookmarkBookId = null;

function setView(viewName) {
  state.view = viewName;
  renderViewVisibility();
  renderSidebar(handlers);
}

function autoResizeComposer() {
  const ta = $("composerInput");
  ta.style.height = "auto";
  ta.style.height = `${Math.min(220, Math.max(76, ta.scrollHeight))}px`;
}

async function refreshLibraryData() {
  const [booksRes, recentRes, convRes] = await Promise.all([
    api.listBooks(),
    api.recentReading(),
    api.listConversations(),
  ]);
  state.books = booksRes.books || [];
  state.recentBooks = recentRes.recent || [];
  state.conversations = convRes.conversations || [];

  if (state.scopeBookId) {
    try {
      state.scopedBookDetail = await api.getBook(state.scopeBookId);
    } catch {
      state.scopeBookId = "";
      state.scopeChapterId = "";
      state.scopedBookDetail = null;
    }
  }
}

async function refreshProviders() {
  try {
    state.providersInfo = await api.providers(state.settings.ollamaBaseUrl);
  } catch {
    state.providersInfo = null;
  }
  populateSettingsModal();
  renderHeaderAndAccount();
}

function populateSettingsModal() {
  $("providerSelect").value = state.settings.provider;
  if (state.settings.ollamaBaseUrl === "http://localhost:11434") {
    state.settings.ollamaBaseUrl = "http://127.0.0.1:11434";
    saveSettings();
  }
  $("ollamaUrlInput").value = state.settings.ollamaBaseUrl;
  $("geminiKeyInput").value = state.settings.geminiApiKey;
  $("openaiKeyInput").value = state.settings.openaiApiKey;
  $("topKSlider").value = String(state.settings.topK);
  $("topKVal").textContent = String(state.settings.topK);

  const select = $("ollamaModelSelect");
  const defaultModel = state.providersInfo?.ollama?.default_model || "";
  select.replaceChildren(el("option", null, defaultModel ? `Auto (${defaultModel})` : "Auto"));
  select.firstChild.value = "";
  const models = state.providersInfo?.ollama?.models || [];
  for (const m of models) {
    const opt = el("option", null, m);
    opt.value = m;
    select.append(opt);
  }
  if (state.settings.ollamaModel && models.length && !models.includes(state.settings.ollamaModel)) {
    // Clear stale embedding-only or removed model saved earlier in localStorage
    state.settings.ollamaModel = "";
    saveSettings();
  }
  select.value = state.settings.ollamaModel || "";

  $("providerStatusLine").textContent = state.providersInfo?.ollama?.available
    ? "● Running locally on your PC"
    : "○ Local Ollama offline — using offline search";
}

async function enterAppWithUser(user) {
  state.user = user;
  $("authGate").hidden = true;
  $("appShell").hidden = false;
  await Promise.all([refreshLibraryData(), refreshProviders()]);
  renderAll();
}

function showAuthGate() {
  state.user = null;
  $("appShell").hidden = true;
  $("authGate").hidden = false;
  $("gateErr").textContent = "";
}

async function sendChatMessage(text) {
  const msg = text.trim();
  if (!msg || state.isStreaming) return;

  if (!state.activeConversationId) {
    const created = await api.createConversation({
      title: "New chat",
      book_id: state.scopeBookId || null,
      chapter_id: state.scopeChapterId || null,
    });
    state.activeConversationId = created.conversation.id;
  }

  state.messages.push({ role: "user", content: msg });
  const assistantMsg = {
    role: "assistant",
    content: "",
    provider: "",
    intent: "book_rag",
    hits: [],
    trace: {},
    latency_ms: 0,
  };
  state.messages.push(assistantMsg);
  state.isStreaming = true;

  $("composerInput").value = "";
  autoResizeComposer();
  renderComposerControls();
  renderChatView(handlers);

  streamAbort = new AbortController();
  try {
    await api.streamChatMessage(
      state.activeConversationId,
      {
        message: msg,
        book_id: state.scopeBookId || null,
        chapter_id: state.scopeChapterId || null,
        language: state.language,
        mode: state.retrievalMode,
        top_k: state.settings.topK,
        provider: state.settings.provider,
        ollama_base_url: state.settings.ollamaBaseUrl,
        ollama_model: state.settings.ollamaModel || null,
        gemini_api_key: state.settings.geminiApiKey || null,
        openai_api_key: state.settings.openaiApiKey || null,
      },
      {
        signal: streamAbort.signal,
        onTrace(payload) {
          assistantMsg.hits = payload.hits || [];
          assistantMsg.trace = payload.trace || {};
          assistantMsg.intent = payload.intent || "book_rag";
          if (payload.conversation_title) {
            const c = state.conversations.find((x) => x.id === state.activeConversationId);
            if (c) {
              c.title = payload.conversation_title;
              renderSidebar(handlers);
            }
          }
        },
        onMeta(meta) {
          assistantMsg.provider = meta.provider || "Model";
          renderChatView(handlers);
        },
        onToken(tok) {
          assistantMsg.content += tok.text || "";
          renderChatView(handlers);
        },
        onDone(done) {
          if (done.answer) assistantMsg.content = done.answer;
          if (done.provider) assistantMsg.provider = done.provider;
          if (done.total_ms) assistantMsg.latency_ms = done.total_ms;
        },
      }
    );
  } catch (err) {
    if (err.name !== "AbortError") {
      assistantMsg.content = `Sorry, something went wrong: ${err.message}`;
    }
  } finally {
    state.isStreaming = false;
    streamAbort = null;
    await refreshLibraryData();
    renderAll();
  }
}

async function openBookAtChapter(bookId, chapterId = null, peek = false) {
  const detail = await api.getBook(bookId);
  state.readerBookDetail = detail;
  const chapters = detail.chapters || [];
  let targetId = chapterId;
  if (!targetId) {
    const recentEntry = state.recentBooks.find((r) => r.book_id === bookId);
    if (recentEntry?.last_read_at && recentEntry?.last_chapter_id && chapters.some((c) => c.id === recentEntry.last_chapter_id)) {
      targetId = recentEntry.last_chapter_id;
    } else {
      const cur = detail.book.current_chapter || 0;
      const found = (cur > 0 ? chapters.find((c) => c.chapter_number === cur) : null) || chapters[0];
      targetId = found?.id || null;
    }
  }
  if (targetId) {
    const chRes = await api.getChapter(bookId, targetId, peek);
    state.readerChapterData = chRes.chapter;
  } else {
    state.readerChapterData = null;
  }
  setView("reader");
  await refreshLibraryData();
  renderAll();
}

async function openBookmarkModalFor(bookId) {
  const detail = await api.getBook(bookId);
  activeBookmarkBookId = bookId;
  const book = detail.book;
  const chaps = detail.chapters || [];
  const maxC = book.chapter_count || chaps.length;

  $("bmBookTitle").textContent = `${book.title} by ${book.author}`;
  $("bmSlider").max = String(maxC);
  $("bmSlider").value = String(book.current_chapter);
  $("bmShieldToggle").checked = Boolean(book.spoiler_shield_enabled);

  const syncLabels = (val, shieldOn) => {
    if (!shieldOn) $("bmStageLabel").textContent = "All chapters unlocked (Shield OFF)";
    else if (val === 0) $("bmStageLabel").textContent = "Chapter 0 (Not started)";
    else {
      const ch = chaps.find((c) => c.chapter_number === val);
      $("bmStageLabel").textContent = ch ? `Ch. ${val}: ${ch.title}` : `Chapter ${val}`;
    }
    const unlocked = chaps.filter((c) => !shieldOn || c.chapter_number <= val);
    $("bmSummaryBox").textContent = unlocked.length
      ? unlocked[unlocked.length - 1].summary
      : "No chapters unlocked yet.";
  };
  syncLabels(book.current_chapter, book.spoiler_shield_enabled);

  $("bmSlider").oninput = (e) => syncLabels(Number(e.target.value), $("bmShieldToggle").checked);
  const persist = async () => {
    await api.updateProgress(activeBookmarkBookId, Number($("bmSlider").value), $("bmShieldToggle").checked);
    await refreshLibraryData();
    if (state.readerChapterData?.book_id === activeBookmarkBookId) {
      await openBookAtChapter(activeBookmarkBookId, state.readerChapterData.id, false);
    } else {
      renderAll();
    }
  };
  $("bmSlider").onchange = persist;
  $("bmShieldToggle").onchange = () => {
    syncLabels(Number($("bmSlider").value), $("bmShieldToggle").checked);
    persist();
  };

  $("bookmarkModal").showModal();
}

const handlers = {
  async onOpenBookLastRead(recentItem) {
    state.highlightSpan = null;
    await openBookAtChapter(recentItem.book_id, recentItem.last_chapter_id, false);
  },

  async onOpenBook(bookId) {
    state.highlightSpan = null;
    await openBookAtChapter(bookId, null, false);
  },

  async onOpenChapter(bookId, chapterId, peek = false) {
    state.highlightSpan = null;
    await openBookAtChapter(bookId, chapterId, peek);
  },

  async onJumpHit(hit) {
    $("quickSearchModal").close();
    state.highlightSpan = {
      chapterId: hit.chapter_id,
      start: hit.char_start,
      end: hit.char_end,
    };
    await openBookAtChapter(hit.book_id, hit.chapter_id, false);
  },

  async onScopeBookAndChat(bookId) {
    state.scopeBookId = bookId;
    state.scopeChapterId = "";
    state.scopedBookDetail = await api.getBook(bookId);
    state.activeConversationId = null;
    state.messages = [];
    setView("chat");
    renderAll();
    $("composerInput").focus();
  },

  async onOpenConversation(convId) {
    const res = await api.getConversation(convId);
    state.activeConversationId = res.conversation.id;
    state.messages = res.messages || [];
    state.scopeBookId = res.conversation.book_id || "";
    state.scopeChapterId = res.conversation.chapter_id || "";
    state.scopedBookDetail = state.scopeBookId ? await api.getBook(state.scopeBookId) : null;
    setView("chat");
    renderAll();
  },

  async onDeleteConversation(convId) {
    await api.deleteConversation(convId);
    if (state.activeConversationId === convId) {
      state.activeConversationId = null;
      state.messages = [];
    }
    await refreshLibraryData();
    renderAll();
  },

  onStarterPrompt(text) {
    sendChatMessage(text);
  },

  onFilterGenre(genre) {
    state.libraryGenre = genre;
    renderLibraryView(handlers);
  },

  onOpenBookmarkModal(bookId) {
    openBookmarkModalFor(bookId);
  },

  async onDeleteBook(bookId, title) {
    if (!confirm(`Delete "${title}" from the library?`)) return;
    await api.deleteBook(bookId);
    if (state.scopeBookId === bookId) {
      state.scopeBookId = "";
      state.scopeChapterId = "";
      state.scopedBookDetail = null;
    }
    await refreshLibraryData();
    renderAll();
  },

  async onSetBookmark(bookId, chapterNumber) {
    await api.updateProgress(bookId, chapterNumber, true);
    await openBookAtChapter(bookId, state.readerChapterData?.id || null, false);
  },

  async onDeleteChapterImage(bookId, chapterId, imageId) {
    if (!confirm("Remove this picture from the chapter?")) return;
    await api.deleteChapterImage(bookId, chapterId, imageId);
    await refreshLibraryData();
    await openBookAtChapter(bookId, chapterId, false);
  },

  async onQuickOpenBook(bookId) {
    $("quickSearchModal").close();
    await handlers.onOpenBook(bookId);
  },

  async onQuickOpenChapter(bookId, chapterId) {
    $("quickSearchModal").close();
    await handlers.onOpenChapter(bookId, chapterId, false);
  },

  async onQuickOpenHit(hit) {
    await handlers.onJumpHit(hit);
  },
};

function renderAll() {
  renderHeaderAndAccount();
  renderSidebar(handlers);
  renderViewVisibility();
  renderComposerControls();
  renderChatView(handlers);
  renderLibraryView(handlers);
  renderReaderView(handlers);
}

function addManualChapterRow(num) {
  const item = el("div", "manual-chap-item");
  const t = el("input");
  t.type = "text";
  t.placeholder = `Chapter ${num} Title`;
  t.required = true;
  t.dataset.role = "chap-title";

  const body = el("textarea");
  body.rows = 3;
  body.placeholder = "Chapter text…";
  body.required = true;
  body.dataset.role = "chap-body";

  item.append(t, body);
  $("manualChapsWrap").append(item);
}

function openAddBookModal() {
  $("uploadErr").textContent = "";
  $("manualBookErr").textContent = "";
  $("gutenbergErr").textContent = "";
  $("uploadBookForm").reset();
  $("manualBookForm").reset();
  $("gutenbergForm").reset();
  $("manualChapsWrap").replaceChildren();
  addManualChapterRow(1);
  $("addBookModal").showModal();
}

function bindEvents() {
  // Auth Gate
  const setGateMode = (m) => {
    gateMode = m;
    $("gateLoginTab").classList.toggle("active", m === "login");
    $("gateRegisterTab").classList.toggle("active", m === "register");
    $("gateNameRow").hidden = m !== "register";
    $("gateSubmitBtn").textContent = m === "login" ? "Log in" : "Create account";
    $("gateErr").textContent = "";
  };
  $("gateLoginTab").onclick = () => setGateMode("login");
  $("gateRegisterTab").onclick = () => setGateMode("register");

  $("gateAuthForm").onsubmit = async (e) => {
    e.preventDefault();
    $("gateErr").textContent = "";
    try {
      const res =
        gateMode === "register"
          ? await api.register($("gateName").value, $("gateEmail").value, $("gatePassword").value)
          : await api.login($("gateEmail").value, $("gatePassword").value);
      setToken(res.token);
      await enterAppWithUser(res.user);
    } catch (err) {
      $("gateErr").textContent = err.message;
    }
  };

  $("gateGuestBtn").onclick = async () => {
    $("gateErr").textContent = "";
    const guest = await api.guest();
    setToken(guest.token);
    await enterAppWithUser(guest.user);
  };

  // Sidebar toggles & navigation
  const toggleSidebar = () => $("appShell").classList.toggle("sidebar-collapsed");
  $("collapseSidebarBtn").onclick = toggleSidebar;
  $("expandSidebarBtn").onclick = toggleSidebar;

  const goNewChat = () => {
    state.activeConversationId = null;
    state.messages = [];
    setView("chat");
    renderAll();
    $("composerInput").focus();
  };
  $("navNewChat").onclick = goNewChat;
  $("brandHomeBtn").onclick = goNewChat;
  $("navLibrary").onclick = () => {
    setView("library");
    renderLibraryView(handlers);
  };
  $("navAddBook").onclick = openAddBookModal;
  $("libAddBookBtn").onclick = openAddBookModal;
  $("composerPlusBtn").onclick = openAddBookModal;

  // Bottom sidebar actions: Theme, Settings, Account
  $("themeToggleBtn").onclick = () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("fog_theme", state.theme);
    renderHeaderAndAccount();
  };

  $("openSettingsBtn").onclick = async () => {
    await refreshProviders();
    $("settingsModal").showModal();
  };
  $("modelPillBtn").onclick = async () => {
    await refreshProviders();
    $("settingsModal").showModal();
  };

  $("accountProfileBtn").onclick = () => {
    $("accountWhoLabel").textContent = state.user?.email
      ? `${state.user.name} (${state.user.email})`
      : state.user?.name || "Guest Reader";
    $("accountRoleNote").textContent = state.user?.is_guest
      ? "You are browsing as a Guest Reader. Sign out to log in or create a permanent account."
      : "Your chats and reading bookmarks are saved to your account.";
    $("accountModal").showModal();
  };

  $("switchAccountBtn").onclick = async () => {
    try {
      await api.logout();
    } catch {}
    setToken("");
    $("accountModal").close();
    showAuthGate();
  };

  // Composer controls
  $("composerInput").addEventListener("input", autoResizeComposer);
  $("composerInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!state.isStreaming) sendChatMessage($("composerInput").value);
    }
  });

  $("composerForm").onsubmit = (e) => {
    e.preventDefault();
    if (state.isStreaming) {
      streamAbort?.abort();
      return;
    }
    sendChatMessage($("composerInput").value);
  };

  $("scopeBookSelect").onchange = async (e) => {
    state.scopeBookId = e.target.value;
    state.scopeChapterId = "";
    state.scopedBookDetail = state.scopeBookId ? await api.getBook(state.scopeBookId) : null;
    renderComposerControls();
    renderChatView(handlers);
  };

  $("scopeChapterSelect").onchange = (e) => {
    state.scopeChapterId = e.target.value;
  };

  $("spoilerPillBtn").onclick = () => {
    if (state.scopeBookId) openBookmarkModalFor(state.scopeBookId);
  };

  $("langPillBtn").onclick = () => {
    state.language = state.language === "English" ? "Khmer" : "English";
    localStorage.setItem("fog_language", state.language);
    renderHeaderAndAccount();
  };

  $("retrievalModeSelect").onchange = (e) => {
    state.retrievalMode = e.target.value;
    localStorage.setItem("fog_retrieval_mode", state.retrievalMode);
  };

  $("shelfSeeAllBtn").onclick = () => {
    setView("library");
    renderLibraryView(handlers);
  };
  $("librarySortSelect").onchange = (e) => {
    state.librarySort = e.target.value;
    renderLibraryView(handlers);
  };

  // Library search
  $("librarySearchInput").oninput = (e) => {
    state.librarySearch = e.target.value;
    renderLibraryView(handlers);
  };

  // Reader controls
  $("readerBackBtn").onclick = () => setView("chat");
  $("readerToLibraryBtn").onclick = () => setView("library");
  $("readerChapterSelect").onchange = (e) => {
    if (state.readerChapterData && e.target.value) {
      handlers.onOpenChapter(state.readerChapterData.book_id, e.target.value, false);
    }
  };
  $("readerAskChapBtn").onclick = async () => {
    if (!state.readerChapterData) return;
    state.scopeBookId = state.readerChapterData.book_id;
    state.scopeChapterId = state.readerChapterData.id;
    state.scopedBookDetail = await api.getBook(state.scopeBookId);
    state.activeConversationId = null;
    state.messages = [];
    setView("chat");
    renderAll();
    $("composerInput").focus();
  };
  $("readerGlossaryBtn").onclick = () => {
    if (!state.readerBookDetail) return;
    const book = state.readerBookDetail.book;
    $("glossaryTitle").textContent = `${book.title} — Glossary & Characters`;
    const body = $("glossaryBody");
    body.replaceChildren();
    const cat = state.readerBookDetail.catalog || [];
    if (!cat.length) {
      body.append(el("p", "muted", "No glossary entries for this book."));
    } else {
      for (const item of cat) {
        const card = el("div", "glossary-card");
        card.append(
          el("span", "chap-tag", `${item.code} · ${item.entry_type} · Ch. ${item.unlock_chapter}`),
          el("strong", null, item.unlocked ? item.title : "Locked (Spoiler Shield)"),
          el("p", "muted small", item.unlocked ? item.description : `Unlocks at Chapter ${item.unlock_chapter}`)
        );
        body.append(card);
      }
    }
    $("glossaryModal").showModal();
  };
  $("readerAddChapBtn").onclick = () => {
    if (!state.readerChapterData) return;
    $("addChapErr").textContent = "";
    $("addChapterForm").reset();
    $("addChapterModal").showModal();
  };
  $("readerAddImgBtn").onclick = () => {
    if (!state.readerChapterData) return;
    $("addImgErr").textContent = "";
    $("addImageForm").reset();
    $("addImageModal").showModal();
  };
  $("addImageForm").onsubmit = async (e) => {
    e.preventDefault();
    if (!state.readerChapterData) return;
    const file = $("newImgFile").files?.[0];
    if (!file) return;
    const bookId = state.readerChapterData.book_id;
    const chapterId = state.readerChapterData.id;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("caption", $("newImgCaption").value.trim());
    fd.append("placement_ratio", $("newImgPlacement").value || "1.0");
    $("addImgSubmitBtn").disabled = true;
    $("addImgErr").textContent = "";
    try {
      await api.uploadChapterImage(bookId, chapterId, fd);
      $("addImageModal").close();
      await refreshLibraryData();
      await openBookAtChapter(bookId, chapterId, false);
    } catch (err) {
      $("addImgErr").textContent = err.message;
    } finally {
      $("addImgSubmitBtn").disabled = false;
    }
  };
  $("imageLightboxModal").addEventListener("click", (e) => {
    if (e.target === $("imageLightboxModal")) $("imageLightboxModal").close();
  });
  $("fontDecBtn").onclick = () => {
    state.readerFontSize = Math.max(14, state.readerFontSize - 1);
    localStorage.setItem("fog_reader_size", String(state.readerFontSize));
    renderReaderView(handlers);
  };
  $("fontIncBtn").onclick = () => {
    state.readerFontSize = Math.min(24, state.readerFontSize + 1);
    localStorage.setItem("fog_reader_size", String(state.readerFontSize));
    renderReaderView(handlers);
  };

  // Quick search modal (Ctrl+K)
  const openQuick = () => {
    $("quickSearchModal").showModal();
    $("quickSearchInput").focus();
  };
  $("openQuickSearchBtn").onclick = openQuick;
  $("topQuickSearchBtn").onclick = openQuick;
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (!$("appShell").hidden) openQuick();
    }
  });
  $("quickSearchInput").oninput = (e) => {
    const q = e.target.value.trim();
    clearTimeout(quickSearchTimer);
    if (q.length < 2) {
      $("quickSearchResults").replaceChildren(el("p", "muted", "Type at least 2 characters to search."));
      return;
    }
    quickSearchTimer = setTimeout(async () => {
      try {
        const res = await api.search({ q, mode: state.retrievalMode, limit: 6 });
        renderQuickSearchModal(res, handlers);
      } catch (err) {
        $("quickSearchResults").replaceChildren(el("p", "err", err.message));
      }
    }, 200);
  };

  // Close buttons for dialogs
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.onclick = () => $(btn.dataset.close).close();
  });

  // Add Book modal tabs & forms
  const setAddBookTab = (tab) => {
    $("tabUploadMode").classList.toggle("active", tab === "upload");
    $("tabManualMode").classList.toggle("active", tab === "manual");
    $("tabGutenbergMode").classList.toggle("active", tab === "gutenberg");
    $("uploadBookForm").hidden = tab !== "upload";
    $("manualBookForm").hidden = tab !== "manual";
    $("gutenbergForm").hidden = tab !== "gutenberg";
  };
  $("tabUploadMode").onclick = () => setAddBookTab("upload");
  $("tabManualMode").onclick = () => setAddBookTab("manual");
  $("tabGutenbergMode").onclick = () => setAddBookTab("gutenberg");
  $("addManualChapBtn").onclick = () => addManualChapterRow($("manualChapsWrap").children.length + 1);

  $("uploadBookForm").onsubmit = async (e) => {
    e.preventDefault();
    const file = $("uploadFileInput").files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", $("uploadTitleInput").value.trim());
    fd.append("author", $("uploadAuthorInput").value.trim() || "Uploaded Author");
    fd.append("genre", $("uploadGenreInput").value.trim() || "Uploaded Book");
    fd.append("description", $("uploadDescInput").value.trim());
    $("uploadSubmitBtn").disabled = true;
    $("uploadErr").textContent = "";
    try {
      const created = await api.uploadBook(fd);
      $("addBookModal").close();
      await refreshLibraryData();
      await openBookAtChapter(created.book_id, null, false);
    } catch (err) {
      $("uploadErr").textContent = err.message;
    } finally {
      $("uploadSubmitBtn").disabled = false;
    }
  };

  $("manualBookForm").onsubmit = async (e) => {
    e.preventDefault();
    const cards = [...$("manualChapsWrap").children];
    const chapters = cards
      .map((card, i) => ({
        chapter_number: i + 1,
        title: card.querySelector('[data-role="chap-title"]').value.trim(),
        content: card.querySelector('[data-role="chap-body"]').value.trim(),
      }))
      .filter((c) => c.title && c.content);
    if (!chapters.length) {
      $("manualBookErr").textContent = "Add at least one chapter.";
      return;
    }
    $("manualBookSubmitBtn").disabled = true;
    $("manualBookErr").textContent = "";
    try {
      const created = await api.createBook({
        title: $("manualTitle").value.trim(),
        author: $("manualAuthor").value.trim() || "Unknown Author",
        genre: $("manualGenre").value.trim() || "Personal Library",
        cover_accent: $("manualAccent").value,
        description: $("manualDesc").value.trim(),
        chapters,
      });
      $("addBookModal").close();
      await refreshLibraryData();
      await openBookAtChapter(created.book_id, null, false);
    } catch (err) {
      $("manualBookErr").textContent = err.message;
    } finally {
      $("manualBookSubmitBtn").disabled = false;
    }
  };

  $("gutenbergForm").onsubmit = async (e) => {
    e.preventDefault();
    const gid = Number($("gutenbergIdInput").value);
    if (!gid) return;
    $("gutenbergSubmitBtn").disabled = true;
    $("gutenbergErr").textContent = "";
    try {
      const created = await api.importGutenberg({
        gutenberg_id: gid,
        title: $("gutenbergTitleInput").value.trim(),
        author: $("gutenbergAuthorInput").value.trim() || "Project Gutenberg Author",
        genre: $("gutenbergGenreInput").value.trim() || "Classic Literature",
      });
      $("addBookModal").close();
      await refreshLibraryData();
      await openBookAtChapter(created.book_id, null, false);
    } catch (err) {
      $("gutenbergErr").textContent = err.message;
    } finally {
      $("gutenbergSubmitBtn").disabled = false;
    }
  };

  // Add Chapter modal
  $("addChapterForm").onsubmit = async (e) => {
    e.preventDefault();
    if (!state.readerChapterData) return;
    const bookId = state.readerChapterData.book_id;
    const numVal = $("newChapNum").value.trim();
    $("addChapErr").textContent = "";
    try {
      const res = await api.addChapter(bookId, {
        chapter_number: numVal ? Number(numVal) : null,
        title: $("newChapTitle").value.trim(),
        summary: $("newChapSummary").value.trim(),
        content: $("newChapContent").value.trim(),
      });
      $("addChapterModal").close();
      await refreshLibraryData();
      await openBookAtChapter(bookId, res.chapter_id, false);
    } catch (err) {
      $("addChapErr").textContent = err.message;
    }
  };

  // Settings modal
  $("topKSlider").oninput = (e) => {
    $("topKVal").textContent = e.target.value;
  };
  $("refreshModelsBtn").onclick = () => {
    state.settings.ollamaBaseUrl = $("ollamaUrlInput").value.trim() || "http://127.0.0.1:11434";
    refreshProviders();
  };
  $("settingsForm").onsubmit = (e) => {
    e.preventDefault();
    state.settings.provider = $("providerSelect").value;
    state.settings.ollamaBaseUrl = $("ollamaUrlInput").value.trim() || "http://127.0.0.1:11434";
    state.settings.ollamaModel = $("ollamaModelSelect").value;
    state.settings.geminiApiKey = $("geminiKeyInput").value.trim();
    state.settings.openaiApiKey = $("openaiKeyInput").value.trim();
    state.settings.topK = Number($("topKSlider").value) || 6;
    saveSettings();
    renderHeaderAndAccount();
    $("settingsModal").close();
  };
}

async function init() {
  document.documentElement.setAttribute("data-theme", state.theme);
  bindEvents();
  if (getToken()) {
    try {
      const me = await api.me();
      await enterAppWithUser(me.user);
      return;
    } catch {
      setToken("");
    }
  }
  showAuthGate();
}

init();
