"""Simulasi Tahap 5: Full Backup, Bencana (DELETE tanpa WHERE), dan PITR pada classicmodels_sbd."""

from datetime import date, datetime
from pathlib import Path
import glob
import os
import re
import shutil
import subprocess
import time

from dotenv import load_dotenv
import mysql.connector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
BACKUPS_DIR = PROJECT_ROOT / "backups"
FULL_BACKUP_PATH = BACKUPS_DIR / "full_backup.sql"

TARGET_TABLES = ["payments", "orders", "orderdetails", "products", "customers"]
NEW_PAYMENT_ROWS = [
    (10001, "PITR_NEW_001", date(2026, 12, 13), 1250.50),
    (10002, "PITR_NEW_002", date(2026, 12, 13), 2480.00),
    (10003, "PITR_NEW_003", date(2026, 12, 13), 975.25),
    (10004, "PITR_NEW_004", date(2026, 12, 13), 3190.75),
    (10005, "PITR_NEW_005", date(2026, 12, 13), 1845.00),
]


def load_db_config() -> dict:
    """Muat konfigurasi koneksi root MySQL dari .env dengan nilai default lokal."""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)

    return {
        "host": os.environ.get("DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "database": os.environ.get("DB_NAME", "classicmodels_sbd"),
        "user": os.environ.get("DB_ROOT_USER", "root"),
        "password": os.environ.get("DB_ROOT_PASS") or os.environ.get("DB_PASS") or "root",
    }


def open_connection(cfg: dict):
    """Buka koneksi MySQL baru dengan autocommit nonaktif agar transaksi terkontrol."""
    return mysql.connector.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
    )


def detect_mysql_binaries(conn) -> dict[str, Path]:
    """Deteksi otomatis lokasi mysqldump.exe, mysql.exe, dan mysqlbinlog.exe."""
    needed = ("mysqldump.exe", "mysql.exe", "mysqlbinlog.exe")
    found: dict[str, Path] = {}

    # 1. Cek langsung di PATH sistem
    for exe in needed:
        hit = shutil.which(exe) or shutil.which(exe.replace(".exe", ""))
        if hit:
            found[exe] = Path(hit)

    if len(found) == len(needed):
        return found

    # 2. Cari di direktori instalasi MySQL lokal & Laragon
    candidate_dirs: list[Path] = []
    cur = conn.cursor()
    cur.execute("SHOW VARIABLES LIKE 'basedir'")
    row = cur.fetchone()
    cur.close()
    if row and row[1]:
        candidate_dirs.append(Path(row[1]) / "bin")

    patterns = [
        r"C:\laragon\bin\mysql\*\bin",
        r"D:\laragon\bin\mysql\*\bin",
        r"D:\mysql-*\*\bin",
        r"D:\mysql-*\bin",
        r"C:\Program Files\MySQL\*\bin",
    ]
    for pat in patterns:
        for matched in sorted(glob.glob(pat), reverse=True):
            candidate_dirs.append(Path(matched))

    for d in candidate_dirs:
        for exe in needed:
            if exe not in found and (d / exe).is_file():
                found[exe] = d / exe

    missing = [exe for exe in needed if exe not in found]
    if missing:
        raise FileNotFoundError(
            f"Binary MySQL tidak ditemukan: {', '.join(missing)}. "
            "Pastikan folder bin MySQL terdaftar di PATH atau Laragon."
        )
    return found


def get_binlog_info(conn) -> dict:
    """Ambil konfigurasi binary log aktif dan status posisi terkini (MySQL 9.x)."""
    cur = conn.cursor()
    cur.execute("SHOW VARIABLES LIKE 'log_bin'")
    log_bin_row = cur.fetchone()
    if not log_bin_row or str(log_bin_row[1]).upper() != "ON":
        cur.close()
        raise RuntimeError("Binary logging (log_bin) belum aktif di MySQL.")

    cur.execute("SHOW VARIABLES LIKE 'log_bin_basename'")
    basename_row = cur.fetchone()
    cur.execute("SHOW VARIABLES LIKE 'gtid_mode'")
    gtid_row = cur.fetchone()
    cur.execute("SHOW VARIABLES LIKE 'binlog_format'")
    fmt_row = cur.fetchone()
    cur.execute("SHOW BINARY LOG STATUS")
    status_row = cur.fetchone()
    cur.close()

    if not status_row:
        raise RuntimeError("SHOW BINARY LOG STATUS tidak mengembalikan data.")

    basename = Path(basename_row[1])
    active_file = status_row[0]
    return {
        "log_bin_basename": str(basename),
        "binlog_dir": str(basename.parent),
        "file": active_file,
        "full_path": str(basename.parent / active_file),
        "position": int(status_row[1]),
        "executed_gtid_set": status_row[4] if len(status_row) > 4 else "",
        "gtid_mode": str(gtid_row[1]).upper() if gtid_row else "OFF",
        "binlog_format": str(fmt_row[1]).upper() if fmt_row else "UNKNOWN",
    }


