import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Database,
  FileText,
  Plus,
  RefreshCw,
  Send,
  Trash2,
} from "lucide-react";
import AskDbSetup from "./AskDbSetup";

export default function ChatView({
  session,
  documents,
  dbTypes,
  onSendMessage,
  onAddSources,
  onRefreshSource,
  onDeleteSource,
  onUpdateSessionDocs,
  sending,
}) {
  const [question, setQuestion] = useState("");
  const [showAddSource, setShowAddSource] = useState(false);
  const [addingSource, setAddingSource] = useState(false);
  const [expandedSchema, setExpandedSchema] = useState({});
  const [showDocPicker, setShowDocPicker] = useState(false);
  const [error, setError] = useState("");
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.messages?.length]);

  useEffect(() => {
    setShowAddSource(false);
    setShowDocPicker(false);
    setError("");
  }, [session?.id]);

  if (!session) {
    return null;
  }

  const isDbSession = session.session_type === "database";
  const messages = session.messages || [];
  const sources = session.sources || [];
  const attachedDocs = session.documents || [];

  async function handleSend(e) {
    e.preventDefault();
    if (!question.trim() || sending) return;
    setError("");
    const text = question.trim();
    setQuestion("");
    try {
      await onSendMessage(session.id, text);
    } catch (err) {
      setError(err.message);
      setQuestion(text);
    }
  }

  async function handleAddMoreSources(payload) {
    setAddingSource(true);
    try {
      await onAddSources(session.id, payload.sources);
      setShowAddSource(false);
    } finally {
      setAddingSource(false);
    }
  }

  function toggleDocInSession(docId) {
    const current = session.document_ids || [];
    const next = current.includes(docId)
      ? current.filter((id) => id !== docId)
      : [...current, docId];
    onUpdateSessionDocs(session.id, next);
  }

  return (
    <div className="chat-workspace">
      <div className="chat-header">
        <div className="chat-title-block">
          <div className={`session-type-pill ${isDbSession ? "db" : "doc"}`}>
            {isDbSession ? <Database size={14} /> : <FileText size={14} />}
            <span>{isDbSession ? "Ask Your DB Session" : "Document Chat Session"}</span>
          </div>
          <h2>{session.title}</h2>
        </div>

        <div className="chat-header-actions">
          {isDbSession ? (
            <button
              type="button"
              className="btn-secondary small"
              onClick={() => setShowAddSource((v) => !v)}
            >
              <Plus size={14} />
              {showAddSource ? "Close" : "Add DB / S3 URL"}
            </button>
          ) : (
            <button
              type="button"
              className="btn-secondary small"
              onClick={() => setShowDocPicker((v) => !v)}
            >
              <FileText size={14} />
              {showDocPicker ? "Done" : `Attached PDFs (${attachedDocs.length})`}
            </button>
          )}
        </div>
      </div>

      {isDbSession && (
        <div className="context-strip">
          {sources.length === 0 ? (
            <span className="muted">No databases connected yet. Add a DB or S3 URL to begin.</span>
          ) : (
            sources.map((src) => (
              <div key={src.id} className={`source-pill ${src.status}`}>
                <div className="source-pill-main">
                  {src.status === "connected" ? (
                    <CheckCircle2 size={14} className="ok-icon" />
                  ) : (
                    <AlertCircle size={14} className="err-icon" />
                  )}
                  <strong>{src.label}</strong>
                  <code title={src.masked_url}>{src.masked_url}</code>
                  <span className="chunk-count">{src.chunk_count || 0} indexed</span>
                </div>
                <div className="source-pill-actions">
                  {src.schema_summary && (
                    <button
                      type="button"
                      className="icon-btn tiny"
                      title="Toggle schema summary"
                      onClick={() =>
                        setExpandedSchema((prev) => ({ ...prev, [src.id]: !prev[src.id] }))
                      }
                    >
                      {expandedSchema[src.id] ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    </button>
                  )}
                  <button
                    type="button"
                    className="icon-btn tiny"
                    title="Refresh & re-index schema"
                    onClick={() => onRefreshSource(session.id, src.id)}
                  >
                    <RefreshCw size={13} />
                  </button>
                  <button
                    type="button"
                    className="icon-btn tiny danger"
                    title="Remove source"
                    onClick={() => onDeleteSource(session.id, src.id)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
                {expandedSchema[src.id] && (
                  <pre className="schema-preview">
                    {src.error_message || src.schema_summary}
                  </pre>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {!isDbSession && showDocPicker && (
        <div className="doc-picker-strip">
          <span className="section-label">Select PDFs for this chat session:</span>
          <div className="doc-picker-list">
            {documents.length === 0 ? (
              <span className="muted">Upload a PDF from the sidebar first.</span>
            ) : (
              documents.map((doc) => {
                const checked = (session.document_ids || []).includes(doc.id);
                return (
                  <label key={doc.id} className={`doc-chip ${checked ? "selected" : ""}`}>
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDocInSession(doc.id)}
                    />
                    <span>{doc.title}</span>
                  </label>
                );
              })
            )}
          </div>
        </div>
      )}

      {isDbSession && showAddSource && (
        <div className="inline-add-source">
          <AskDbSetup
            dbTypes={dbTypes}
            onSubmit={handleAddMoreSources}
            onCancel={() => setShowAddSource(false)}
            loading={addingSource}
            submitLabel="Connect & Index Sources"
            titleHeading="Add More Databases or Storage Links"
            subtitle="Attach additional MongoDB, PostgreSQL, S3, or other database URLs to this session."
            showTitleField={false}
          />
        </div>
      )}

      <div className="messages-list">
        {messages.length === 0 ? (
          <div className="empty-chat-state">
            {isDbSession ? (
              <>
                <Database size={32} />
                <h3>Ask anything about your connected databases</h3>
                <p>
                  Try asking about schemas, sample records, S3 files, or run a read-only{" "}
                  <code>SELECT ...</code> query across your attached sources.
                </p>
              </>
            ) : (
              <>
                <FileText size={32} />
                <h3>Ask anything about your selected PDFs</h3>
                <p>
                  {attachedDocs.length > 0
                    ? `Searching across ${attachedDocs.map((d) => d.title).join(", ")}.`
                    : "Select at least one uploaded PDF from the button above or the sidebar."}
                </p>
              </>
            )}
          </div>
        ) : (
          messages.map((msg) => (
            <div key={msg.id} className={`message-row ${msg.role}`}>
              <div className="message-bubble">
                <div className="message-role">{msg.role === "user" ? "You" : "Assistant"}</div>
                <div className="message-text">{msg.content}</div>
                {msg.role === "assistant" && msg.sources_meta && msg.sources_meta.length > 0 && (
                  <details className="sources-drawer">
                    <summary>Matched Sources ({msg.sources_meta.length})</summary>
                    <div className="sources-cards">
                      {msg.sources_meta.map((src, i) => (
                        <div key={i} className="source-match-card">
                          <div className="source-match-head">
                            <strong>{src.source_label || src.title}</strong>
                            {src.title && src.source_label && <span>{src.title}</span>}
                            {typeof src.score === "number" && (
                              <span className="score-tag">score {src.score.toFixed(2)}</span>
                            )}
                          </div>
                          {src.excerpt && <pre>{src.excerpt}</pre>}
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            </div>
          ))
        )}
        <div ref={messagesEndRef} />
      </div>

      {error && <div className="alert error mx">{error}</div>}

      <form onSubmit={handleSend} className="chat-composer">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={
            isDbSession
              ? "Ask a question about your DBs / S3 files, or enter a read-only SELECT query..."
              : "Ask a question about your selected documents..."
          }
          disabled={sending}
        />
        <button type="submit" className="btn-primary" disabled={sending || !question.trim()}>
          <Send size={16} />
          {sending ? "Searching..." : "Send"}
        </button>
      </form>
    </div>
  );
}
