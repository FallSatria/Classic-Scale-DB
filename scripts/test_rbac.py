from pathlib import Path
import os
import sys

from dotenv import load_dotenv
import mysql.connector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

TEST_USERS = {
    "user_admin": "AdminSBD_2026!",
    "user_operator": "OperatorSBD_2026!",
    "user_manager": "ManagerSBD_2026!",
}


def connect_mysql(host: str, port: int, db: str, user: str, password: str):
    return mysql.connector.connect(
        host=host,
        port=port,
        database=db,
        user=user,
        password=password,
        autocommit=True,
    )


def run_check(
    conn,
    description: str,
    sql: str,
    params: tuple | None = None,
    expect_allow: bool = True,
) -> bool:
    cursor = conn.cursor()
    try:
        cursor.execute(sql, params or ())
        info = ""
        if cursor.with_rows:
            rows = cursor.fetchall()
            info = f" (baris kembali: {len(rows)}, sampel: {rows[0] if rows else '-'})"
        else:
            info = f" (baris terpengaruh: {cursor.rowcount})"

        if expect_allow:
            print(f"  [izinkan] {description}{info}")
            return True
        print(f"  [gagal] Seharusnya ditolak, tetapi diizinkan: {description}")
        return False
    except mysql.connector.Error as err:
        if not expect_allow:
            print(f"  [tolak]   {description}")
            print(f"            MySQL ({err.errno}): {err.msg}")
            return True
        print(f"  [gagal] Seharusnya diizinkan, tetapi ditolak: {description}")
        print(f"          MySQL ({err.errno}): {err.msg}")
        return False
    finally:
        cursor.close()


