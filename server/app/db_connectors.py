import io
import json
from datetime import datetime
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from .embeddings import try_generate_embedding
from .security import is_read_only_sql, mask_connection_url

SUPPORTED_DB_TYPES = [
    {
        "type": "postgresql",
        "label": "PostgreSQL",
        "placeholder": "postgresql://user:password@host:5432/database",
        "description": "Connect to a PostgreSQL database (read-only schema & row sampling).",
        "requires_extra_creds": False,
    },
    {
        "type": "mongodb",
        "label": "MongoDB",
        "placeholder": "mongodb://user:password@host:27017/database",
        "description": "Connect to MongoDB or MongoDB Atlas (mongodb+srv://).",
        "requires_extra_creds": False,
    },
    {
        "type": "s3",
        "label": "Amazon S3",
        "placeholder": "s3://your-bucket-name/optional-prefix",
        "description": "Index and search text, JSON, CSV, and PDF files in an S3 bucket.",
        "requires_extra_creds": True,
    },
    {
        "type": "mysql",
        "label": "MySQL / MariaDB",
        "placeholder": "mysql+pymysql://user:password@host:3306/database",
        "description": "Connect to MySQL or MariaDB using a SQLAlchemy connection URL.",
        "requires_extra_creds": False,
    },
    {
        "type": "sqlite",
        "label": "SQLite",
        "placeholder": "sqlite:///path/to/database.db",
        "description": "Inspect a local SQLite database file.",
        "requires_extra_creds": False,
    },
    {
        "type": "redis",
        "label": "Redis",
        "placeholder": "redis://:password@host:6379/0",
        "description": "Scan Redis keyspace metadata and sample key values (read-only).",
        "requires_extra_creds": False,
    },
    {
        "type": "snowflake",
        "label": "Snowflake",
        "placeholder": "snowflake://user:password@account/db/schema?warehouse=wh",
        "description": "Connect to Snowflake via SQLAlchemy driver (if installed).",
        "requires_extra_creds": False,
    },
    {
        "type": "bigquery",
        "label": "BigQuery",
        "placeholder": "bigquery://project-id/dataset",
        "description": "Connect to Google BigQuery via SQLAlchemy driver (if installed).",
        "requires_extra_creds": False,
    },
    {
        "type": "other",
        "label": "Other DB URL",
        "placeholder": "dialect+driver://user:password@host:port/database",
        "description": "Any other SQLAlchemy-compatible database connection URL.",
        "requires_extra_creds": False,
    },
]

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".jsonl", ".log", ".yaml", ".yml", ".sql", ".py", ".xml"}
MAX_S3_OBJECTS_LIST = 50
MAX_S3_FILES_READ = 15
MAX_S3_FILE_BYTES = 256 * 1024
MAX_SQL_TABLES = 25
MAX_SAMPLE_ROWS = 5
MAX_MONGO_COLLECTIONS = 25
MAX_REDIS_KEYS = 40


def detect_source_type(url: str, declared_type: Optional[str] = None) -> str:
    """Detect source_type from explicit declaration or connection URL scheme."""
    cleaned_type = (declared_type or "").strip().lower()
    if cleaned_type and cleaned_type != "other":
        return cleaned_type

    scheme = urlparse((url or "").strip()).scheme.lower()
    if scheme.startswith("postgres"):
        return "postgresql"
    if scheme.startswith("mongodb"):
        return "mongodb"
    if scheme == "s3" or "s3." in (url or "").lower():
        return "s3"
    if scheme.startswith("mysql") or scheme.startswith("mariadb"):
        return "mysql"
    if scheme.startswith("sqlite"):
        return "sqlite"
    if scheme.startswith("redis"):
        return "redis"
    if scheme.startswith("snowflake"):
        return "snowflake"
    if scheme.startswith("bigquery"):
        return "bigquery"
    return cleaned_type or "other"


def derive_source_label(source_type: str, url: str, custom_label: Optional[str] = None) -> str:
    """Create a concise human-readable label for a data source."""
    if custom_label and custom_label.strip():
        return custom_label.strip()[:255]

    parsed = urlparse((url or "").strip())
    if source_type == "s3":
        bucket = parsed.netloc or parsed.path.lstrip("/")
        prefix = parsed.path.strip("/") if parsed.netloc else ""
        return f"S3: {bucket}/{prefix}".rstrip("/") if prefix else f"S3: {bucket or 'bucket'}"

    if source_type == "sqlite":
        return f"SQLite: {parsed.path or url}"

    host = parsed.hostname or "local"
    db_name = parsed.path.lstrip("/")
    prefix = source_type.upper() if source_type in {"sql", "s3"} else source_type.capitalize()
    if db_name:
        return f"{prefix}: {db_name} ({host})"[:255]
    return f"{prefix}: {host}"[:255]


