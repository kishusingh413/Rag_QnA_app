from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Document(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False)
    file_path = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Embedding(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("document.id", ondelete="CASCADE"), nullable=False)
    embedding = db.Column(db.JSON, nullable=False)  # Stored as JSON array
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SelectedDocument(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    document_id = db.Column(db.Integer, db.ForeignKey("document.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ChatSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(255), nullable=False, default="New Chat")
    session_type = db.Column(db.String(32), nullable=False, default="document")  # "document" | "database"
    document_ids = db.Column(db.JSON, nullable=True)  # Document IDs attached to a document chat session
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    sources = db.relationship(
        "SessionDataSource",
        backref="session",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="SessionDataSource.created_at.asc()",
    )
    messages = db.relationship(
        "ChatMessage",
        backref="session",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at.asc()",
    )


class SessionDataSource(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("chat_session.id", ondelete="CASCADE"), nullable=False)
    source_type = db.Column(db.String(50), nullable=False)
    label = db.Column(db.String(255), nullable=False)
    encrypted_url = db.Column(db.Text, nullable=False)
    masked_url = db.Column(db.String(512), nullable=False)
    encrypted_credentials = db.Column(db.Text, nullable=True)
    schema_summary = db.Column(db.Text, nullable=True)
    indexed_chunks = db.Column(db.JSON, nullable=True)  # List of {title, text, embedding, metadata}
    status = db.Column(db.String(32), nullable=False, default="pending")  # "pending" | "connected" | "error"
    error_message = db.Column(db.Text, nullable=True)
    last_indexed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("chat_session.id", ondelete="CASCADE"), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # "user" | "assistant"
    content = db.Column(db.Text, nullable=False)
    sources_meta = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