def collect_table_metrics(conn) -> dict[str, dict]:
    """Hitung SELECT COUNT(*) dan CHECKSUM TABLE untuk seluruh tabel verifikasi."""
    metrics: dict[str, dict] = {}
    cur = conn.cursor()

    for tbl in TARGET_TABLES:
        cur.execute(f"SELECT COUNT(*) FROM `{tbl}`")
        metrics[tbl] = {"count": int(cur.fetchone()[0]), "checksum": None}

    tbl_list = ", ".join(f"`{t}`" for t in TARGET_TABLES)
    cur.execute(f"CHECKSUM TABLE {tbl_list}")
    for tbl_full, checksum in cur.fetchall():
        short_name = tbl_full.split(".")[-1]
        if short_name in metrics:
            metrics[short_name]["checksum"] = int(checksum) if checksum is not None else None

    cur.close()
    return metrics


def parse_dump_binlog_header(dump_path: Path) -> tuple[str, int]:
    """Baca nama file binlog dan posisi awal dari komentar CHANGE REPLICATION SOURCE TO."""
    pattern = re.compile(
        r"CHANGE\s+(?:REPLICATION\s+SOURCE|MASTER)\s+TO\s+"
        r"(?:SOURCE|MASTER)_LOG_FILE='([^']+)',\s*(?:SOURCE|MASTER)_LOG_POS=(\d+)"
    )
    with dump_path.open("r", encoding="utf-8", errors="ignore") as f:
        for _ in range(120):
            line = f.readline()
            if not line:
                break
            match = pattern.search(line)
            if match:
                return match.group(1), int(match.group(2))

    raise RuntimeError(
        f"Header CHANGE REPLICATION SOURCE TO tidak ditemukan di {dump_path}. "
        "Pastikan mysqldump dijalankan dengan --source-data=2."
    )


def make_mysql_env(password: str) -> dict:
    """Siapkan environment subprocess dengan MYSQL_PWD agar tidak muncul warning CLI."""
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    return env


