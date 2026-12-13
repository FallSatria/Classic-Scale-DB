"""Skrip seeding akun awal aplikasi ke tabel app_users menggunakan hash bcrypt."""

from pathlib import Path
import os

import bcrypt
from dotenv import load_dotenv
import mysql.connector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

# Daftar 3 akun awal multi-role (password akan di-hash dengan bcrypt, bukan plaintext)
SEED_ACCOUNTS = [
    ("admin1", "Admin123!", "admin", 1001),
    ("operator1", "Operator123!", "operator", 1014),
    ("manager1", "Manager123!", "manager", 1004),
]


def main() -> None:
    """Isi atau perbarui akun awal di tabel app_users dengan hash bcrypt."""
    load_dotenv(ENV_PATH)

    db_host = os.environ.get("DB_HOST", "localhost")
    db_port = int(os.environ.get("DB_PORT", "3306"))
    db_name = os.environ.get("DB_NAME", "classicmodels_sbd")
    db_user = os.environ.get("DB_APP_USER", "app_backend")
    db_pass = os.environ.get("DB_APP_PASS", "")

    conn = mysql.connector.connect(
        host=db_host,
        port=db_port,
        database=db_name,
        user=db_user,
        password=db_pass,
    )

    try:
        cursor = conn.cursor()
        upsert_sql = """
            INSERT INTO app_users (username, password_hash, role, employeeNumber)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              password_hash = VALUES(password_hash),
              role = VALUES(role),
              employeeNumber = VALUES(employeeNumber)
        """

        for username, plain_password, role, emp_no in SEED_ACCOUNTS:
            hashed = bcrypt.hashpw(
                plain_password.encode("utf-8"),
                bcrypt.gensalt(rounds=12),
            ).decode("utf-8")
            cursor.execute(upsert_sql, (username, hashed, role, emp_no))

        conn.commit()

        # Verifikasi seluruh akun yang tersimpan beserta validasi kecocokan bcrypt
        cursor.execute(
            "SELECT user_id, username, role, employeeNumber, password_hash FROM app_users ORDER BY user_id"
        )
        rows = cursor.fetchall()
        plain_map = {u: p for u, p, _r, _e in SEED_ACCOUNTS}

        print("=" * 78)
        print("SEEDING AKUN APP_USERS (BCRYPT) BERHASIL")
        print("=" * 78)
        print(f"  {'ID':<4} {'Username':<12} {'Role':<10} {'EmpNo':<7} {'Prefix Hash Bcrypt':<28} {'Verifikasi'}")
        print("  " + "-" * 74)
        for user_id, username, role, emp_no, pw_hash in rows:
            ok = bcrypt.checkpw(plain_map[username].encode("utf-8"), pw_hash.encode("utf-8")) if username in plain_map else True
            status = "COCOK" if ok else "GAGAL"
            print(f"  {user_id:<4} {username:<12} {role:<10} {str(emp_no):<7} {pw_hash[:26]:<28} [{status}]")
        print("=" * 78)
        cursor.close()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
