/** Application controller for The Fog Library. */

import { api, getToken, setToken } from "./api.js";
import {
  initFestiveEngine,
  setFestiveEnabled,
  triggerNewYearCelebration,
} from "./festive.js";
import {
  $,
  el,
  forceRefreshStarters,
  renderBenchmarkTable,
  renderChatView,
  renderComposerControls,
  renderHeaderAndAccount,
  renderLibraryView,
  renderNotesList,
  renderQuickSearchModal,
  renderReaderView,
  renderRecapModal,
  renderSidebar,
  renderViewVisibility,
} from "./render.js";
import { saveSettings, state } from "./state.js";

let streamAbort = null;
let gateMode = "login";
let quickSearchTimer = null;
let activeBookmarkBookId = null;
let activeNotesTab = "chapter";
let selectedNoteColor = "amber";
let pendingSelection = null;
let toastTimer = null;

function showToast(message) {
  const banner = $("toastBanner");
  if (!banner) return;
  banner.textContent = message;
  banner.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    banner.hidden = true;
  }, 2200);
}

// Browser read-aloud TTS state
let ttsQueue = [];
let ttsIndex = 0;
let ttsActive = false;
let ttsPaused = false;
let ttsNodes = [];

function stopTts() {
  ttsActive = false;
  ttsPaused = false;
  ttsQueue = [];
  ttsIndex = 0;
  for (const n of ttsNodes) n.classList.remove("tts-speaking");
  ttsNodes = [];
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try { window.speechSynthesis.cancel(); } catch {}
  }
  const bar = $("readerTtsBar");
  const btn = $("readerTtsBtn");
  if (bar) bar.hidden = true;
  if (btn) btn.textContent = "Listen";
}

function speakNextTts() {
  if (!ttsActive || ttsPaused) return;
  for (const n of ttsNodes) n.classList.remove("tts-speaking");
  if (ttsIndex >= ttsQueue.length) {
    stopTts();
    return;
  }
  const item = ttsQueue[ttsIndex];
  if (item.node) {
    item.node.classList.add("tts-speaking");
    item.node.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  const utter = new SpeechSynthesisUtterance(item.text);
  utter.rate = Number($("ttsRateSelect")?.value) || 1.0;
  utter.onend = () => {
    if (!ttsActive || ttsPaused) return;
    ttsIndex += 1;
    speakNextTts();
  };
  utter.onerror = () => {
    stopTts();
  };
  window.speechSynthesis.speak(utter);
}

function startTts() {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    alert("Read-aloud is not supported in this browser.");
    return;
  }
  stopTts();
  const paras = [...document.querySelectorAll("#readerContentWrap .reader-prose p")];
  const queue = paras
    .map((p) => ({ node: p, text: (p.textContent || "").trim() }))
    .filter((item) => item.text.length > 0);
  if (!queue.length) return;
  ttsQueue = queue;
  ttsNodes = queue.map((i) => i.node);
  ttsIndex = 0;
  ttsActive = true;
  ttsPaused = false;
  $("readerTtsBar").hidden = false;
  $("ttsPlayPauseBtn").textContent = "⏸";
  $("readerTtsBtn").textContent = "Listening";
  speakNextTts();
}

function syncTypoControls() {
  const sz = $("typoSizeVal");
  if (sz) sz.textContent = `${state.readerFontSize}px`;
  $("typoSansBtn")?.classList.toggle("active", state.readerFontFamily !== "serif");
  $("typoSerifBtn")?.classList.toggle("active", state.readerFontFamily === "serif");
  $("typoLineCompact")?.classList.toggle("active", state.readerLineHeight === "compact");
  $("typoLineCozy")?.classList.toggle("active", state.readerLineHeight === "cozy");
  $("typoLineAiry")?.classList.toggle("active", state.readerLineHeight === "airy");
}

function hideSelectionPopover() {
  const pop = $("selectionPopover");
  if (pop) pop.hidden = true;
}

