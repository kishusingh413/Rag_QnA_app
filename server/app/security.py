import base64
import hashlib
import os
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


SENSITIVE_QUERY_KEYS = {
    "password",
    "pass",
    "pwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "aws_access_key_id",
    "aws_secret_access_key",
    "aws_session_token",
    "private_key",
}

MUTATING_SQL_PATTERN = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|"
    r"GRANT|REVOKE|MERGE|CALL|EXEC|EXECUTE|COPY|ATTACH|DETACH|"
    r"VACUUM|REINDEX|LOCK|UNLOCK|RENAME|SET\s+ROLE|SET\s+SESSION"
    r")\b",
    re.IGNORECASE,
)


def _derive_fernet_key(raw_secret: str) -> bytes:
    """Return a valid 32-byte url-safe base64 Fernet key from config or passphrase."""
    candidate = (raw_secret or "").strip()
    if candidate:
        try:
            decoded = base64.urlsafe_b64decode(candidate.encode("utf-8"))
            if len(decoded) == 32:
                return candidate.encode("utf-8")
        except Exception:
            pass
    digest = hashlib.sha256((candidate or "default-dev-secret").encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    """Build a Fernet instance using DB_ENCRYPTION_KEY or SECRET_KEY."""
    raw_key = ""
    try:
        raw_key = current_app.config.get("DB_ENCRYPTION_KEY") or current_app.config.get("SECRET_KEY") or ""
    except RuntimeError:
        raw_key = os.getenv("DB_ENCRYPTION_KEY") or os.getenv("SECRET_KEY") or ""
    return Fernet(_derive_fernet_key(raw_key))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive string such as a DB connection URL."""
    if not plaintext:
        return ""
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a previously encrypted sensitive string."""
    if not ciphertext:
        return ""
    try:
        return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored database credentials. Check DB_ENCRYPTION_KEY / SECRET_KEY.") from exc


def mask_connection_url(url: str) -> str:
    """Redact passwords and sensitive query parameters from a connection URL."""
    raw = (url or "").strip()
    if not raw:
        return ""

    parsed = urlparse(raw)
    if not parsed.scheme:
        return raw

    netloc = parsed.netloc
    if "@" in netloc:
        userinfo, hostinfo = netloc.rsplit("@", 1)
        if ":" in userinfo:
            user, _ = userinfo.split(":", 1)
            netloc = f"{user}:****@{hostinfo}"
        else:
            netloc = f"{userinfo}@{hostinfo}"

    query = parsed.query
    if query:
        pairs = parse_qsl(query, keep_blank_values=True)
        masked_pairs = [
            (k, "****" if k.lower() in SENSITIVE_QUERY_KEYS else v)
            for k, v in pairs
        ]
        query = urlencode(masked_pairs)

    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, query, parsed.fragment))


def is_read_only_sql(sql: str) -> bool:
    """Return True only when a SQL string appears to be a single read-only query."""
    cleaned = (sql or "").strip()
    if not cleaned:
        return False

    # Strip trailing semicolon and disallow multi-statement batches.
    cleaned_no_trailing = cleaned.rstrip(";").strip()
    if ";" in cleaned_no_trailing:
        return False

    # Remove single-line and block SQL comments before checking keywords.
    no_comments = re.sub(r"--[^\n]*", " ", cleaned_no_trailing)
    no_comments = re.sub(r"/\*.*?\*/", " ", no_comments, flags=re.DOTALL).strip()

    if not no_comments:
        return False

    first_token = no_comments.split(None, 1)[0].upper()
    if first_token not in {"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN"}:
        return False

    if MUTATING_SQL_PATTERN.search(no_comments):
        return False

    return True
