import React, { useCallback, useEffect, useState } from "react";
import {
  Database,
  FileText,
  LogOut,
  MessageSquarePlus,
  Trash2,
  Upload,
  User,
} from "lucide-react";
import { api } from "./api";
import AskDbSetup from "./components/AskDbSetup";
import AuthScreen from "./components/AuthScreen";
import ChatView from "./components/ChatView";

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [dbTypes, setDbTypes] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [sessionFilter, setSessionFilter] = useState("all"); // all | document | database

  const [activeView, setActiveView] = useState("welcome"); // welcome | ask-db-setup | chat
  const [activeSession, setActiveSession] = useState(null);

  const [uploading, setUploading] = useState(false);
  const [creatingSession, setCreatingSession] = useState(false);
  const [sendingMessage, setSendingMessage] = useState(false);
  const [bannerError, setBannerError] = useState("");

  const loadWorkspaceData = useCallback(async () => {
    const [docsRes, sessionsRes, dbTypesRes] = await Promise.all([
      api.listDocuments(),
      api.listSessions(),
      api.getDbTypes(),
    ]);
    setDocuments(docsRes || []);
    setSessions(sessionsRes.sessions || []);
    setDbTypes(dbTypesRes.db_types || []);
    setSelectedDocIds((prev) =>
      prev.length > 0 ? prev : (docsRes || []).slice(0, 3).map((d) => d.id)
    );
  }, []);

  useEffect(() => {
    const token = localStorage.getItem("rag_token");
    if (!token) {
      setAuthChecked(true);
      return;
    }
    api
      .profile()
      .then(async (profile) => {
        setUser(profile);
        await loadWorkspaceData();
      })
      .catch(() => {
        localStorage.removeItem("rag_token");
        setUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, [loadWorkspaceData]);

  async function handleAuthenticated(loggedInUser) {
    setUser(loggedInUser);
    await loadWorkspaceData();
  }

  function handleLogout() {
    localStorage.removeItem("rag_token");
    setUser(null);
    setActiveSession(null);
    setSessions([]);
    setDocuments([]);
    setActiveView("welcome");
  }

  async function handleUploadPdf(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setBannerError("");
    try {
      const uploaded = await api.uploadDocument(file, file.name);
      await loadWorkspaceData();
      setSelectedDocIds((prev) => [...new Set([...prev, uploaded.document_id])]);
    } catch (err) {
      setBannerError(err.message);
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleDeleteDoc(docId) {
    setBannerError("");
    try {
      await api.deleteDocument(docId);
      setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    }
  }

  async function handleStartDocumentChat() {
    setCreatingSession(true);
    setBannerError("");
    try {
      const res = await api.createSession({
        session_type: "document",
        document_ids: selectedDocIds,
      });
      setActiveSession(res.session);
      setActiveView("chat");
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    } finally {
      setCreatingSession(false);
    }
  }

  async function handleCreateDbSession(payload) {
    setCreatingSession(true);
    setBannerError("");
    try {
      const res = await api.createSession({
        session_type: "database",
        title: payload.title,
        sources: payload.sources,
      });
      setActiveSession(res.session);
      setActiveView("chat");
      await loadWorkspaceData();
    } finally {
      setCreatingSession(false);
    }
  }

  async function handleOpenSession(sessionId) {
    setBannerError("");
    try {
      const res = await api.getSession(sessionId);
      setActiveSession(res.session);
      setActiveView("chat");
    } catch (err) {
      setBannerError(err.message);
    }
  }

  async function handleDeleteSession(e, sessionId) {
    e.stopPropagation();
    setBannerError("");
    try {
      await api.deleteSession(sessionId);
      if (activeSession?.id === sessionId) {
        setActiveSession(null);
        setActiveView("welcome");
      }
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    }
  }

  async function handleSendMessage(sessionId, question) {
    setSendingMessage(true);
    try {
      const res = await api.chatInSession(sessionId, question);
      setActiveSession((prev) =>
        prev && prev.id === sessionId
          ? {
              ...prev,
              title: res.session?.title || prev.title,
              messages: [...(prev.messages || []), res.user_message, res.assistant_message],
            }
          : prev
      );
      await loadWorkspaceData();
    } finally {
      setSendingMessage(false);
    }
  }

  async function handleAddSources(sessionId, sources) {
    const res = await api.addSessionSources(sessionId, sources);
    setActiveSession(res.session);
    await loadWorkspaceData();
  }

  async function handleRefreshSource(sessionId, sourceId) {
    setBannerError("");
    try {
      await api.refreshSessionSource(sessionId, sourceId);
      const res = await api.getSession(sessionId);
      setActiveSession(res.session);
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    }
  }

  async function handleDeleteSource(sessionId, sourceId) {
    setBannerError("");
    try {
      const res = await api.deleteSessionSource(sessionId, sourceId);
      setActiveSession(res.session);
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    }
  }

  async function handleUpdateSessionDocs(sessionId, docIds) {
    setBannerError("");
    try {
      const res = await api.updateSession(sessionId, { document_ids: docIds });
      setActiveSession(res.session);
      await loadWorkspaceData();
    } catch (err) {
      setBannerError(err.message);
    }
  }

  if (!authChecked) {
    return <div className="loading-screen">Loading RAG Q&amp;A Studio...</div>;
  }

  if (!user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  const filteredSessions = sessions.filter((s) =>
    sessionFilter === "all" ? true : s.session_type === sessionFilter
  );

  return (
    <div className="app-shell">
      <header className="top-navbar">
        <div className="nav-left" onClick={() => setActiveView("welcome")}>
          <div className="logo-mark">
            <FileText size={18} />
          </div>
          <span className="brand-name">RAG Q&amp;A Studio</span>
        </div>

        <nav className="nav-actions">
          <button
            type="button"
            className="nav-btn secondary"
            onClick={handleStartDocumentChat}
            disabled={creatingSession}
          >
            <MessageSquarePlus size={16} />
            <span>New Doc Chat</span>
          </button>

          <button
            type="button"
            className={`nav-btn ask-db ${activeView === "ask-db-setup" ? "active" : ""}`}
            onClick={() => {
              setActiveSession(null);
              setActiveView("ask-db-setup");
            }}
          >
            <Database size={16} />
            <span>Ask your DB</span>
          </button>

          <div className="user-pill">
            <User size={15} />
            <span>{user.username}</span>
          </div>

          <button type="button" className="icon-btn" onClick={handleLogout} title="Sign out">
            <LogOut size={16} />
          </button>
        </nav>
      </header>

      <div className="workspace-body">
        <aside className="sidebar">
          <div className="sidebar-section sessions-section">
            <div className="sidebar-header">
              <h3>Saved Chat Sessions</h3>
            </div>
            <div className="filter-pills">
              {[
                { id: "all", label: "All" },
                { id: "document", label: "Docs" },
                { id: "database", label: "DBs" },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  className={sessionFilter === tab.id ? "active" : ""}
                  onClick={() => setSessionFilter(tab.id)}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="session-list">
              {filteredSessions.length === 0 ? (
                <div className="empty-sidebar">
                  No saved chats yet. Start a Document Chat or click <strong>Ask your DB</strong>.
                </div>
              ) : (
                filteredSessions.map((s) => (
                  <div
                    key={s.id}
                    className={`session-item ${
                      activeView === "chat" && activeSession?.id === s.id ? "active" : ""
                    }`}
                    onClick={() => handleOpenSession(s.id)}
                  >
                    <div className="session-item-top">
                      <span className={`mini-badge ${s.session_type}`}>
                        {s.session_type === "database" ? <Database size={12} /> : <FileText size={12} />}
                      </span>
                      <span className="session-item-title">{s.title}</span>
                      <button
                        type="button"
                        className="icon-btn tiny danger"
                        onClick={(e) => handleDeleteSession(e, s.id)}
                        title="Delete session"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                    <div className="session-item-meta">
                      <span>
                        {s.session_type === "database"
                          ? `${s.source_count || 0} DB/S3 link(s)`
                          : `${(s.document_ids || []).length} PDF(s)`}
                      </span>
                      <span>{s.message_count || 0} msgs</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="sidebar-section docs-section">
            <div className="sidebar-header">
              <h3>Your PDFs</h3>
              <label className="upload-btn">
                <Upload size={14} />
                <span>{uploading ? "Uploading..." : "Upload"}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handleUploadPdf}
                  disabled={uploading}
                  hidden
                />
              </label>
            </div>

            <div className="doc-list">
              {documents.length === 0 ? (
                <div className="empty-sidebar">Upload PDFs to query them in Document Chat.</div>
              ) : (
                documents.map((doc) => {
                  const isChecked = selectedDocIds.includes(doc.id);
                  return (
                    <div key={doc.id} className="doc-row">
                      <label className="doc-check">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() =>
                            setSelectedDocIds((prev) =>
                              prev.includes(doc.id)
                                ? prev.filter((id) => id !== doc.id)
                                : [...prev, doc.id]
                            )
                          }
                        />
                        <span title={doc.title}>{doc.title}</span>
                      </label>
                      <button
                        type="button"
                        className="icon-btn tiny danger"
                        onClick={() => handleDeleteDoc(doc.id)}
                        title="Delete PDF"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </aside>

        <main className="main-content">
          {bannerError && <div className="alert error mx">{bannerError}</div>}

          {activeView === "ask-db-setup" && (
            <AskDbSetup
              dbTypes={dbTypes}
              onSubmit={handleCreateDbSession}
              onCancel={() => setActiveView(activeSession ? "chat" : "welcome")}
              loading={creatingSession}
            />
          )}

          {activeView === "chat" && activeSession && (
            <ChatView
              session={activeSession}
              documents={documents}
              dbTypes={dbTypes}
              onSendMessage={handleSendMessage}
              onAddSources={handleAddSources}
              onRefreshSource={handleRefreshSource}
              onDeleteSource={handleDeleteSource}
              onUpdateSessionDocs={handleUpdateSessionDocs}
              sending={sendingMessage}
            />
          )}

          {activeView === "welcome" && (
            <div className="welcome-pane">
              <div className="welcome-cards">
                <div className="welcome-card">
                  <div className="welcome-icon doc">
                    <FileText size={26} />
                  </div>
                  <h2>Chat with Uploaded PDFs</h2>
                  <p>
                    Upload PDFs in the sidebar, select the documents you want, and launch a persistent
                    document Q&amp;A session you can revisit anytime.
                  </p>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={handleStartDocumentChat}
                    disabled={creatingSession}
                  >
                    <MessageSquarePlus size={16} />
                    Start Document Chat
                  </button>
                </div>

                <div className="welcome-card highlight">
                  <div className="welcome-icon db">
                    <Database size={26} />
                  </div>
                  <h2>Ask Your DB</h2>
                  <p>
                    Connect PostgreSQL, MongoDB, Amazon S3, MySQL, SQLite, Redis, Snowflake, or
                    BigQuery links in one session and search across all of them.
                  </p>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => setActiveView("ask-db-setup")}
                  >
                    <Database size={16} />
                    Ask your DB
                  </button>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