def normalize_sqlalchemy_url(url: str, source_type: str) -> str:
    """Normalize shorthand SQL URLs (postgres://, mysql://) to SQLAlchemy-supported dialects."""
    stripped = (url or "").strip()
    if stripped.startswith("postgres://"):
        return "postgresql://" + stripped[len("postgres://"):]
    if source_type == "mysql" and stripped.startswith("mysql://"):
        return "mysql+pymysql://" + stripped[len("mysql://"):]
    return stripped


def _safe_json_value(value: Any) -> Any:
    """Convert non-JSON-serializable DB values into compact strings."""
    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, str) and len(value) > 400:
            return value[:400] + "..."
        return value
    if isinstance(value, (list, tuple)):
        return [_safe_json_value(v) for v in value[:10]]
    if isinstance(value, dict):
        return {str(k): _safe_json_value(v) for k, v in list(value.items())[:20]}
    return str(value)[:400]


def _build_chunk(chunk_id: str, title: str, text: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """Build a chunk dictionary with an optional embedding vector."""
    return {
        "chunk_id": chunk_id,
        "title": title,
        "text": text,
        "embedding": try_generate_embedding(text[:2000]),
        "metadata": metadata,
    }


def _create_readonly_sql_engine(raw_url: str, source_type: str):
    from sqlalchemy import create_engine

    normalized_url = normalize_sqlalchemy_url(raw_url, source_type)
    connect_args: dict[str, Any] = {}
    execution_options: dict[str, Any] = {}

    if source_type == "postgresql":
        connect_args["connect_timeout"] = 10
        execution_options["postgresql_readonly"] = True
    elif source_type == "mysql":
        connect_args["connect_timeout"] = 10
    elif source_type == "sqlite":
        execution_options["sqlite_raw_colnames"] = False

    engine = create_engine(
        normalized_url,
        pool_pre_ping=True,
        connect_args=connect_args,
        execution_options=execution_options,
    )
    return engine


def _inspect_sql(raw_url: str, source_type: str) -> tuple[str, list[dict[str, Any]]]:
    from sqlalchemy import inspect, text

    engine = _create_readonly_sql_engine(raw_url, source_type)
    chunks: list[dict[str, Any]] = []
    summary_lines: list[str] = []

    try:
        inspector = inspect(engine)
        table_names = inspector.get_table_names()[:MAX_SQL_TABLES]
        if not table_names:
            summary = f"{source_type.upper()} database connected. No tables found."
            chunks.append(
                _build_chunk(
                    chunk_id="schema-empty",
                    title="Database Schema Overview",
                    text=summary,
                    metadata={"source_type": source_type, "kind": "schema"},
                )
            )
            return summary, chunks

        preparer = engine.dialect.identifier_preparer
        with engine.connect() as conn:
            if source_type == "sqlite":
                try:
                    conn.execute(text("PRAGMA query_only = ON"))
                except Exception:
                    pass

            for table_name in table_names:
                columns = inspector.get_columns(table_name)
                pk = inspector.get_pk_constraint(table_name) or {}
                fks = inspector.get_foreign_keys(table_name) or []

                col_desc = ", ".join(
                    f"{col['name']} ({col['type']}{', nullable' if col.get('nullable', True) else ', NOT NULL'})"
                    for col in columns
                )
                pk_cols = pk.get("constrained_columns") or []
                fk_desc = [
                    f"{fk.get('constrained_columns')} -> {fk.get('referred_table')}({fk.get('referred_columns')})"
                    for fk in fks
                ]

                sample_rows: list[dict[str, Any]] = []
                try:
                    quoted_table = preparer.quote(table_name)
                    result = conn.execute(text(f"SELECT * FROM {quoted_table} LIMIT {MAX_SAMPLE_ROWS}"))
                    keys = list(result.keys())
                    for row in result.fetchall():
                        sample_rows.append({k: _safe_json_value(v) for k, v in zip(keys, row)})
                except Exception as sample_exc:
                    sample_rows = [{"sample_error": str(sample_exc)}]

                lines = [
                    f"Table: {table_name}",
                    f"Columns: {col_desc or 'none'}",
                ]
                if pk_cols:
                    lines.append(f"Primary Key: {', '.join(pk_cols)}")
                if fk_desc:
                    lines.append(f"Foreign Keys: {'; '.join(fk_desc)}")
                if sample_rows:
                    lines.append(f"Sample Rows ({len(sample_rows)}): {json.dumps(sample_rows, default=str)}")

                chunk_text = "\n".join(lines)
                summary_lines.append(f"- {table_name}: {', '.join(col['name'] for col in columns[:10])}")
                chunks.append(
                    _build_chunk(
                        chunk_id=f"table:{table_name}",
                        title=f"Table `{table_name}`",
                        text=chunk_text,
                        metadata={
                            "source_type": source_type,
                            "kind": "table",
                            "table_name": table_name,
                            "columns": [col["name"] for col in columns],
                        },
                    )
                )

        summary = f"Connected to {source_type.upper()} ({len(table_names)} tables):\n" + "\n".join(summary_lines)
        return summary, chunks
    finally:
        engine.dispose()


def _inspect_mongodb(raw_url: str) -> tuple[str, list[dict[str, Any]]]:
    from pymongo import MongoClient, ReadPreference

    client = MongoClient(
        raw_url,
        serverSelectionTimeoutMS=8000,
        connectTimeoutMS=8000,
        read_preference=ReadPreference.SECONDARY_PREFERRED,
    )
    chunks: list[dict[str, Any]] = []
    summary_lines: list[str] = []

    try:
        parsed = urlparse(raw_url)
        db_name = parsed.path.lstrip("/").split("?")[0] if parsed.path else ""
        if db_name:
            db_names = [db_name]
        else:
            db_names = [d for d in client.list_database_names() if d not in {"admin", "local", "config"}][:5]

        if not db_names:
            summary = "Connected to MongoDB, but no user databases were found."
            chunks.append(
                _build_chunk(
                    chunk_id="mongo-empty",
                    title="MongoDB Overview",
                    text=summary,
                    metadata={"source_type": "mongodb", "kind": "overview"},
                )
            )
            return summary, chunks

        for target_db_name in db_names:
            target_db = client[target_db_name]
            collections = target_db.list_collection_names()[:MAX_MONGO_COLLECTIONS]
            for coll_name in collections:
                coll = target_db[coll_name]
                docs = list(coll.find().limit(MAX_SAMPLE_ROWS))
                fields: set[str] = set()
                sanitized_docs = []
                for doc in docs:
                    fields.update(str(k) for k in doc.keys())
                    sanitized_docs.append({str(k): _safe_json_value(v) for k, v in doc.items()})

                chunk_text = "\n".join(
                    [
                        f"MongoDB Collection: {target_db_name}.{coll_name}",
                        f"Observed Fields: {', '.join(sorted(fields)) or 'none'}",
                        f"Sample Documents ({len(sanitized_docs)}): {json.dumps(sanitized_docs, default=str)}",
                    ]
                )
                summary_lines.append(f"- {target_db_name}.{coll_name}: {', '.join(sorted(fields)[:10])}")
                chunks.append(
                    _build_chunk(
                        chunk_id=f"mongo:{target_db_name}.{coll_name}",
                        title=f"Collection `{target_db_name}.{coll_name}`",
                        text=chunk_text,
                        metadata={
                            "source_type": "mongodb",
                            "kind": "collection",
                            "database": target_db_name,
                            "collection": coll_name,
                            "fields": sorted(fields),
                        },
                    )
                )

        if not chunks:
            summary = f"Connected to MongoDB ({', '.join(db_names)}), no collections found."
            chunks.append(
                _build_chunk(
                    chunk_id="mongo-no-collections",
                    title="MongoDB Overview",
                    text=summary,
                    metadata={"source_type": "mongodb", "kind": "overview"},
                )
            )
            return summary, chunks

        summary = f"Connected to MongoDB ({len(chunks)} collections):\n" + "\n".join(summary_lines)
        return summary, chunks
    finally:
        client.close()


def _parse_s3_location(raw_url: str, credentials: Optional[dict[str, Any]] = None) -> tuple[str, str, dict[str, Any]]:
    parsed = urlparse((raw_url or "").strip())
    creds = dict(credentials or {})
    qs = parse_qs(parsed.query)

    if parsed.scheme == "s3":
        bucket = parsed.netloc
        prefix = parsed.path.lstrip("/")
    else:
        # Handle https://bucket.s3.region.amazonaws.com/prefix or https://s3.amazonaws.com/bucket/prefix
        host_parts = (parsed.hostname or "").split(".")
        if len(host_parts) >= 3 and host_parts[1] == "s3":
            bucket = host_parts[0]
            prefix = parsed.path.lstrip("/")
        else:
            path_parts = parsed.path.lstrip("/").split("/", 1)
            bucket = path_parts[0] if path_parts else ""
            prefix = path_parts[1] if len(path_parts) > 1 else ""

    for key in ("aws_access_key_id", "aws_secret_access_key", "aws_session_token", "region_name", "endpoint_url"):
        if key not in creds and key in qs and qs[key]:
            creds[key] = qs[key][0]
    if "region" in creds and "region_name" not in creds:
        creds["region_name"] = creds["region"]

    if not bucket:
        raise ValueError("Invalid S3 URL. Expected format: s3://bucket-name/optional-prefix")
    return bucket, prefix, creds


def _extract_s3_object_text(key: str, raw_bytes: bytes) -> str:
    lower_key = key.lower()
    if lower_key.endswith(".pdf"):
        import PyPDF2

        reader = PyPDF2.PdfReader(io.BytesIO(raw_bytes))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return raw_bytes.decode("utf-8", errors="ignore")


def _inspect_s3(raw_url: str, credentials: Optional[dict[str, Any]] = None) -> tuple[str, list[dict[str, Any]]]:
    import boto3
    from botocore.config import Config as BotoConfig

    bucket, prefix, creds = _parse_s3_location(raw_url, credentials)
    client_kwargs: dict[str, Any] = {
        "config": BotoConfig(connect_timeout=8, read_timeout=10, retries={"max_attempts": 2})
    }
    for k in ("aws_access_key_id", "aws_secret_access_key", "aws_session_token", "region_name", "endpoint_url"):
        if creds.get(k):
            client_kwargs[k] = creds[k]

    s3 = boto3.client("s3", **client_kwargs)
    list_kwargs: dict[str, Any] = {"Bucket": bucket, "MaxKeys": MAX_S3_OBJECTS_LIST}
    if prefix:
        list_kwargs["Prefix"] = prefix

    response = s3.list_objects_v2(**list_kwargs)
    contents = response.get("Contents", [])

    if not contents:
        summary = f"Connected to S3 bucket `{bucket}` (prefix `{prefix or '/'}`), no objects found."
        return summary, [
            _build_chunk(
                chunk_id=f"s3-empty:{bucket}",
                title=f"S3 Bucket `{bucket}`",
                text=summary,
                metadata={"source_type": "s3", "kind": "bucket_listing", "bucket": bucket},
            )
        ]

    listing_lines = [f"- {obj['Key']} ({obj.get('Size', 0)} bytes)" for obj in contents]
    chunks: list[dict[str, Any]] = [
        _build_chunk(
            chunk_id=f"s3-listing:{bucket}",
            title=f"S3 Object Listing (`s3://{bucket}/{prefix}`)",
            text=f"S3 Bucket: {bucket}\nPrefix: {prefix or '/'}\nObjects ({len(contents)}):\n" + "\n".join(listing_lines),
            metadata={"source_type": "s3", "kind": "bucket_listing", "bucket": bucket, "prefix": prefix},
        )
    ]

    files_read = 0
    for obj in contents:
        if files_read >= MAX_S3_FILES_READ:
            break
        key = obj["Key"]
        size = obj.get("Size", 0)
        if key.endswith("/") or size == 0 or size > MAX_S3_FILE_BYTES:
            continue
        lower_key = key.lower()
        if not (lower_key.endswith(".pdf") or any(lower_key.endswith(ext) for ext in TEXT_EXTENSIONS)):
            continue

        try:
            obj_resp = s3.get_object(Bucket=bucket, Key=key)
            raw_bytes = obj_resp["Body"].read(MAX_S3_FILE_BYTES)
            extracted = _extract_s3_object_text(key, raw_bytes).strip()
            if not extracted:
                continue
            files_read += 1
            snippet = extracted[:2500]
            chunks.append(
                _build_chunk(
                    chunk_id=f"s3-obj:{key}",
                    title=f"S3 File `{key}`",
                    text=f"S3 Object: s3://{bucket}/{key}\nSize: {size} bytes\nContent:\n{snippet}",
                    metadata={"source_type": "s3", "kind": "s3_object", "bucket": bucket, "key": key},
                )
            )
        except Exception:
            continue

    summary = f"Connected to S3 `s3://{bucket}/{prefix}` ({len(contents)} objects listed, {files_read} readable files indexed)."
    return summary, chunks


def _inspect_redis(raw_url: str) -> tuple[str, list[dict[str, Any]]]:
    import redis

    client = redis.from_url(raw_url, socket_connect_timeout=8, socket_timeout=8, decode_responses=True)
    try:
        client.ping()
        key_entries: list[str] = []
        cursor = 0
        scanned = 0
        while scanned < MAX_REDIS_KEYS:
            cursor, keys = client.scan(cursor=cursor, count=20)
            for key in keys:
                if scanned >= MAX_REDIS_KEYS:
                    break
                scanned += 1
                key_type = client.type(key)
                preview: Any = ""
                if key_type == "string":
                    preview = (client.get(key) or "")[:200]
                elif key_type == "hash":
                    preview = {k: v[:100] for k, v in list(client.hgetall(key).items())[:10]}
                elif key_type == "list":
                    preview = client.lrange(key, 0, 4)
                elif key_type == "set":
                    preview = list(client.smembers(key))[:5]
                elif key_type == "zset":
                    preview = client.zrange(key, 0, 4, withscores=True)
                key_entries.append(f"{key} ({key_type}): {json.dumps(preview, default=str)}")
            if cursor == 0:
                break

        text_body = "Redis Keyspace Sample:\n" + ("\n".join(key_entries) if key_entries else "No keys found.")
        chunks = [
            _build_chunk(
                chunk_id="redis:keyspace",
                title="Redis Keyspace Sample",
                text=text_body,
                metadata={"source_type": "redis", "kind": "keyspace", "key_count": len(key_entries)},
            )
        ]
        summary = f"Connected to Redis ({len(key_entries)} keys sampled)."
        return summary, chunks
    finally:
        client.close()


def inspect_and_index_source(
    source_type: str,
    raw_url: str,
    credentials: Optional[dict[str, Any]] = None,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Connect to the external DB or storage source (read-only), extract schema/metadata & samples,
    and return (schema_summary, indexed_chunks).
    """
    resolved_type = detect_source_type(raw_url, source_type)

    if resolved_type == "mongodb":
        return _inspect_mongodb(raw_url)
    if resolved_type == "s3":
        return _inspect_s3(raw_url, credentials)
    if resolved_type == "redis":
        return _inspect_redis(raw_url)
    if resolved_type in {"postgresql", "mysql", "sqlite", "snowflake", "bigquery", "other"}:
        return _inspect_sql(raw_url, resolved_type)

    raise ValueError(f"Unsupported data source type: {resolved_type}")


def execute_readonly_sql(raw_url: str, source_type: str, sql: str, limit: int = 20) -> list[dict[str, Any]]:
    """Execute a validated read-only SQL query and return up to `limit` rows as dicts."""
    if not is_read_only_sql(sql):
        raise ValueError("Only read-only SELECT / WITH / SHOW / DESCRIBE / EXPLAIN queries are permitted.")

    from sqlalchemy import text

    engine = _create_readonly_sql_engine(raw_url, source_type)
    try:
        with engine.connect() as conn:
            if source_type == "sqlite":
                try:
                    conn.execute(text("PRAGMA query_only = ON"))
                except Exception:
                    pass
            result = conn.execute(text(sql))
            keys = list(result.keys())
            rows = result.fetchmany(limit)
            return [{k: _safe_json_value(v) for k, v in zip(keys, row)} for row in rows]
    finally:
        engine.dispose()


def format_source_metadata(source) -> dict[str, Any]:
    """Serialize a SessionDataSource safely without ever exposing decrypted URLs or secrets."""
    return {
        "id": source.id,
        "session_id": source.session_id,
        "source_type": source.source_type,
        "label": source.label,
        "masked_url": source.masked_url or mask_connection_url(source.masked_url),
        "status": source.status,
        "error_message": source.error_message,
        "schema_summary": source.schema_summary,
        "chunk_count": len(source.indexed_chunks or []),
        "last_indexed_at": source.last_indexed_at.isoformat() if source.last_indexed_at else None,
        "created_at": source.created_at.isoformat() if source.created_at else None,
    }
