/** API client for The Fog Library (REST + Multi-turn Chat SSE). */

const TOKEN_KEY = "fog_session_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("X-Session-Token", token);
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...options, headers });
  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    const err = new Error(data?.detail || `Request failed (${resp.status})`);
    err.status = resp.status;
    throw err;
  }
  return data;
}

async function consumeSSE(resp, callbacks) {
  if (!resp.ok || !resp.body) {
    throw new Error(`Stream failed (${resp.status})`);
  }
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatchBlock = (block) => {
    if (!block.trim()) return;
    let eventType = "message";
    const dataLines = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) eventType = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return;
    let parsed = null;
    try {
      parsed = JSON.parse(dataLines.join("\n"));
    } catch {
      return;
    }
    if (eventType === "trace" && callbacks.onTrace) callbacks.onTrace(parsed);
    else if (eventType === "meta" && callbacks.onMeta) callbacks.onMeta(parsed);
    else if (eventType === "token" && callbacks.onToken) callbacks.onToken(parsed);
    else if (eventType === "progress" && callbacks.onProgress) callbacks.onProgress(parsed);
    else if (eventType === "error" && callbacks.onError) callbacks.onError(parsed);
    else if (eventType === "done" && callbacks.onDone) callbacks.onDone(parsed);
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) dispatchBlock(part);
  }
  if (buffer.trim()) dispatchBlock(buffer);
}

export const api = {
  providers: (ollamaBaseUrl) =>
    request(`/api/settings/providers${ollamaBaseUrl ? `?ollama_base_url=${encodeURIComponent(ollamaBaseUrl)}` : ""}`),

  guest: () => request("/api/auth/guest", { method: "POST" }),
  me: () => request("/api/auth/me"),
  register: (name, email, password) =>
    request("/api/auth/register", { method: "POST", body: JSON.stringify({ name, email, password }) }),
  login: (email, password) =>
    request("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request("/api/auth/logout", { method: "POST" }),

  listBooks: () => request("/api/books"),
  getBook: (bookId) => request(`/api/books/${encodeURIComponent(bookId)}`),
  createBook: (payload) => request("/api/books", { method: "POST", body: JSON.stringify(payload) }),
  uploadBook: (formData) => request("/api/books/upload", { method: "POST", body: formData }),
  importGutenberg: (payload) =>
    request("/api/books/import-gutenberg", { method: "POST", body: JSON.stringify(payload) }),
  deleteBook: (bookId) => request(`/api/books/${encodeURIComponent(bookId)}`, { method: "DELETE" }),

  getChapter: (bookId, chapterId, peek = false) =>
    request(`/api/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}?peek=${peek ? "true" : "false"}`),
  addChapter: (bookId, payload) =>
    request(`/api/books/${encodeURIComponent(bookId)}/chapters`, { method: "POST", body: JSON.stringify(payload) }),
  uploadChapterImage: (bookId, chapterId, formData) =>
    request(`/api/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}/images`, {
      method: "POST",
      body: formData,
    }),
  deleteChapterImage: (bookId, chapterId, imageId) =>
    request(`/api/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}/images/${encodeURIComponent(imageId)}`, {
      method: "DELETE",
    }),

  updateProgress: (bookId, currentChapter, spoilerShieldEnabled) =>
    request(`/api/books/${encodeURIComponent(bookId)}/progress`, {
      method: "PUT",
      body: JSON.stringify({ current_chapter: currentChapter, spoiler_shield_enabled: spoilerShieldEnabled }),
    }),
  recentReading: () => request("/api/reading/recent"),

  search: ({ q, bookId, chapterId, mode = "hybrid", limit = 6, rerank = true }) => {
    const params = new URLSearchParams({
      q,
      mode,
      respect_spoilers: "true",
      rerank: rerank ? "true" : "false",
      limit: String(limit),
    });
    if (bookId) params.set("book_id", bookId);
    if (chapterId) params.set("chapter_id", chapterId);
    return request(`/api/search?${params.toString()}`);
  },

  listNotes: ({ bookId = "", chapterId = "", q = "" } = {}) => {
    const params = new URLSearchParams();
    if (bookId) params.set("book_id", bookId);
    if (chapterId) params.set("chapter_id", chapterId);
    if (q) params.set("q", q);
    const qs = params.toString();
    return request(`/api/notes${qs ? `?${qs}` : ""}`);
  },
  createNote: (bookId, chapterId, payload) =>
    request(`/api/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}/notes`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateNote: (noteId, payload) =>
    request(`/api/notes/${encodeURIComponent(noteId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteNote: (noteId) =>
    request(`/api/notes/${encodeURIComponent(noteId)}`, { method: "DELETE" }),

  getBookRecap: (bookId, payload = {}) =>
    request(`/api/books/${encodeURIComponent(bookId)}/recap`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startUploadJob: (formData) =>
    request("/api/jobs/upload-book", { method: "POST", body: formData }),
  startGutenbergJob: (payload) =>
    request("/api/jobs/import-gutenberg", { method: "POST", body: JSON.stringify(payload) }),
  async streamJob(jobId, { onProgress, onDone, onError }) {
    const headers = {};
    const token = getToken();
    if (token) headers["X-Session-Token"] = token;
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/stream`, { headers });
    await consumeSSE(resp, { onProgress, onDone, onError });
  },

  runBenchmark: (topK = 5) =>
    request(`/api/eval/benchmark?top_k=${encodeURIComponent(String(topK))}`),

  listConversations: () => request("/api/chat/conversations"),
  createConversation: (payload = {}) =>
    request("/api/chat/conversations", { method: "POST", body: JSON.stringify(payload) }),
  getConversation: (conversationId) =>
    request(`/api/chat/conversations/${encodeURIComponent(conversationId)}`),
  deleteConversation: (conversationId) =>
    request(`/api/chat/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" }),

  async streamChatMessage(conversationId, payload, { signal, onTrace, onMeta, onToken, onDone }) {
    const headers = { "Content-Type": "application/json" };
    const token = getToken();
    if (token) headers["X-Session-Token"] = token;
    const resp = await fetch(`/api/chat/conversations/${encodeURIComponent(conversationId)}/messages/stream`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
      signal,
    });
    await consumeSSE(resp, { onTrace, onMeta, onToken, onDone });
  },
};
