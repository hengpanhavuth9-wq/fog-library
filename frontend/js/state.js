/** Client state store for The Fog Library. */

const savedSettings = (() => {
  try {
    return JSON.parse(localStorage.getItem("fog_rag_settings") || "{}");
  } catch {
    return {};
  }
})();

export const state = {
  user: null,
  books: [],
  recentBooks: [],
  conversations: [],
  activeConversationId: null,
  messages: [],
  isStreaming: false,

  view: "chat", // chat | library | reader
  scopeBookId: "",
  scopeChapterId: "",
  scopedBookDetail: null,

  readerBookDetail: null,
  readerChapterData: null,
  readerNotes: [],
  readerBookNotes: [],
  highlightSpan: null, // { chapterId, start, end, citation, snippet }
  readerFontSize: Number(localStorage.getItem("fog_reader_size")) || 17,
  readerFontFamily: localStorage.getItem("fog_reader_font") || "sans", // sans | serif
  readerLineHeight: localStorage.getItem("fog_reader_lh") || "cozy", // compact | cozy | airy

  librarySearch: "",
  libraryGenre: "ALL",
  librarySort: "default",

  theme: localStorage.getItem("fog_theme") || "dark",
  bgStyle: localStorage.getItem("fog_bg_style") || "art", // art | mist | minimal
  festive: localStorage.getItem("fog_festive") !== "off",
  language: localStorage.getItem("fog_language") || "English",
  retrievalMode: localStorage.getItem("fog_retrieval_mode") || "hybrid",

  providersInfo: null,
  settings: {
    provider: savedSettings.provider || "auto",
    ollamaBaseUrl: savedSettings.ollamaBaseUrl || "http://127.0.0.1:11434",
    ollamaModel: savedSettings.ollamaModel || "",
    topK: Number(savedSettings.topK) || 6,
    geminiApiKey: sessionStorage.getItem("fog_gemini_key") || "",
    openaiApiKey: sessionStorage.getItem("fog_openai_key") || "",
  },
};

export function saveSettings() {
  localStorage.setItem(
    "fog_rag_settings",
    JSON.stringify({
      provider: state.settings.provider,
      ollamaBaseUrl: state.settings.ollamaBaseUrl,
      ollamaModel: state.settings.ollamaModel,
      topK: state.settings.topK,
    })
  );
  if (state.settings.geminiApiKey) sessionStorage.setItem("fog_gemini_key", state.settings.geminiApiKey);
  else sessionStorage.removeItem("fog_gemini_key");
  if (state.settings.openaiApiKey) sessionStorage.setItem("fog_openai_key", state.settings.openaiApiKey);
  else sessionStorage.removeItem("fog_openai_key");
}
