import React, { useState } from "react";
import { Database, FileText, Lock } from "lucide-react";
import { api } from "../api";

export default function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    setLoading(true);
    try {
      if (mode === "register") {
        await api.register(username, password);
        setNotice("Account created! Signing you in...");
      }
      const res = await api.login(username, password);
      localStorage.setItem("rag_token", res.access_token);
      onAuthenticated(res.user || { username });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-brand">
          <div className="brand-icons">
            <FileText size={22} />
            <Database size={22} />
          </div>
          <h1>RAG Q&amp;A Studio</h1>
          <p>Chat with your PDF documents or connect PostgreSQL, MongoDB, S3, and more.</p>
        </div>

        <div className="auth-tabs">
          <button
            type="button"
            className={mode === "login" ? "active" : ""}
            onClick={() => {
              setMode("login");
              setError("");
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            className={mode === "register" ? "active" : ""}
            onClick={() => {
              setMode("register");
              setError("");
            }}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="auth-form">
          <label>
            Username
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              required
            />
          </label>

          {error && <div className="alert error">{error}</div>}
          {notice && <div className="alert success">{notice}</div>}

          <button type="submit" className="btn-primary full" disabled={loading}>
            <Lock size={16} />
            {loading ? "Please wait..." : mode === "login" ? "Sign In" : "Register & Sign In"}
          </button>
        </form>
      </div>
    </div>
  );
}
