"""Skrip setup keamanan database MySQL (Tahap 6A): RBAC, Trigger Audit, dan Enkripsi AES."""

from pathlib import Path
import os

from dotenv import load_dotenv
import mysql.connector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
SECURITY_SQL_PATH = PROJECT_ROOT / "database" / "security.sql"


def parse_sql_statements(sql_text: str) -> list[str]:
    """Pecah file SQL yang memakai direktif DELIMITER menjadi daftar statement valid."""
    statements: list[str] = []
    delimiter = ";"
    buffer: list[str] = []

    for raw_line in sql_text.splitlines():
        stripped = raw_line.strip()

        # Lewati baris kosong dan komentar satu baris di luar blok statement
        if not stripped or stripped.startswith("--"):
            continue

        # Tangani pergantian delimiter (misal DELIMITER $$ dan DELIMITER ;)
        if stripped.upper().startswith("DELIMITER "):
            delimiter = stripped.split(None, 1)[1].strip()
            continue

        buffer.append(raw_line)
        joined = "\n".join(buffer).strip()

        if joined.endswith(delimiter):
            stmt = joined[: -len(delimiter)].strip()
            if stmt:
                statements.append(stmt)
            buffer = []

    # Tangani sisa statement terakhir jika belum ditutup delimiter
    leftover = "\n".join(buffer).strip()
    if leftover:
        statements.append(leftover)

    return statements


def apply_security_sql(conn) -> int:
    """Jalankan seluruh pernyataan di database/security.sql menggunakan koneksi root."""
    sql_text = SECURITY_SQL_PATH.read_text(encoding="utf-8")
    statements = parse_sql_statements(sql_text)

    cursor = conn.cursor()
    executed = 0
    for stmt in statements:
        cursor.execute(stmt)
        # Konsumsi hasil bila ada agar koneksi tetap bersih
        if cursor.with_rows:
            cursor.fetchall()
        executed += 1

    conn.commit()
    cursor.close()
    return executed


def encrypt_and_verify_customer_phones(conn, aes_key: str) -> None:
    """Enkripsi kolom customers.phone_encrypted dengan AES_ENCRYPT dan uji dekripsi 3 sampel."""
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE customers SET phone_encrypted = AES_ENCRYPT(phone, %s)",
        (aes_key,),
    )
    affected = cursor.rowcount
    conn.commit()
    print(f"  [OK] Enkripsi AES selesai diterapkan pada {affected:,} baris tabel customers.")

    # Verifikasi dekripsi pada 3 baris sampel
    cursor.execute(
        """
        SELECT
            customerNumber,
            customerName,
            phone,
            HEX(phone_encrypted) AS phone_hex,
            CAST(AES_DECRYPT(phone_encrypted, %s) AS CHAR) AS phone_decrypted
        FROM customers
        ORDER BY customerNumber ASC
        LIMIT 3
        """,
        (aes_key,),
    )
    rows = cursor.fetchall()
    cursor.close()

    print("\n[Bukti Enkripsi & Dekripsi AES (3 Sampel Pelanggan)]")
    print(f"  {'ID':<7} {'Nama Pelanggan':<24} {'Phone Asli':<22} {'Cipher (HEX, 20 chr)':<22} {'Hasil Dekripsi':<22} {'Status'}")
    print("  " + "-" * 108)
    for cust_no, name, phone, phone_hex, decrypted in rows:
        match_status = "COCOK" if phone == decrypted else "TIDAK COCOK"
        hex_preview = (phone_hex[:18] + "..") if phone_hex and len(phone_hex) > 20 else str(phone_hex)
        print(
            f"  {cust_no:<7} {name[:23]:<24} {phone[:21]:<22} {hex_preview:<22} "
            f"{str(decrypted)[:21]:<22} [{match_status}]"
        )
        if phone != decrypted:
            raise RuntimeError(f"Hasil dekripsi tidak cocok untuk customerNumber={cust_no}!")


def main() -> None:
    """Jalankan konfigurasi keamanan MySQL dan enkripsi kolom sensitif."""
    if not ENV_PATH.exists():
        raise FileNotFoundError(f"File .env tidak ditemukan di {ENV_PATH}")

    load_dotenv(ENV_PATH)

    db_host = os.environ.get("DB_HOST", "localhost")
    db_port = int(os.environ.get("DB_PORT", "3306"))
    db_name = os.environ.get("DB_NAME", "classicmodels_sbd")
    root_user = os.environ.get("DB_ROOT_USER", "root")
    root_pass = os.environ.get("DB_PASS", os.environ.get("DB_ROOT_PASS", ""))
    aes_key = os.environ.get("AES_SECRET_KEY", "")

    if not aes_key:
        raise ValueError("AES_SECRET_KEY belum diatur di file .env")

    print("=" * 76)
    print("TAHAP 6A: SETUP KEAMANAN DATABASE MYSQL (RBAC, TRIGGER AUDIT, ENKRIPSI AES)")
    print("=" * 76)
    print(f"Menghubungkan ke MySQL ({db_host}:{db_port}/{db_name}) sebagai {root_user}...")

    conn = mysql.connector.connect(
        host=db_host,
        port=db_port,
        user=root_user,
        password=root_pass,
        database=db_name,
    )

    try:
        print(f"\n1. Menjalankan {SECURITY_SQL_PATH.name}...")
        stmt_count = apply_security_sql(conn)
        print(f"  [OK] {stmt_count} statement SQL berhasil dijalankan (RBAC, Least Privilege, Trigger Audit).")

        # Tampilkan trigger aktif untuk memastikan semuanya terdaftar
        cur = conn.cursor()
        cur.execute("SHOW TRIGGERS FROM classicmodels_sbd")
        triggers = [row[0] for row in cur.fetchall()]
        cur.close()
        print(f"  [OK] Trigger audit aktif: {', '.join(triggers)}")

        print("\n2. Mengenkripsi kolom sensitif customers.phone_encrypted (AES_ENCRYPT)...")
        encrypt_and_verify_customer_phones(conn, aes_key)

        print("\n" + "=" * 76)
        print("SETUP KEAMANAN TAHAP 6A SELESAI 100%.")
        print("=" * 76)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
