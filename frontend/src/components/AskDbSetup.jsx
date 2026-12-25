import React, { useState } from "react";
import { Cloud, Database, HardDrive, Plus, Server, ShieldCheck, Trash2 } from "lucide-react";

const DEFAULT_DB_TYPES = [
  {
    type: "mongodb",
    label: "MongoDB",
    placeholder: "mongodb://user:password@host:27017/database",
    requires_extra_creds: false,
  },
  {
    type: "postgresql",
    label: "PostgreSQL",
    placeholder: "postgresql://user:password@host:5432/database",
    requires_extra_creds: false,
  },
  {
    type: "s3",
    label: "AWS S3",
    placeholder: "s3://your-bucket-name/optional-prefix",
    requires_extra_creds: true,
  },
  {
    type: "mysql",
    label: "MySQL",
    placeholder: "mysql+pymysql://user:password@host:3306/database",
    requires_extra_creds: false,
  },
  {
    type: "sqlite",
    label: "SQLite",
    placeholder: "sqlite:///path/to/database.db",
    requires_extra_creds: false,
  },
  {
    type: "redis",
    label: "Redis",
    placeholder: "redis://:password@host:6379/0",
    requires_extra_creds: false,
  },
  {
    type: "snowflake",
    label: "Snowflake",
    placeholder: "snowflake://user:password@account/db/schema?warehouse=wh",
    requires_extra_creds: false,
  },
  {
    type: "bigquery",
    label: "BigQuery",
    placeholder: "bigquery://project-id/dataset",
    requires_extra_creds: false,
  },
  {
    type: "other",
    label: "Other DB",
    placeholder: "dialect+driver://user:password@host:port/database",
    requires_extra_creds: false,
  },
];

function getTypeIcon(type) {
  if (type === "s3") return <Cloud size={15} />;
  if (type === "redis" || type === "sqlite") return <HardDrive size={15} />;
  if (type === "snowflake" || type === "bigquery") return <Server size={15} />;
  return <Database size={15} />;
}