def main() -> None:
    load_dotenv(ENV_PATH)

    db_host = os.environ.get("DB_HOST", "localhost")
    db_port = int(os.environ.get("DB_PORT", "3306"))
    db_name = os.environ.get("DB_NAME", "classicmodels_sbd")
    app_user = os.environ.get("DB_APP_USER", "app_backend")
    app_pass = os.environ.get("DB_APP_PASS", "")
    root_user = os.environ.get("DB_ROOT_USER", "root")
    root_pass = os.environ.get("DB_PASS", os.environ.get("DB_ROOT_PASS", ""))

    results: list[bool] = []

    print("Pengujian RBAC dua arah, skenario REVOKE, least privilege, dan trigger audit")

    # Ambil sampel ID asli lewat root agar pengujian tetap non-destruktif.
    root_conn = connect_mysql(db_host, db_port, db_name, root_user, root_pass)
    try:
        cur = root_conn.cursor()
        cur.execute("SELECT productCode, quantityInStock FROM products ORDER BY productCode ASC LIMIT 1")
        sample_product_code, original_stock = cur.fetchone()

        cur.execute("SELECT customerNumber, creditLimit FROM customers WHERE customerNumber = 10001")
        sample_customer_no, original_credit = cur.fetchone()
        new_credit_test = float(original_credit or 50000) + 1000.0

        cur.execute("SELECT orderNumber FROM orders ORDER BY orderNumber ASC LIMIT 1")
        sample_order_no = cur.fetchone()[0]
        cur.close()

        print("\nPengujian role: user_admin (role_admin)")
        admin_conn = connect_mysql(db_host, db_port, db_name, "user_admin", TEST_USERS["user_admin"])
        try:
            results.append(run_check(
                admin_conn,
                "SELECT jumlah produk pada tabel products",
                "SELECT COUNT(*) FROM products",
                expect_allow=True,
            ))
            results.append(run_check(
                admin_conn,
                "SELECT tabel audit_logs untuk pemantauan",
                "SELECT COUNT(*) FROM audit_logs",
                expect_allow=True,
            ))
            results.append(run_check(
                admin_conn,
                "Delegasi GRANT SELECT ON products ke user_manager (uji WITH GRANT OPTION)",
                "GRANT SELECT ON classicmodels_sbd.products TO 'user_manager'@'localhost'",
                expect_allow=True,
            ))
            run_check(
                admin_conn,
                "REVOKE ulang grant uji SELECT ON products dari user_manager",
                "REVOKE SELECT ON classicmodels_sbd.products FROM 'user_manager'@'localhost'",
                expect_allow=True,
            )
            results.append(run_check(
                admin_conn,
                "DELETE baris pada audit_logs (dilarang menghapus jejak audit)",
                "DELETE FROM audit_logs LIMIT 1",
                expect_allow=False,
            ))
            results.append(run_check(
                admin_conn,
                "DROP TABLE audit_logs (dilarang operasi DDL DROP)",
                "DROP TABLE audit_logs",
                expect_allow=False,
            ))
        finally:
            admin_conn.close()

        print("\nPengujian role: user_operator (role_operator)")
        op_conn = connect_mysql(db_host, db_port, db_name, "user_operator", TEST_USERS["user_operator"])
        try:
            results.append(run_check(
                op_conn,
                "SELECT jumlah pesanan pada tabel orders",
                "SELECT COUNT(*) FROM orders",
                expect_allow=True,
            ))
            results.append(run_check(
                op_conn,
                "SELECT data pelanggan non-sensitif via View v_customers_public",
                "SELECT customerNumber, customerName, city FROM v_customers_public LIMIT 2",
                expect_allow=True,
            ))
            results.append(run_check(
                op_conn,
                "UPDATE kolom quantityInStock pada products (kolom diizinkan)",
                "UPDATE products SET quantityInStock = %s WHERE productCode = %s",
                (original_stock, sample_product_code),
                expect_allow=True,
            ))
            results.append(run_check(
                op_conn,
                "UPDATE kolom buyPrice pada products (kolom dilarang untuk operator)",
                "UPDATE products SET buyPrice = 99.99 WHERE productCode = %s",
                (sample_product_code,),
                expect_allow=False,
            ))
            results.append(run_check(
                op_conn,
                "DELETE pada tabel master products (dilarang)",
                "DELETE FROM products WHERE productCode = %s",
                (sample_product_code,),
                expect_allow=False,
            ))
            results.append(run_check(
                op_conn,
                "SELECT tabel autentikasi app_users (dilarang)",
                "SELECT * FROM app_users LIMIT 1",
                expect_allow=False,
            ))
        finally:
            op_conn.close()

        print("\nPengujian role: user_manager (role_manager, column-level & view)")
        mgr_conn = connect_mysql(db_host, db_port, db_name, "user_manager", TEST_USERS["user_manager"])
        try:
            results.append(run_check(
                mgr_conn,
                "SELECT View publik v_customers_public (diizinkan)",
                "SELECT customerNumber, customerName, city, country FROM v_customers_public LIMIT 2",
                expect_allow=True,
            ))
            results.append(run_check(
                mgr_conn,
                "SELECT kolom non-sensitif (customerNumber, customerName, city, country) di customers",
                "SELECT customerNumber, customerName, city, country FROM customers LIMIT 2",
                expect_allow=True,
            ))
            results.append(run_check(
                mgr_conn,
                "UPDATE kolom creditLimit pada customers (akses tingkat kolom)",
                "UPDATE customers SET creditLimit = %s WHERE customerNumber = %s",
                (new_credit_test, sample_customer_no),
                expect_allow=True,
            ))
            results.append(run_check(
                mgr_conn,
                "SELECT kolom sensitif phone & phone_encrypted di customers (wajib ditolak)",
                "SELECT customerNumber, phone, phone_encrypted FROM customers LIMIT 1",
                expect_allow=False,
            ))
            results.append(run_check(
                mgr_conn,
                "DELETE pada tabel orders (dilarang)",
                "DELETE FROM orders WHERE orderNumber = %s",
                (sample_order_no,),
                expect_allow=False,
            ))
        finally:
            mgr_conn.close()

        print(f"\nPengujian akun aplikasi least privilege: {app_user}")
        app_conn = connect_mysql(db_host, db_port, db_name, app_user, app_pass)
        try:
            results.append(run_check(
                app_conn,
                "SELECT jumlah baris tabel orders (akses operasional)",
                "SELECT COUNT(*) FROM orders",
                expect_allow=True,
            ))
            results.append(run_check(
                app_conn,
                "SELECT tabel app_users untuk kebutuhan autentikasi aplikasi",
                "SELECT COUNT(*) FROM app_users",
                expect_allow=True,
            ))
            results.append(run_check(
                app_conn,
                "DROP TABLE payments (wajib ditolak - tanpa hak DDL)",
                "DROP TABLE payments",
                expect_allow=False,
            ))
            results.append(run_check(
                app_conn,
                "DELETE pada audit_logs (wajib ditolak - log audit bersifat append-only)",
                "DELETE FROM audit_logs LIMIT 1",
                expect_allow=False,
            ))
        finally:
            app_conn.close()

        print("\nSkenario REVOKE UPDATE(creditLimit) pada role_manager")

        print("  Uji akses sebelum REVOKE (user_manager):")
        mgr_before = connect_mysql(db_host, db_port, db_name, "user_manager", TEST_USERS["user_manager"])
        try:
            results.append(run_check(
                mgr_before,
                "UPDATE customers.creditLimit sebelum REVOKE",
                "UPDATE customers SET creditLimit = %s WHERE customerNumber = %s",
                (original_credit, sample_customer_no),
                expect_allow=True,
            ))
        finally:
            mgr_before.close()

        print("  Eksekusi REVOKE dari koneksi root:")
        cur = root_conn.cursor()
        revoke_sql = "REVOKE UPDATE (creditLimit) ON classicmodels_sbd.customers FROM 'role_manager'"
        cur.execute(revoke_sql)
        cur.execute("FLUSH PRIVILEGES")
        print(f"  [info]    {revoke_sql};")

        print("  Uji ulang sesudah REVOKE (koneksi baru user_manager):")
        mgr_after = connect_mysql(db_host, db_port, db_name, "user_manager", TEST_USERS["user_manager"])
        try:
            results.append(run_check(
                mgr_after,
                "UPDATE customers.creditLimit sesudah REVOKE (wajib ditolak)",
                "UPDATE customers SET creditLimit = %s WHERE customerNumber = %s",
                (new_credit_test, sample_customer_no),
                expect_allow=False,
            ))
        finally:
            mgr_after.close()

        print("  Pulihkan hak UPDATE(creditLimit) pada role_manager:")
        restore_sql = "GRANT UPDATE (creditLimit) ON classicmodels_sbd.customers TO 'role_manager'"
        cur.execute(restore_sql)
        cur.execute("FLUSH PRIVILEGES")
        cur.execute(
            "UPDATE customers SET creditLimit = %s WHERE customerNumber = %s",
            (original_credit, sample_customer_no),
        )
        print(f"  [info]    {restore_sql};")
        cur.close()

        print("\nPengujian trigger audit (UPDATE products -> audit_logs)")
        cur = root_conn.cursor()
        cur.execute("SELECT IFNULL(MAX(log_id), 0) FROM audit_logs")
        prev_max_log_id = cur.fetchone()[0]
        cur.close()

        audit_conn = connect_mysql(db_host, db_port, db_name, app_user, app_pass)
        try:
            results.append(run_check(
                audit_conn,
                f"UPDATE stok produk {sample_product_code} (+5) oleh {app_user}",
                "UPDATE products SET quantityInStock = %s WHERE productCode = %s",
                (original_stock + 5, sample_product_code),
                expect_allow=True,
            ))
            results.append(run_check(
                audit_conn,
                f"Kembalikan stok produk {sample_product_code} ke nilai awal ({original_stock})",
                "UPDATE products SET quantityInStock = %s WHERE productCode = %s",
                (original_stock, sample_product_code),
                expect_allow=True,
            ))
        finally:
            audit_conn.close()

        cur = root_conn.cursor()
        cur.execute(
            """
            SELECT log_id, table_name, action_type, record_id, changed_by, changed_at, details
            FROM audit_logs
            WHERE log_id > %s
            ORDER BY log_id ASC
            """,
            (prev_max_log_id,),
        )
        new_logs = cur.fetchall()
        cur.close()

        if len(new_logs) >= 2:
            results.append(True)
            print(f"  [ok] Trigger mencatat {len(new_logs)} baris baru ke audit_logs:")
            print(f"  {'ID':<5} {'Tabel':<10} {'Aksi':<8} {'Record':<11} {'Changed By':<16} {'Details'}")
            for log_id, tbl, act, rec, by_user, _ts, details in new_logs:
                print(f"  {log_id:<5} {tbl:<10} {act:<8} {rec:<11} {by_user:<16} {details}")
        else:
            results.append(False)
            print("  [gagal] Trigger audit tidak mencatat baris baru.")

        passed = sum(1 for r in results if r)
        total = len(results)
        print(f"\nRingkasan pengujian keamanan: {passed}/{total} skenario sesuai ekspektasi.")

        if passed != total:
            sys.exit(1)
    finally:
        root_conn.close()


if __name__ == "__main__":
    main()