def copy_active_binlog(
    bins: dict[str, Path],
    cfg: dict,
    binlog_dir: str,
    binlog_file: str,
) -> tuple[Path, str]:
    """Salin file binlog aktif ke folder backups/ agar aman selama proses restore."""
    src_path = Path(binlog_dir) / binlog_file
    dst_path = BACKUPS_DIR / binlog_file

    if dst_path.exists():
        dst_path.unlink()

    # Utamakan salin langsung dari direktori data MySQL bila terbaca
    try:
        shutil.copy2(src_path, dst_path)
        return dst_path, f'Copy-Item "{src_path}" "{dst_path}"'
    except OSError:
        # Fallback resmi MySQL: tarik file binlog biner mentah lewat mysqlbinlog --raw
        prefix = str(BACKUPS_DIR) + os.sep
        cmd = [
            str(bins["mysqlbinlog.exe"]),
            "--read-from-remote-server",
            f"--host={cfg['host']}",
            f"--port={cfg['port']}",
            f"--user={cfg['user']}",
            "--raw",
            f"--result-file={prefix}",
            binlog_file,
        ]
        res = subprocess.run(
            cmd,
            env=make_mysql_env(cfg["password"]),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not dst_path.exists():
            raise RuntimeError(f"Gagal menyalin binary log: {res.stderr.strip()}")
        display_cmd = (
            f'"{bins["mysqlbinlog.exe"]}" --read-from-remote-server '
            f'--host={cfg["host"]} --port={cfg["port"]} --user={cfg["user"]} -p '
            f'--raw --result-file="{prefix}" {binlog_file}'
        )
        return dst_path, display_cmd


def find_stop_position_before_delete(
    conn,
    binlog_file: str,
    start_pos: int,
    db_name: str,
) -> tuple[int, dict]:
    """Temukan posisi binlog tepat sebelum transaksi DELETE FROM payments."""
    cur = conn.cursor()
    cur.execute(f"SHOW BINLOG EVENTS IN '{binlog_file}' FROM {start_pos}")
    events = cur.fetchall()
    cur.close()

    tx_start_pos: int | None = None
    last_table_map = ""
    target_table = f"{db_name}.payments".lower()

    for log_name, pos, event_type, _server_id, end_log_pos, info in events:
        pos = int(pos)
        end_log_pos = int(end_log_pos)
        etype = str(event_type)
        info_str = str(info or "")

        # Tandai awal setiap transaksi (Gtid atau BEGIN)
        if etype in ("Gtid", "Anonymous_Gtid"):
            tx_start_pos = pos
        elif etype == "Query" and info_str.strip().upper() == "BEGIN":
            if tx_start_pos is None:
                tx_start_pos = pos
        elif etype == "Xid":
            tx_start_pos = None
            last_table_map = ""
        elif etype == "Table_map":
            m_tbl = re.search(r"\(([^)]+)\)", info_str)
            if m_tbl:
                last_table_map = m_tbl.group(1).strip().lower()
        elif etype.startswith("Delete_rows") and last_table_map == target_table:
            stop_pos = tx_start_pos if tx_start_pos is not None else pos
            return stop_pos, {
                "log_name": log_name,
                "delete_event_pos": pos,
                "delete_event_type": etype,
                "tx_start_pos": stop_pos,
                "info": info_str,
            }
        elif etype == "Query" and "DELETE" in info_str.upper() and "PAYMENTS" in info_str.upper():
            stop_pos = tx_start_pos if tx_start_pos is not None else pos
            return stop_pos, {
                "log_name": log_name,
                "delete_event_pos": pos,
                "delete_event_type": etype,
                "tx_start_pos": stop_pos,
                "info": info_str,
            }

    raise RuntimeError(
        f"Event DELETE pada {db_name}.payments tidak ditemukan di {binlog_file} mulai posisi {start_pos}."
    )


def verify_binlog_slice_content(
    bins: dict[str, Path],
    copied_binlog: Path,
    start_pos: int,
    stop_pos: int,
    db_name: str,
) -> tuple[int, int]:
    """Pastikan potongan binlog PITR memuat 5 INSERT baru dan 0 DELETE payments."""
    cmd = [
        str(bins["mysqlbinlog.exe"]),
        "--base64-output=decode-rows",
        "-v",
        f"--database={db_name}",
        f"--start-position={start_pos}",
        f"--stop-position={stop_pos}",
        str(copied_binlog),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Gagal memverifikasi isi binlog: {res.stderr.strip()}")

    decoded = res.stdout
    insert_hits = len(re.findall(r"PITR_NEW_00[1-5]", decoded))
    delete_hits = len(re.findall(rf"### DELETE FROM `{re.escape(db_name)}`\.`payments`", decoded))
    return insert_hits, delete_hits


def print_metrics_table(title: str, metrics: dict[str, dict]) -> None:
    """Cetak tabel COUNT(*) dan CHECKSUM TABLE secara rapi."""
    print(f"\n[{title}]")
    print(f"  {'Tabel':<16} {'COUNT(*)':>14} {'CHECKSUM TABLE':>18}")
    print("  " + "-" * 50)
    for tbl in TARGET_TABLES:
        m = metrics[tbl]
        print(f"  {tbl:<16} {m['count']:>14,} {str(m['checksum']):>18}")


def main() -> None:
    """Jalankan seluruh simulasi Tahap 5 (Backup -> Perubahan -> Bencana -> PITR -> Verifikasi)."""
    cfg = load_db_config()
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 84)
    print("TAHAP 5: BACKUP, SIMULASI BENCANA, DAN POINT-IN-TIME RECOVERY (PITR)")
    print("=" * 84)

    # 1. Deteksi binary MySQL & status binary log aktif
    conn = open_connection(cfg)
    try:
        bins = detect_mysql_binaries(conn)
        binlog_init = get_binlog_info(conn)

        print("\n[1] DETEKSI ENVIRONMENT & BINARY LOG")
        print(f"  mysqldump   : {bins['mysqldump.exe']}")
        print(f"  mysql       : {bins['mysql.exe']}")
        print(f"  mysqlbinlog : {bins['mysqlbinlog.exe']}")
        print(f"  log_bin_basename : {binlog_init['log_bin_basename']}")
        print(f"  Binlog aktif     : {binlog_init['file']} (posisi {binlog_init['position']})")
        print(f"  Format / GTID    : {binlog_init['binlog_format']} / gtid_mode={binlog_init['gtid_mode']}")
        print(f"  Folder backup    : {BACKUPS_DIR}")

        # Bersihkan sisa data simulasi terdahulu (jika skrip dijalankan ulang) sebelum Full Backup
        cur = conn.cursor()
        cur.execute("DELETE FROM payments WHERE checkNumber LIKE 'PITR_NEW_%'")
        cleaned = cur.rowcount
        conn.commit()
        cur.close()
        if cleaned > 0:
            print(f"  [Info] Membersihkan {cleaned} baris PITR_NEW_% sisa simulasi sebelumnya sebelum Full Backup.")
    finally:
        conn.close()

    # 2a. FULL BACKUP
    print("\n" + "-" * 84)
    print("[2a] FULL BACKUP (mysqldump --single-transaction --routines --triggers --source-data=2)")
    print("-" * 84)

    dump_cmd = [
        str(bins["mysqldump.exe"]),
        f"--host={cfg['host']}",
        f"--port={cfg['port']}",
        f"--user={cfg['user']}",
        "--single-transaction",
        "--routines",
        "--triggers",
        "--source-data=2",
        "--default-character-set=utf8mb4",
    ]
    if binlog_init["gtid_mode"] == "ON":
        # Hindari error GTID_PURGED overlap saat restore di server yang sama
        dump_cmd.append("--set-gtid-purged=OFF")
    dump_cmd.append(cfg["database"])

    print("  Perintah:")
    print(f"    {' '.join(dump_cmd)} > \"{FULL_BACKUP_PATH}\"")

    t_dump_start = time.perf_counter()
    with FULL_BACKUP_PATH.open("wb") as dump_out:
        res = subprocess.run(
            dump_cmd,
            stdout=dump_out,
            stderr=subprocess.PIPE,
            env=make_mysql_env(cfg["password"]),
            check=False,
        )
    dump_elapsed = time.perf_counter() - t_dump_start
    if res.returncode != 0:
        raise RuntimeError(f"Full backup gagal: {res.stderr.decode('utf-8', errors='replace')}")

    dump_size_mb = FULL_BACKUP_PATH.stat().st_size / (1024 * 1024)
    start_binlog_file, start_binlog_pos = parse_dump_binlog_header(FULL_BACKUP_PATH)

    print(f"  File dump        : {FULL_BACKUP_PATH}")
    print(f"  Ukuran file      : {dump_size_mb:.2f} MB ({FULL_BACKUP_PATH.stat().st_size:,} bytes)")
    print(f"  Lama proses      : {dump_elapsed:.2f} detik")
    print(f"  Header binlog    : SOURCE_LOG_FILE='{start_binlog_file}', SOURCE_LOG_POS={start_binlog_pos}")

    # 2b. PERUBAHAN PASCA FULL BACKUP (5 BARIS BARU DI PAYMENTS)
    print("\n" + "-" * 84)
    print("[2b] TRANSAKSI BARU PASCA FULL BACKUP (5 BARIS PITR_NEW_001..005)")
    print("-" * 84)

    conn = open_connection(cfg)
    try:
        cur = conn.cursor()
        ts_before_insert = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.executemany(
            """
            INSERT INTO payments (customerNumber, checkNumber, paymentDate, amount)
            VALUES (%s, %s, %s, %s)
            """,
            NEW_PAYMENT_ROWS,
        )
        conn.commit()
        ts_after_insert = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.close()

        binlog_after_insert = get_binlog_info(conn)
        metrics_before = collect_table_metrics(conn)

        print(f"  Waktu INSERT     : {ts_before_insert} s/d {ts_after_insert}")
        print("  Baris disisipkan : PITR_NEW_001, PITR_NEW_002, PITR_NEW_003, PITR_NEW_004, PITR_NEW_005")
        print(f"  Binlog saat ini  : {binlog_after_insert['file']} (posisi {binlog_after_insert['position']})")
        print_metrics_table("SNAPSHOT SEBELUM BENCANA", metrics_before)
    finally:
        conn.close()

    # 2c. SIMULASI BENCANA (DELETE FROM payments TANPA WHERE)
    print("\n" + "-" * 84)
    print("[2c] SIMULASI BENCANA: DELETE FROM payments (TANPA WHERE)")
    print("-" * 84)

    conn = open_connection(cfg)
    try:
        disaster_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.cursor()
        cur.execute("DELETE FROM payments")
        deleted_rows = cur.rowcount
        conn.commit()

        cur.execute("SELECT COUNT(*) FROM payments")
        payments_after_disaster = int(cur.fetchone()[0])
        cur.close()

        binlog_after_disaster = get_binlog_info(conn)

        print(f"  Waktu bencana    : {disaster_time}")
        print("  Perintah bencana : DELETE FROM payments;")
        print(f"  Baris terhapus   : {deleted_rows:,}")
        print(f"  COUNT payments   : {payments_after_disaster} (seluruh data payments hilang)")
        print(f"  Binlog pasca DEL : {binlog_after_disaster['file']} (posisi {binlog_after_disaster['position']})")

        if payments_after_disaster != 0:
            raise RuntimeError("Simulasi bencana gagal: tabel payments tidak kosong.")

        # Amankan salinan binlog aktif ke backups/ sebelum proses restore
        if binlog_after_disaster["file"] != start_binlog_file:
            raise RuntimeError(
                f"File binlog berotasi dari {start_binlog_file} ke {binlog_after_disaster['file']} saat simulasi."
            )

        copied_binlog_path, copy_cmd_str = copy_active_binlog(
            bins, cfg, binlog_after_disaster["binlog_dir"], start_binlog_file
        )
        print(f"  Salinan binlog   : {copied_binlog_path} ({copied_binlog_path.stat().st_size:,} bytes)")
        print(f"  Perintah salin   : {copy_cmd_str}")

        # Cari posisi tepat sebelum transaksi DELETE FROM payments
        stop_pos, del_meta = find_stop_position_before_delete(
            conn, start_binlog_file, start_binlog_pos, cfg["database"]
        )
        insert_hits, delete_hits = verify_binlog_slice_content(
            bins, copied_binlog_path, start_binlog_pos, stop_pos, cfg["database"]
        )

        print(f"  Event DELETE     : pos={del_meta['delete_event_pos']} ({del_meta['delete_event_type']})")
        print(f"  Rentang PITR     : --start-position={start_binlog_pos} --stop-position={stop_pos}")
        print(f"  Audit decode     : {insert_hits} baris PITR_NEW ditemukan, {delete_hits} event DELETE payments")
        if insert_hits != 5 or delete_hits != 0:
            raise RuntimeError(
                f"Rentang binlog tidak sesuai (insert_hits={insert_hits}, delete_hits={delete_hits})."
            )
    finally:
        conn.close()

    # 2d. RECOVERY + PITR (PENGUKURAN RTO AKTUAL)
    print("\n" + "-" * 84)
    print("[2d] RECOVERY FULL BACKUP + REPLAY BINLOG PITR (PENGUKURAN RTO AKTUAL)")
    print("-" * 84)

    t_rto_start = time.perf_counter()

    # Langkah 1: Restore Full Backup
    restore_cmd = [
        str(bins["mysql.exe"]),
        f"--host={cfg['host']}",
        f"--port={cfg['port']}",
        f"--user={cfg['user']}",
        "--default-character-set=utf8mb4",
        cfg["database"],
    ]
    print("  1) Restore Full Backup:")
    print(f"     {' '.join(restore_cmd)} < \"{FULL_BACKUP_PATH}\"")

    t_restore_start = time.perf_counter()
    with FULL_BACKUP_PATH.open("rb") as dump_in:
        res_restore = subprocess.run(
            restore_cmd,
            stdin=dump_in,
            stderr=subprocess.PIPE,
            env=make_mysql_env(cfg["password"]),
            check=False,
        )
    restore_elapsed = time.perf_counter() - t_restore_start
    if res_restore.returncode != 0:
        raise RuntimeError(f"Restore full backup gagal: {res_restore.stderr.decode('utf-8', errors='replace')}")
    print(f"     Selesai dalam : {restore_elapsed:.2f} detik ({restore_elapsed / 60:.2f} menit)")

    # Langkah 2: Replay Binary Log dari start_pos sampai stop_pos
    binlog_replay_cmd = [
        str(bins["mysqlbinlog.exe"]),
        f"--database={cfg['database']}",
        f"--start-position={start_binlog_pos}",
        f"--stop-position={stop_pos}",
    ]
    if binlog_init["gtid_mode"] == "ON":
        # Lewati GTID lama agar transaksi tidak di-skip oleh server yang sama
        binlog_replay_cmd.append("--skip-gtids")
    binlog_replay_cmd.append(str(copied_binlog_path))

    print("  2) Replay Binary Log (PITR):")
    print(f"     {' '.join(binlog_replay_cmd)} | {' '.join(restore_cmd)}")

    t_pitr_start = time.perf_counter()
    p_binlog = subprocess.Popen(
        binlog_replay_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=make_mysql_env(cfg["password"]),
    )
    p_mysql = subprocess.Popen(
        restore_cmd,
        stdin=p_binlog.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=make_mysql_env(cfg["password"]),
    )
    assert p_binlog.stdout is not None
    p_binlog.stdout.close()

    _mysql_out, mysql_err = p_mysql.communicate()
    binlog_err = p_binlog.stderr.read() if p_binlog.stderr else b""
    p_binlog.wait()
    pitr_elapsed = time.perf_counter() - t_pitr_start
    total_rto = time.perf_counter() - t_rto_start

    if p_binlog.returncode != 0:
        raise RuntimeError(f"mysqlbinlog gagal: {binlog_err.decode('utf-8', errors='replace')}")
    if p_mysql.returncode != 0:
        raise RuntimeError(f"Pipe PITR ke mysql gagal: {mysql_err.decode('utf-8', errors='replace')}")

    print(f"     Selesai dalam : {pitr_elapsed:.2f} detik")
    print(f"\n  >>> TOTAL RTO AKTUAL : {total_rto:.2f} detik ({total_rto / 60:.2f} menit) <<<")

    # 2e. VERIFIKASI 100% IDENTIK
    print("\n" + "-" * 84)
    print("[2e] VERIFIKASI INTEGRITAS DATA (SEBELUM BENCANA VS SESUDAH RECOVERY)")
    print("-" * 84)

    conn = open_connection(cfg)
    try:
        metrics_after = collect_table_metrics(conn)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT customerNumber, checkNumber, paymentDate, amount
            FROM payments
            WHERE checkNumber LIKE 'PITR_NEW_%'
            ORDER BY checkNumber ASC
            """
        )
        recovered_new_rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()

    print("\n  Perbandingan COUNT(*) & CHECKSUM TABLE:")
    header = (
        f"  {'Tabel':<14} {'COUNT Sebelum':>14} {'COUNT Sesudah':>14} "
        f"{'CHECKSUM Sebelum':>18} {'CHECKSUM Sesudah':>18} {'Status':>8}"
    )
    print(header)
    print("  " + "-" * (len(header) - 2))

    all_matched = True
    for tbl in TARGET_TABLES:
        b = metrics_before[tbl]
        a = metrics_after[tbl]
        ok = (b["count"] == a["count"]) and (b["checksum"] == a["checksum"])
        if not ok:
            all_matched = False
        status_str = "COCOK" if ok else "BEDA"
        print(
            f"  {tbl:<14} {b['count']:>14,} {a['count']:>14,} "
            f"{str(b['checksum']):>18} {str(a['checksum']):>18} {status_str:>8}"
        )

    print(f"\n  Verifikasi 5 baris baru pasca full backup ({len(recovered_new_rows)}/5 ditemukan):")
    for cust_no, chk_no, pay_date, amt in recovered_new_rows:
        print(f"    - customerNumber={cust_no} | checkNumber={chk_no} | date={pay_date} | amount={amt}")

    if not all_matched or len(recovered_new_rows) != 5:
        raise RuntimeError("VERIFIKASI GAGAL: Terdapat ketidakcocokan data pasca PITR!")

    print("\n" + "=" * 84)
    print("SIMULASI TAHAP 5 LULUS 100%: SELURUH COUNT(*), CHECKSUM, DAN 5 BARIS PITR IDENTIK.")
    print(
        f"Ringkasan Waktu: Full Backup={dump_elapsed:.2f}s ({dump_size_mb:.2f} MB) | "
        f"Restore Full={restore_elapsed:.2f}s | Replay PITR={pitr_elapsed:.2f}s | "
        f"Total RTO={total_rto:.2f}s ({total_rto / 60:.2f} mnt)"
    )
    print("=" * 84)


if __name__ == "__main__":
    main()
