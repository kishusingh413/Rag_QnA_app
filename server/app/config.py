import os
from dotenv import load_dotenv

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(SERVER_DIR, ".env"))


class Config:
    UPLOAD_FOLDER = os.path.join(SERVER_DIR, "uploads")
    SECRET_KEY = os.getenv("SECRET_KEY", "supersecretkey")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", SECRET_KEY)
    DB_ENCRYPTION_KEY = os.getenv("DB_ENCRYPTION_KEY", "")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "postgresql://user:password@localhost/rag_db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*")
