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

## 📁 Layout

```
Rag_QnA_app/
├── frontend/          React + Vite UI (own package.json and .gitignore)
├── server/            Flask API (own requirements.txt and .gitignore)
│   ├── app/           application package
│   ├── server.py      local entry point (imports app)
│   └── tests/
├── Dockerfile         backend image; copies server/ to /app
├── docker-compose.yml
└── .gitignore         monorepo ignores (in addition to each app folder)
```

Python imports are rooted at `server/`. `server.py`, the tests, and the Docker image all use `from app import ...`. The frontend talks to the API through the Vite `/api` proxy (`frontend/vite.config.js`), which targets `http://localhost:4000` locally and `http://backend:4000` in Compose.

## 📌 Installation & Setup

### 1️⃣ Prerequisites
- **Docker** and **Docker Compose** (or Python 3.10+ and Node 20+ for local runs)
- PostgreSQL database

### 2️⃣ Setup Environment Variables
Copy `server/.env.example` to `server/.env` and configure your values:
```env
SECRET_KEY=your_secret_key_here
JWT_SECRET_KEY=your_jwt_secret_key_here
DB_ENCRYPTION_KEY=your_fernet_or_passphrase_key_here
DATABASE_URL=postgresql://postgres:mypassword@localhost:5432/flaskdb
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_CHAT_MODEL=gpt-4o-mini
CORS_ORIGINS=http://localhost:5173
```
`server/.env` is loaded from the `server/` directory, so it is found whether you start the API from `server/` or from the repository root. Docker Compose overrides `DATABASE_URL` to `postgresql://postgres:mypassword@db:5432/flaskdb`.

### 3️⃣ Run with Docker Compose
From the repository root:
```sh
docker-compose up --build -d
```
- **Frontend UI:** `http://localhost:5173`
- **Backend API:** `http://localhost:4000`

The backend container mounts `./server` at `/app`. The frontend container mounts `./frontend`.

### 4️⃣ Run the Backend Locally
```sh
cd server
python -m pip install -r requirements.txt
python server.py
```
The API listens on `http://localhost:4000`. From the repository root, `python server/server.py` is the same entry point.

### 5️⃣ Run the Frontend Locally
```sh
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Requests to `/api` are proxied to the backend.

### 6️⃣ Run Backend Tests
```sh
cd server
python -m unittest discover -s tests -v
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
