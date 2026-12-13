"""Konfigurasi aplikasi dan koneksi database dari file .env."""

from pathlib import Path
import os

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

# Muat variabel lingkungan dari .env jika tersedia
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_NAME = os.environ.get("DB_NAME", "classicmodels_sbd")
DB_APP_USER = os.environ.get("DB_APP_USER", "app_backend")
DB_APP_PASS = os.environ.get("DB_APP_PASS", "")

AES_SECRET_KEY = os.environ.get("AES_SECRET_KEY", "")
JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-fallback-secret-key")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = 480
DB_POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "20"))

# Pastikan aplikasi tidak pernah berjalan memakai akun root
if DB_APP_USER.strip().lower() == "root":
    raise RuntimeError("Konfigurasi ditolak: aplikasi dilarang memakai akun MySQL root.")
