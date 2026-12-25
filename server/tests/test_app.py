import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["DISABLE_LOCAL_EMBEDDINGS"] = "1"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.models import Document, Embedding, SessionDataSource, User, db  # noqa: E402
from app.security import (  # noqa: E402
    decrypt_secret,
    encrypt_secret,
    is_read_only_sql,
    mask_connection_url,
)


class RagAppTestCase(unittest.TestCase):
    def test_upload_folder_is_anchored_to_server_directory(self):
        self.assertEqual(Path(Config.UPLOAD_FOLDER), PROJECT_ROOT / "uploads")

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.app_db_path = os.path.join(self.tmpdir.name, "app_test.db")
        self.external_sqlite_1 = os.path.join(self.tmpdir.name, "external_orders.db")
        self.external_sqlite_2 = os.path.join(self.tmpdir.name, "external_inventory.db")
        self._create_sample_sqlite(
            self.external_sqlite_1,
            "CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, city TEXT)",
            "INSERT INTO customers (name, city) VALUES ('Acme Corp', 'Austin'), ('Beta LLC', 'Seattle')",
        )
        self._create_sample_sqlite(
            self.external_sqlite_2,
            "CREATE TABLE warehouses (id INTEGER PRIMARY KEY, region TEXT, stock_units INTEGER)",
            "INSERT INTO warehouses (region, stock_units) VALUES ('US-West', 420), ('EU-Central', 310)",
        )

        self.app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.app_db_path}",
                "SECRET_KEY": "test-secret-key-with-sufficient-length",
                "JWT_SECRET_KEY": "test-jwt-secret-with-32-plus-bytes!",
                "DB_ENCRYPTION_KEY": "test-db-encryption-passphrase",
                "UPLOAD_FOLDER": os.path.join(self.tmpdir.name, "uploads"),
                "OPENAI_API_KEY": "",
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

        self.client.post("/register", json={"username": "alice", "password": "secret"})
        login_res = self.client.post("/login", json={"username": "alice", "password": "secret"})
        self.token = login_res.get_json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _create_sample_sqlite(self, path, ddl, dml):
        conn = sqlite3.connect(path)
        cur = conn.cursor()
        cur.execute(ddl)
        cur.execute(dml)
        conn.commit()
        conn.close()

    def test_security_helpers(self):
        with self.app.app_context():
            raw = "postgresql://admin:supersecret@db.internal:5432/analytics?password=leak"
            enc = encrypt_secret(raw)
            self.assertNotEqual(enc, raw)
            self.assertEqual(decrypt_secret(enc), raw)
            masked = mask_connection_url(raw)
            self.assertNotIn("supersecret", masked)
            self.assertNotIn("leak", masked)
            self.assertIn("****", masked)

        self.assertTrue(is_read_only_sql("SELECT * FROM customers LIMIT 5"))
        self.assertTrue(is_read_only_sql("WITH x AS (SELECT 1) SELECT * FROM x"))
        self.assertFalse(is_read_only_sql("DELETE FROM customers"))
        self.assertFalse(is_read_only_sql("SELECT 1; DROP TABLE customers"))
        self.assertFalse(is_read_only_sql("UPDATE customers SET name='bad'"))

    def test_db_types_endpoint(self):
        res = self.client.get("/db-types")
        self.assertEqual(res.status_code, 200)
        types = {item["type"] for item in res.get_json()["db_types"]}
        self.assertTrue({"postgresql", "mongodb", "s3", "mysql", "sqlite", "redis", "snowflake", "bigquery"}.issubset(types))

    def test_multi_source_database_session_and_persistence(self):
        url1 = f"sqlite:///{self.external_sqlite_1}"
        url2 = f"sqlite:///{self.external_sqlite_2}"
        create_res = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "session_type": "database",
                "title": "Orders & Inventory Session",
                "sources": [{"source_type": "sqlite", "url": url1, "label": "Orders DB"}],
            },
        )
        self.assertEqual(create_res.status_code, 201)
        session_id = create_res.get_json()["session"]["id"]

        # Add a second source to the same session
        add_res = self.client.post(
            f"/sessions/{session_id}/sources",
            headers=self.headers,
            json={"sources": [{"source_type": "sqlite", "url": url2, "label": "Inventory DB"}]},
        )
        self.assertEqual(add_res.status_code, 201)
        sources = add_res.get_json()["session"]["sources"]
        self.assertEqual(len(sources), 2)

        with self.app.app_context():
            stored = SessionDataSource.query.filter_by(session_id=session_id).all()
            self.assertEqual(len(stored), 2)
            for item in stored:
                self.assertNotEqual(item.encrypted_url, url1)
                self.assertNotEqual(item.encrypted_url, url2)

        # Query spanning the second attached DB
        chat_res = self.client.post(
            f"/sessions/{session_id}/chat",
            headers=self.headers,
            json={"question": "How many stock_units are in US-West warehouses?"},
        )
        self.assertEqual(chat_res.status_code, 200)
        self.assertIn("warehouses", chat_res.get_json()["assistant_message"]["content"].lower())

        # Direct read-only SQL execution
        sql_res = self.client.post(
            f"/sessions/{session_id}/chat",
            headers=self.headers,
            json={"question": "SELECT name, city FROM customers"},
        )
        self.assertEqual(sql_res.status_code, 200)
        self.assertIn("Acme Corp", sql_res.get_json()["assistant_message"]["content"])

        # Refresh & delete source
        source2_id = sources[1]["id"]
        refresh_res = self.client.post(
            f"/sessions/{session_id}/sources/{source2_id}/refresh",
            headers=self.headers,
        )
        self.assertEqual(refresh_res.status_code, 200)
        self.assertEqual(refresh_res.get_json()["source"]["status"], "connected")

        del_src_res = self.client.delete(
            f"/sessions/{session_id}/sources/{source2_id}",
            headers=self.headers,
        )
        self.assertEqual(del_src_res.status_code, 200)
        self.assertEqual(len(del_src_res.get_json()["session"]["sources"]), 1)

        # Re-open session later and confirm saved history
        get_res = self.client.get(f"/sessions/{session_id}", headers=self.headers)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(len(get_res.get_json()["session"]["messages"]), 4)

    @patch("boto3.client")
    @patch("pymongo.MongoClient")
    def test_mocked_mongodb_and_s3_connectors(self, mock_mongo_cls, mock_boto_client):
        # Mock MongoDB
        mock_mongo = MagicMock()
        mock_db = MagicMock()
        mock_db.list_collection_names.return_value = ["events"]
        mock_db.__getitem__.return_value.find.return_value.limit.return_value = [
            {"_id": "1", "event": "signup", "plan": "pro"}
        ]
        mock_mongo.__getitem__.return_value = mock_db
        mock_mongo_cls.return_value = mock_mongo

        # Mock S3
        mock_s3 = MagicMock()
        mock_s3.list_objects_v2.return_value = {
            "Contents": [{"Key": "reports/q4.txt", "Size": 42}]
        }
        mock_s3.get_object.return_value = {
            "Body": io.BytesIO(b"Q4 revenue grew 32 percent year over year.")
        }
        mock_boto_client.return_value = mock_s3

        create_res = self.client.post(
            "/sessions",
            headers=self.headers,
            json={
                "session_type": "database",
                "sources": [
                    {"source_type": "mongodb", "url": "mongodb://user:pass123@localhost:27017/appdb"},
                    {"source_type": "s3", "url": "s3://company-reports/reports"},
                ],
            },
        )
        self.assertEqual(create_res.status_code, 201)
        sess = create_res.get_json()["session"]
        self.assertEqual(len(sess["sources"]), 2)
        self.assertTrue(all(s["status"] == "connected" for s in sess["sources"]))
        self.assertNotIn("pass123", sess["sources"][0]["masked_url"])

        ask_res = self.client.post(
            f"/sessions/{sess['id']}/chat",
            headers=self.headers,
            json={"question": "What was Q4 revenue growth?"},
        )
        self.assertEqual(ask_res.status_code, 200)
        self.assertIn("32 percent", ask_res.get_json()["assistant_message"]["content"])

    def test_document_chat_session_and_isolation(self):
        with self.app.app_context():
            user = User.query.filter_by(username="alice").first()
            doc = Document(
                user_id=user.id,
                title="Company Handbook.pdf",
                content="Employees receive 20 days of paid time off and remote work stipends.",
                file_path=None,
            )
            db.session.add(doc)
            db.session.flush()
            db.session.add(Embedding(document_id=doc.id, embedding=[]))
            db.session.commit()
            doc_id = doc.id

        # Second user should not be able to select Alice's document
        self.client.post("/register", json={"username": "bob", "password": "secret"})
        bob_token = self.client.post("/login", json={"username": "bob", "password": "secret"}).get_json()["access_token"]
        bob_res = self.client.post(
            "/select-documents",
            headers={"Authorization": f"Bearer {bob_token}"},
            json={"document_ids": [doc_id]},
        )
        self.assertEqual(bob_res.status_code, 404)

        create_res = self.client.post(
            "/sessions",
            headers=self.headers,
            json={"session_type": "document", "document_ids": [doc_id]},
        )
        self.assertEqual(create_res.status_code, 201)
        session_id = create_res.get_json()["session"]["id"]

        chat_res = self.client.post(
            f"/sessions/{session_id}/chat",
            headers=self.headers,
            json={"question": "How many days of paid time off do employees get?"},
        )
        self.assertEqual(chat_res.status_code, 200)
        self.assertIn("20 days", chat_res.get_json()["assistant_message"]["content"])

        # Delete session & document
        self.assertEqual(self.client.delete(f"/sessions/{session_id}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.delete(f"/documents/{doc_id}", headers=self.headers).status_code, 200)


if __name__ == "__main__":
    unittest.main()
