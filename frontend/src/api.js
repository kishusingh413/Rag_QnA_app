const API_BASE = import.meta.env.VITE_API_URL || "/api";

function getAuthHeaders(extra = {}) {
  const token = localStorage.getItem("rag_token");
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra,
  };
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: getAuthHeaders(options.headers || {}),
  });

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : { error: await response.text() };

  if (!response.ok) {
    throw new Error(data.error || data.msg || `Request failed (${response.status})`);
  }
  return data;
}

export const api = {
  register: (username, password) =>
    request("/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),

  login: (username, password) =>
    request("/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),

  profile: () => request("/profile"),

  getDbTypes: () => request("/db-types"),

  listDocuments: () => request("/documents"),

  uploadDocument: (file, title) => {
    const formData = new FormData();
    formData.append("file", file);
    if (title) formData.append("title", title);
    return request("/upload", {
      method: "POST",
      body: formData,
    });
  },

  deleteDocument: (id) =>
    request(`/documents/${id}`, {
      method: "DELETE",
    }),

  listSessions: (sessionType = null) => {
    const query = sessionType ? `?session_type=${encodeURIComponent(sessionType)}` : "";
    return request(`/sessions${query}`);
  },

  createSession: (payload) =>
    request("/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getSession: (sessionId) => request(`/sessions/${sessionId}`),

  updateSession: (sessionId, payload) =>
    request(`/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteSession: (sessionId) =>
    request(`/sessions/${sessionId}`, {
      method: "DELETE",
    }),

  addSessionSources: (sessionId, sources) =>
    request(`/sessions/${sessionId}/sources`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sources }),
    }),

  refreshSessionSource: (sessionId, sourceId) =>
    request(`/sessions/${sessionId}/sources/${sourceId}/refresh`, {
      method: "POST",
    }),

  deleteSessionSource: (sessionId, sourceId) =>
    request(`/sessions/${sessionId}/sources/${sourceId}`, {
      method: "DELETE",
    }),

  chatInSession: (sessionId, question) =>
    request(`/sessions/${sessionId}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),
};