function createDraftSource(typeObj) {
  return {
    key: `${typeObj.type}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    source_type: typeObj.type,
    typeLabel: typeObj.label,
    placeholder: typeObj.placeholder,
    requiresExtraCreds: Boolean(typeObj.requires_extra_creds),
    showCreds: false,
    label: "",
    url: "",
    credentials: {
      aws_access_key_id: "",
      aws_secret_access_key: "",
      region_name: "",
      endpoint_url: "",
    },
  };
}

export default function AskDbSetup({
  dbTypes = [],
  onSubmit,
  onCancel,
  loading = false,
  submitLabel = "Create Session & Start Chatting",
  titleHeading = "Ask Your DB",
  subtitle = "Add one or more database or cloud storage links to search across them in a persistent chat session.",
  showTitleField = true,
}) {
  const catalog = dbTypes.length > 0 ? dbTypes : DEFAULT_DB_TYPES;
  const [sessionTitle, setSessionTitle] = useState("");
  const [rows, setRows] = useState(() => [createDraftSource(catalog[0])]);
  const [error, setError] = useState("");

  function addSourceRow(typeObj) {
    setRows((prev) => [...prev, createDraftSource(typeObj)]);
    setError("");
  }

  function updateRow(key, field, value) {
    setRows((prev) => prev.map((r) => (r.key === key ? { ...r, [field]: value } : r)));
  }

  function updateCred(key, credField, value) {
    setRows((prev) =>
      prev.map((r) =>
        r.key === key ? { ...r, credentials: { ...r.credentials, [credField]: value } } : r
      )
    );
  }

  function removeRow(key) {
    setRows((prev) => prev.filter((r) => r.key !== key));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");

    const validSources = rows
      .filter((r) => r.url.trim())
      .map((r) => {
        const cleanedCreds = {};
        Object.entries(r.credentials || {}).forEach(([k, v]) => {
          if (v && v.trim()) cleanedCreds[k] = v.trim();
        });
        return {
          source_type: r.source_type,
          url: r.url.trim(),
          label: r.label.trim() || undefined,
          credentials: Object.keys(cleanedCreds).length > 0 ? cleanedCreds : undefined,
        };
      });

    if (validSources.length === 0) {
      setError("Please add at least one database or S3 connection link.");
      return;
    }

    try {
      await onSubmit({
        title: sessionTitle.trim() || undefined,
        sources: validSources,
      });
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="db-setup-container">
      <div className="db-setup-card">
        <div className="db-setup-header">
          <div>
            <h2>{titleHeading}</h2>
            <p>{subtitle}</p>
          </div>
          <div className="security-badge" title="URLs are encrypted with Fernet at rest and queried read-only">
            <ShieldCheck size={16} />
            <span>Encrypted &amp; Read-Only</span>
          </div>
        </div>

        <div className="quick-add-section">
          <span className="section-label">Quick-add connection URL:</span>
          <div className="quick-add-buttons">
            {catalog.map((t) => (
              <button
                key={t.type}
                type="button"
                className="chip-btn"
                onClick={() => addSourceRow(t)}
              >
                <Plus size={14} />
                {getTypeIcon(t.type)}
                <span>Add {t.label} URL</span>
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSubmit} className="db-setup-form">
          {showTitleField && (
            <label className="field-block">
              <span>Session Name (optional)</span>
              <input
                type="text"
                value={sessionTitle}
                onChange={(e) => setSessionTitle(e.target.value)}
                placeholder="e.g., Production Analytics + S3 Reports"
              />
            </label>
          )}

          <div className="source-rows">
            {rows.map((row, idx) => (
              <div key={row.key} className="source-row-card">
                <div className="source-row-top">
                  <div className="source-badge">
                    {getTypeIcon(row.source_type)}
                    <span>
                      #{idx + 1} {row.typeLabel}
                    </span>
                  </div>
                  <div className="source-row-actions">
                    {(row.source_type === "s3" || row.requiresExtraCreds) && (
                      <button
                        type="button"
                        className="text-btn"
                        onClick={() => updateRow(row.key, "showCreds", !row.showCreds)}
                      >
                        {row.showCreds ? "Hide AWS Creds" : "AWS Credentials (optional)"}
                      </button>
                    )}
                    {rows.length > 1 && (
                      <button
                        type="button"
                        className="icon-btn danger"
                        onClick={() => removeRow(row.key)}
                        title="Remove connection"
                      >
                        <Trash2 size={15} />
                      </button>
                    )}
                  </div>
                </div>

                <div className="source-row-inputs">
                  <input
                    type="text"
                    className="url-input"
                    value={row.url}
                    onChange={(e) => updateRow(row.key, "url", e.target.value)}
                    placeholder={row.placeholder}
                    required={idx === 0}
                  />
                  <input
                    type="text"
                    className="label-input"
                    value={row.label}
                    onChange={(e) => updateRow(row.key, "label", e.target.value)}
                    placeholder="Optional label (e.g. Orders DB)"
                  />
                </div>

                {row.showCreds && (
                  <div className="creds-grid">
                    <input
                      type="text"
                      value={row.credentials.aws_access_key_id}
                      onChange={(e) => updateCred(row.key, "aws_access_key_id", e.target.value)}
                      placeholder="AWS Access Key ID"
                    />
                    <input
                      type="password"
                      value={row.credentials.aws_secret_access_key}
                      onChange={(e) => updateCred(row.key, "aws_secret_access_key", e.target.value)}
                      placeholder="AWS Secret Access Key"
                    />
                    <input
                      type="text"
                      value={row.credentials.region_name}
                      onChange={(e) => updateCred(row.key, "region_name", e.target.value)}
                      placeholder="Region (e.g. us-east-1)"
                    />
                    <input
                      type="text"
                      value={row.credentials.endpoint_url}
                      onChange={(e) => updateCred(row.key, "endpoint_url", e.target.value)}
                      placeholder="Custom Endpoint URL (optional, e.g. MinIO)"
                    />
                  </div>
                )}
              </div>
            ))}
          </div>

          {error && <div className="alert error">{error}</div>}

          <div className="form-footer">
            {onCancel && (
              <button type="button" className="btn-secondary" onClick={onCancel} disabled={loading}>
                Cancel
              </button>
            )}
            <button type="submit" className="btn-primary" disabled={loading}>
              <Database size={16} />
              {loading ? "Connecting & Indexing..." : submitLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