function setView(viewName) {
  if (viewName !== "reader") {
    stopTts();
    hideSelectionPopover();
  }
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

async function loadNotesForReader() {
  if (!state.readerChapterData || !state.user) {
    state.readerNotes = [];
    state.readerBookNotes = [];
    return;
  }
  try {
    const [chNotes, bkNotes] = await Promise.all([
      api.listNotes({ chapterId: state.readerChapterData.id }),
      api.listNotes({ bookId: state.readerChapterData.book_id }),
    ]);
    state.readerNotes = chNotes.notes || [];
    state.readerBookNotes = bkNotes.notes || [];
  } catch {
    state.readerNotes = [];
    state.readerBookNotes = [];
  }
}

async function openBookAtChapter(bookId, chapterId = null, peek = false) {
  stopTts();
  hideSelectionPopover();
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
  await Promise.all([refreshLibraryData(), loadNotesForReader()]);
  renderAll();
}

async function openNotesModalFor(prefill = null) {
  if (!state.readerChapterData) return;
  $("noteErr").textContent = "";
  $("notesModalTitle").textContent = `${state.readerChapterData.book_title} — Highlights & Notes`;
  if (prefill) {
    $("noteQuoteInput").value = prefill.quote || "";
    $("noteTextInput").value = "";
    $("noteStartInput").value = String(prefill.start || 0);
    $("noteEndInput").value = String(prefill.end || 0);
  } else {
    $("noteQuoteInput").value = "";
    $("noteTextInput").value = "";
    $("noteStartInput").value = "0";
    $("noteEndInput").value = "0";
  }
  await loadNotesForReader();
  renderNotesList(activeNotesTab === "book" ? state.readerBookNotes : state.readerNotes, handlers);
  if (!$("notesModal").open) $("notesModal").showModal();
}

async function loadAndShowRecap() {
  if (!state.readerChapterData) return;
  const bookId = state.readerChapterData.book_id;
  $("recapTitle").textContent = `Previously in ${state.readerChapterData.book_title}`;
  $("recapScopeLine").textContent = "Generating spoiler-safe recap…";
  $("recapBody").replaceChildren(el("p", "muted", "Reading unlocked chapters up to your bookmark…"));
  if (!$("recapModal").open) $("recapModal").showModal();
  try {
    const data = await api.getBookRecap(bookId, {
      language: state.language,
      provider: state.settings.provider,
      ollama_base_url: state.settings.ollamaBaseUrl,
      ollama_model: state.settings.ollamaModel || null,
      gemini_api_key: state.settings.geminiApiKey || null,
      openai_api_key: state.settings.openaiApiKey || null,
    });
    renderRecapModal(data);
  } catch (err) {
    $("recapBody").replaceChildren(el("p", "err", err.message));
  }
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
      citation: hit.citation || "",
      snippet: hit.excerpt || hit.content || "",
    };
    await openBookAtChapter(hit.book_id, hit.chapter_id, false);
  },

  onClearHighlight() {
    state.highlightSpan = null;
    renderReaderView(handlers);
  },

  onOpenNote() {
    openNotesModalFor(null);
  },

  async onJumpNote(note) {
    $("notesModal").close();
    state.highlightSpan = {
      chapterId: note.chapter_id,
      start: note.char_start || 0,
      end: note.char_end || 0,
      citation: "Note",
      snippet: note.quote || "",
    };
    await openBookAtChapter(note.book_id, note.chapter_id, false);
  },

  async onDeleteNote(noteId) {
    await api.deleteNote(noteId);
    await loadNotesForReader();
    renderNotesList(activeNotesTab === "book" ? state.readerBookNotes : state.readerNotes, handlers);
    renderReaderView(handlers);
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

  // Bottom sidebar actions: Holiday, Backdrop, Theme, Settings, Account
  $("festiveToggleBtn").onclick = () => {
    state.festive = !state.festive;
    localStorage.setItem("fog_festive", state.festive ? "on" : "off");
    setFestiveEnabled(state.festive);
    showToast(state.festive ? "Holiday Theme: ON" : "Holiday Theme: OFF");
  };

  $("holidayPill").onclick = () => {
    triggerNewYearCelebration();
    showToast(`Happy Holidays & New Year ${new Date().getFullYear() + 1}!`);
  };

  const BG_CYCLE = [
    ["art", "Backdrop: Fog Art"],
    ["mist", "Backdrop: Ambient Mist"],
    ["minimal", "Backdrop: Minimal"],
  ];
  $("bgToggleBtn").onclick = () => {
    const idx = BG_CYCLE.findIndex(([k]) => k === state.bgStyle);
    const [nextKey, label] = BG_CYCLE[(idx + 1) % BG_CYCLE.length];
    state.bgStyle = nextKey;
    localStorage.setItem("fog_bg_style", nextKey);
    renderHeaderAndAccount();
    showToast(label);
  };

  $("themeToggleBtn").onclick = () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("fog_theme", state.theme);
    renderHeaderAndAccount();
    showToast(state.theme === "dark" ? "Theme: Dark" : "Theme: Light");
  };

  $("shufflePromptsBtn").onclick = () => {
    forceRefreshStarters();
    renderChatView(handlers);
  };

  // Global drag-and-drop book upload
  let dragDepth = 0;
  const overlay = $("dropOverlay");
  const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  window.addEventListener("dragenter", (e) => {
    if ($("appShell").hidden || !hasFiles(e)) return;
    e.preventDefault();
    dragDepth += 1;
    overlay.hidden = false;
  });
  window.addEventListener("dragover", (e) => {
    if ($("appShell").hidden || !hasFiles(e)) return;
    e.preventDefault();
  });
  window.addEventListener("dragleave", () => {
    if (dragDepth <= 0) return;
    dragDepth -= 1;
    if (dragDepth === 0) overlay.hidden = true;
  });
  window.addEventListener("drop", (e) => {
    if ($("appShell").hidden || !hasFiles(e)) return;
    e.preventDefault();
    dragDepth = 0;
    overlay.hidden = true;
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (!/\.(pdf|epub|txt|md|markdown)$/i.test(file.name)) {
      showToast("Drop a .pdf, .epub, .txt, or .md file");
      return;
    }
    openAddBookModal();
    setAddBookTab("upload");
    try {
      const dt = new DataTransfer();
      dt.items.add(file);
      $("uploadFileInput").files = dt.files;
      showToast(`Ready to upload ${file.name}`);
    } catch {
      showToast("Select the file in the Upload box");
    }
  });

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
    syncTypoControls();
    renderReaderView(handlers);
  };
  $("fontIncBtn").onclick = () => {
    state.readerFontSize = Math.min(24, state.readerFontSize + 1);
    localStorage.setItem("fog_reader_size", String(state.readerFontSize));
    syncTypoControls();
    renderReaderView(handlers);
  };

  // Typography popover (Aa)
  $("readerTypoBtn").onclick = (e) => {
    e.stopPropagation();
    const pop = $("readerTypoPopover");
    syncTypoControls();
    pop.hidden = !pop.hidden;
  };
  document.addEventListener("click", (e) => {
    const pop = $("readerTypoPopover");
    if (pop && !pop.hidden && !e.target.closest(".reader-typo-wrap")) pop.hidden = true;
    const selPop = $("selectionPopover");
    if (selPop && !selPop.hidden && !e.target.closest("#selectionPopover")) {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed) hideSelectionPopover();
    }
  });
  const setFontFam = (fam) => {
    state.readerFontFamily = fam;
    localStorage.setItem("fog_reader_font", fam);
    syncTypoControls();
    renderReaderView(handlers);
  };
  $("typoSansBtn").onclick = () => setFontFam("sans");
  $("typoSerifBtn").onclick = () => setFontFam("serif");
  const setLineH = (lh) => {
    state.readerLineHeight = lh;
    localStorage.setItem("fog_reader_lh", lh);
    syncTypoControls();
    renderReaderView(handlers);
  };
  $("typoLineCompact").onclick = () => setLineH("compact");
  $("typoLineCozy").onclick = () => setLineH("cozy");
  $("typoLineAiry").onclick = () => setLineH("airy");

  // Read-aloud TTS
  $("readerTtsBtn").onclick = () => {
    if (ttsActive) stopTts();
    else startTts();
  };
  $("ttsPlayPauseBtn").onclick = () => {
    if (!ttsActive) return;
    if (ttsPaused) {
      ttsPaused = false;
      $("ttsPlayPauseBtn").textContent = "⏸";
      try { window.speechSynthesis.resume(); } catch {}
    } else {
      ttsPaused = true;
      $("ttsPlayPauseBtn").textContent = "▶";
      try { window.speechSynthesis.pause(); } catch {}
    }
  };
  $("ttsStopBtn").onclick = stopTts;
  $("ttsRateSelect").onchange = () => {
    if (ttsActive && !ttsPaused) {
      try { window.speechSynthesis.cancel(); } catch {}
      speakNextTts();
    }
  };

  // Spoiler-safe Recap
  $("readerRecapBtn").onclick = loadAndShowRecap;
  $("recapRegenBtn").onclick = loadAndShowRecap;

  // Highlights & Notes modal
  $("readerNotesBtn").onclick = () => openNotesModalFor(null);
  $("notesTabChapter").onclick = () => {
    activeNotesTab = "chapter";
    $("notesTabChapter").classList.add("active");
    $("notesTabBook").classList.remove("active");
    renderNotesList(state.readerNotes, handlers);
  };
  $("notesTabBook").onclick = () => {
    activeNotesTab = "book";
    $("notesTabBook").classList.add("active");
    $("notesTabChapter").classList.remove("active");
    renderNotesList(state.readerBookNotes, handlers);
  };
  document.querySelectorAll("[data-note-color]").forEach((btn) => {
    btn.onclick = () => {
      selectedNoteColor = btn.dataset.noteColor || "amber";
      document.querySelectorAll("[data-note-color]").forEach((b) => b.classList.toggle("active", b === btn));
    };
  });
  $("addNoteForm").onsubmit = async (e) => {
    e.preventDefault();
    if (!state.readerChapterData) return;
    const quote = $("noteQuoteInput").value.trim();
    const note = $("noteTextInput").value.trim();
    if (!quote && !note) {
      $("noteErr").textContent = "Enter a highlighted quote or a note.";
      return;
    }
    $("saveNoteBtn").disabled = true;
    $("noteErr").textContent = "";
    try {
      await api.createNote(state.readerChapterData.book_id, state.readerChapterData.id, {
        quote,
        note,
        char_start: Number($("noteStartInput").value) || 0,
        char_end: Number($("noteEndInput").value) || 0,
        color: selectedNoteColor,
      });
      $("noteQuoteInput").value = "";
      $("noteTextInput").value = "";
      $("noteStartInput").value = "0";
      $("noteEndInput").value = "0";
      await loadNotesForReader();
      renderNotesList(activeNotesTab === "book" ? state.readerBookNotes : state.readerNotes, handlers);
      renderReaderView(handlers);
    } catch (err) {
      $("noteErr").textContent = err.message;
    } finally {
      $("saveNoteBtn").disabled = false;
    }
  };

  // Floating selection highlight popover inside Reader
  $("readerContentWrap").addEventListener("mouseup", () => {
    if (!state.readerChapterData || state.readerChapterData.locked) {
      hideSelectionPopover();
      return;
    }
    const sel = window.getSelection();
    const text = sel ? sel.toString().trim() : "";
    if (!sel || sel.isCollapsed || text.length < 3) {
      hideSelectionPopover();
      return;
    }
    const range = sel.getRangeAt(0);
    const proseEl = range.commonAncestorContainer.nodeType === 1
      ? range.commonAncestorContainer.closest(".reader-prose")
      : range.commonAncestorContainer.parentElement?.closest(".reader-prose");
    if (!proseEl) {
      hideSelectionPopover();
      return;
    }
    const raw = state.readerChapterData.content || "";
    const pos = raw.indexOf(text.slice(0, 80));
    pendingSelection = {
      quote: text.slice(0, 1500),
      start: pos >= 0 ? pos : 0,
      end: pos >= 0 ? Math.min(raw.length, pos + text.length) : 0,
    };
    const rect = range.getBoundingClientRect();
    const pop = $("selectionPopover");
    pop.style.left = `${Math.max(12, Math.min(window.innerWidth - 200, rect.left + rect.width / 2 - 80))}px`;
    pop.style.top = `${Math.max(12, rect.top - 48)}px`;
    pop.hidden = false;
  });
  document.querySelectorAll("[data-hl-color]").forEach((btn) => {
    btn.onclick = async () => {
      if (!pendingSelection || !state.readerChapterData) return;
      const color = btn.dataset.hlColor || "amber";
      hideSelectionPopover();
      try {
        await api.createNote(state.readerChapterData.book_id, state.readerChapterData.id, {
          quote: pendingSelection.quote,
          note: "",
          char_start: pendingSelection.start,
          char_end: pendingSelection.end,
          color,
        });
        window.getSelection()?.removeAllRanges();
        pendingSelection = null;
        await loadNotesForReader();
        renderReaderView(handlers);
        showToast("Passage highlighted");
      } catch (err) {
        alert(err.message);
      }
    };
  });
  $("selAddNoteBtn").onclick = () => {
    const snap = pendingSelection;
    hideSelectionPopover();
    window.getSelection()?.removeAllRanges();
    pendingSelection = null;
    openNotesModalFor(snap);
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
    const progWrap = $("uploadProgressWrap");
    const progMsg = $("uploadProgressMsg");
    const progPct = $("uploadProgressPct");
    const progBar = $("uploadProgressBar");
    $("uploadSubmitBtn").disabled = true;
    $("uploadErr").textContent = "";
    progWrap.hidden = false;
    progMsg.textContent = "Uploading file…";
    progPct.textContent = "2%";
    progBar.style.width = "2%";
    try {
      const { job_id } = await api.startUploadJob(fd);
      let doneResult = null;
      let jobErr = "";
      await api.streamJob(job_id, {
        onProgress: (job) => {
          const pct = Math.round(job.percent || 0);
          progMsg.textContent = job.message || "Processing…";
          progPct.textContent = `${pct}%`;
          progBar.style.width = `${pct}%`;
        },
        onError: (job) => {
          jobErr = job.error || job.message || "Upload failed.";
        },
        onDone: (job) => {
          doneResult = job.result;
        },
      });
      if (jobErr) throw new Error(jobErr);
      if (!doneResult?.book_id) throw new Error("Upload finished without a book ID.");
      progMsg.textContent = "Complete!";
      progPct.textContent = "100%";
      progBar.style.width = "100%";
      $("addBookModal").close();
      progWrap.hidden = true;
      await refreshLibraryData();
      await openBookAtChapter(doneResult.book_id, null, false);
    } catch (err) {
      $("uploadErr").textContent = err.message;
      progWrap.hidden = true;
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
    const progWrap = $("gutenbergProgressWrap");
    const progMsg = $("gutenbergProgressMsg");
    const progPct = $("gutenbergProgressPct");
    const progBar = $("gutenbergProgressBar");
    $("gutenbergSubmitBtn").disabled = true;
    $("gutenbergErr").textContent = "";
    progWrap.hidden = false;
    progMsg.textContent = `Starting Gutenberg #${gid}…`;
    progPct.textContent = "2%";
    progBar.style.width = "2%";
    try {
      const { job_id } = await api.startGutenbergJob({
        gutenberg_id: gid,
        title: $("gutenbergTitleInput").value.trim(),
        author: $("gutenbergAuthorInput").value.trim() || "Project Gutenberg Author",
        genre: $("gutenbergGenreInput").value.trim() || "Classic Literature",
      });
      let doneResult = null;
      let jobErr = "";
      await api.streamJob(job_id, {
        onProgress: (job) => {
          const pct = Math.round(job.percent || 0);
          progMsg.textContent = job.message || "Importing…";
          progPct.textContent = `${pct}%`;
          progBar.style.width = `${pct}%`;
        },
        onError: (job) => {
          jobErr = job.error || job.message || "Import failed.";
        },
        onDone: (job) => {
          doneResult = job.result;
        },
      });
      if (jobErr) throw new Error(jobErr);
      if (!doneResult?.book_id) throw new Error("Import finished without a book ID.");
      progMsg.textContent = "Complete!";
      progPct.textContent = "100%";
      progBar.style.width = "100%";
      $("addBookModal").close();
      progWrap.hidden = true;
      await refreshLibraryData();
      await openBookAtChapter(doneResult.book_id, null, false);
    } catch (err) {
      $("gutenbergErr").textContent = err.message;
      progWrap.hidden = true;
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
  $("runBenchmarkBtn").onclick = async () => {
    const btn = $("runBenchmarkBtn");
    const box = $("benchmarkResultsBox");
    btn.disabled = true;
    box.hidden = false;
    box.replaceChildren(el("p", "muted small", "Running Lexical vs Dense vs Hybrid RRF vs Hybrid+Rerank benchmark…"));
    try {
      const data = await api.runBenchmark(5);
      renderBenchmarkTable(data);
    } catch (err) {
      box.replaceChildren(el("p", "err small", err.message));
    } finally {
      btn.disabled = false;
    }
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
  document.documentElement.setAttribute("data-bg", state.bgStyle || "art");
  document.documentElement.setAttribute("data-festive", state.festive ? "on" : "off");
  initFestiveEngine(state.festive);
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
