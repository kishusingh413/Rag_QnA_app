# Document Management, RAG Q&A, and Ask Your DB

This project is a **Flask backend + React/Vite frontend** for a **Document Management, Retrieval-Augmented Generation (RAG) Q&A, and Multi-Database Search ("Ask your DB")** platform. Users can upload PDF documents or connect one or more external database / cloud storage links (PostgreSQL, MongoDB, Amazon S3, MySQL/MariaDB, SQLite, Redis, Snowflake, BigQuery, or other SQLAlchemy URIs) and chat with them inside persistent sessions saved in PostgreSQL.

## 🚀 Features
- **User Authentication**: Registration, login, and profile retrieval using JWT (`Flask-JWT-Extended`).
- **Document Upload & Management**: Upload PDFs, extract text via `PyPDF2`, list, select, and delete documents.
- **Persistent Chat Sessions (Docs & DBs)**: Save both normal Document Chat sessions and Ask-Your-DB sessions in PostgreSQL so any conversation can be reopened and continued later.
- **Ask Your DB (Multi-URL Search)**:
  - Prominent **"Ask your DB"** button in the top navigation bar.
  - Quick-add buttons for **MongoDB**, **PostgreSQL**, **AWS S3**, **MySQL**, **SQLite**, **Redis**, **Snowflake**, **BigQuery**, and **Other DB URLs** — attach multiple sources to a single session.
  - **Encrypted Storage & Read-Only Safety**: Connection URLs and optional S3 credentials are encrypted at rest with Fernet (`cryptography`), masked in API/UI responses, and executed strictly read-only.
  - **Hybrid Retrieval + Optional LLM Synthesis**: Combines `BM25Okapi` lexical scoring and local Hugging Face embeddings (`sentence-transformers/all-MiniLM-L6-v2`), with optional OpenAI answer synthesis when `OPENAI_API_KEY` is configured.

## 🛠️ Technologies Used
- **Backend:** Flask, Flask-Cors, Flask-JWT-Extended, Flask-SQLAlchemy, Flask-Migrate, Gunicorn
- **Frontend:** React 18, Vite, Lucide Icons
- **Database:** PostgreSQL (app persistence) + external connectors (`SQLAlchemy`, `pymongo`, `boto3`, `PyMySQL`, `redis`)
- **Security:** Fernet symmetric encryption (`cryptography`), Werkzeug password hashing, read-only SQL validation
- **Containerization:** Docker, Docker Compose

---

## 📌 Installation & Setup

### 1️⃣ Prerequisites
- **Docker** and **Docker Compose** (or Python 3.10+ and Node 20+ for local runs)
- PostgreSQL database

### 2️⃣ Setup Environment Variables
Copy `.env.example` to `.env` and configure your values:
```env
SECRET_KEY=your_secret_key_here
JWT_SECRET_KEY=your_jwt_secret_key_here
DB_ENCRYPTION_KEY=your_fernet_or_passphrase_key_here
DATABASE_URL=postgresql://postgres:mypassword@db:5432/flaskdb
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_CHAT_MODEL=gpt-4o-mini
CORS_ORIGINS=http://localhost:5173
```

### 3️⃣ Run with Docker Compose
```sh
docker-compose up --build -d
```
- **Frontend UI:** `http://localhost:5173`
- **Backend API:** `http://localhost:4000`

### 4️⃣ Run Frontend Locally
```sh
cd frontend
npm install
npm run dev
```

---

## 🔑 API Endpoints

### 🏠 Authentication
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/register` | User Registration |
| POST | `/login` | User Login (returns JWT) |
| GET | `/profile` | Get Authenticated User Profile |

### 📂 Document Management
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/upload` | Upload a PDF Document |
| GET | `/documents` | List Uploaded PDFs |
| DELETE | `/documents/<id>` | Delete a Document |
| POST | `/select-documents` | Select Documents for `/ask` |
| POST | `/ask` | Legacy single-turn document Q&A |

### 💬 Persistent Chat Sessions & Ask Your DB
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/db-types` | List supported DB & cloud storage types |
| GET | `/sessions` | List saved document and database chat sessions |
| POST | `/sessions` | Create a `document` or `database` chat session |
| GET | `/sessions/<id>` | Get full session details, masked sources & chat history |
| PATCH | `/sessions/<id>` | Rename session or update attached PDFs |
| DELETE | `/sessions/<id>` | Delete a saved chat session |
| POST | `/sessions/<id>/sources` | Add one or more DB/S3 links to a database session |
| POST | `/sessions/<id>/sources/<source_id>/refresh` | Re-inspect & re-index a source |
| DELETE | `/sessions/<id>/sources/<source_id>` | Remove a source from a session |
| POST | `/sessions/<id>/chat` | Send a message in a document or database session |

---

## 📜 License
This project is licensed under the MIT License.
