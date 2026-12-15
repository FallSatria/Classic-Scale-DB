# Classic-Scale-DB

Aplikasi manajemen katalog dan transaksi miniatur die-cast berskala lebih dari 1 juta baris yang dibangun dengan **FastAPI** dan **MySQL InnoDB**. Antarmuka web utamanya (**Atelier Diecast**) melayani dua jenis pengguna melalui satu halaman login tunggal: **Portal Pembelian Customer** (katalog produk, modal checkout, dan riwayat pesanan) serta **Mode Operasional Internal** (CRUD produk dan pelanggan, penelusuran `orderdetails` > 1 juta baris, transaksi checkout ACID dengan `SELECT ... FOR UPDATE`, laporan agregasi, demo SQL Injection, dan log audit).

## Struktur Proyek

```text
Classic-Scale-DB/
├── database/
│   ├── schema.sql                # Skema 10 tabel, indeks, constraint, dan view v_customers_public
│   └── security.sql              # RBAC (3 role), akun least privilege app_backend, dan 3 trigger audit
├── scripts/
│   ├── generate_data.py          # Generator & loader > 1 juta baris via LOAD DATA INFILE + data uji JMeter
│   ├── setup_security.py         # Penerapan database/security.sql dan enkripsi AES kolom phone_encrypted
│   ├── test_rbac.py              # Pengujian RBAC dua arah, skenario REVOKE, least privilege, dan trigger audit
│   ├── seed_users.py             # Seeding akun staff (admin1, operator1, manager1) dengan hash bcrypt cost 12
│   ├── run_pitr_simulation.py    # Simulasi full backup, bencana DELETE tanpa WHERE, PITR, dan verifikasi checksum
│   └── backup_auto.ps1           # Otomasi full backup harian bertanggal dengan rotasi retensi 7 hari
├── backend/
│   ├── main.py                   # Endpoint REST API FastAPI (auth, CRUD, orderdetails, checkout ACID, laporan, keamanan)
│   ├── auth.py                   # Verifikasi bcrypt, penerbitan/validasi JWT, dan guard RBAC
│   ├── config.py                 # Pemuatan konfigurasi .env dan proteksi larangan akun root
│   ├── db.py                     # MySQL connection pool (app_backend)
│   ├── schemas.py                # Validasi payload Pydantic
│   └── static/
│       └── index.html            # Antarmuka web Atelier Diecast (Portal Customer & Mode Internal)
├── jmeter/
│   ├── rencana_uji.jmx           # Test plan Apache JMeter (4 skenario beban & stress test)
│   ├── test_data.csv             # 2.000 sampel data riil hasil ekspor generator
│   └── hasil_2dev/               # Laporan HTML & statistik pengujian beban 2 perangkat
├── docs/
│   ├── erd_classicmodels.png     # Diagram ERD skema database
│   ├── arsitektur.png            # Diagram arsitektur sistem
│   ├── rencana_backup_321.md     # Strategi backup 3-2-1, target RPO/RTO, dan hasil PITR
│   └── analisis_keamanan.md      # Dokumentasi RBAC, enkripsi AES, bcrypt, SQLi, dan audit log
├── Dockerfile                    # Image container FastAPI
├── docker-compose.yml            # Orkestrasi service mysql:8.4 dan backend
├── .env.example                  # Contoh variabel lingkungan
└── requirements.txt              # Daftar dependensi Python
```

## Cara Menjalankan

### Opsi 1: Lokal dengan `.venv` + MySQL / Laragon (Windows PowerShell)

1. Siapkan virtual environment, dependensi Python, dan file `.env`:

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```

Sesuaikan kredensial di `.env` (jangan commit file `.env` ke Git).

2. Buat skema database, muat data > 1 juta baris, terapkan keamanan, dan isi akun awal:

```powershell
# Import skema database ke MySQL lokal
mysql -u root -p < database/schema.sql

# Generate dan import data skala besar (membutuhkan secure_file_priv = D:\Uploads\)
$env:DB_PASS="root"
.\.venv\Scripts\python.exe scripts/generate_data.py

# Terapkan RBAC, trigger audit, dan enkripsi AES (opsional jalankan test_rbac.py untuk verifikasi)
.\.venv\Scripts\python.exe scripts/setup_security.py
.\.venv\Scripts\python.exe scripts/test_rbac.py

# Seed akun aplikasi (bcrypt)
.\.venv\Scripts\python.exe scripts/seed_users.py
```

3. Jalankan server FastAPI:

```powershell
# Mode pengembangan / penggunaan lokal standar
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000

# Mode multi-worker untuk pengujian beban 2 device (JMeter)
.\.venv\Scripts\uvicorn.exe backend.main:app --host 0.0.0.0 --port 8000 --workers 4 --backlog 2048
```

Akses aplikasi melalui browser:
- Antarmuka Web (**Atelier Diecast**): `http://127.0.0.1:8000`
- Dokumentasi API (Swagger UI): `http://127.0.0.1:8000/docs`

### Opsi 2: Docker Compose

Pastikan Docker Desktop aktif, lalu bangun dan jalankan seluruh layanan di latar belakang:

```powershell
docker compose up --build -d
```

Setelah container sehat, isi akun aplikasi awal ke container backend:

```powershell
docker compose exec backend python scripts/seed_users.py
```

Catatan penting:
- Container MySQL (`mysql:8.4`) memetakan port host `3307->3306` dan menyimpan data di volume Docker `mysql_data` yang terpisah sepenuhnya dari MySQL lokal (port `3306`).
- Skema (`database/schema.sql`) dan aturan keamanan (`database/security.sql`) otomatis dijalankan saat inisialisasi pertama container MySQL.
- Antarmuka web tetap diakses di `http://localhost:8000`.

## Akun Login (Halaman Login Tunggal)

Halaman login mengarahkan pengguna secara otomatis berdasarkan username yang dimasukkan:

| Mode Tujuan | Username | Password | Role / Hak Akses |
| :--- | :--- | :--- | :--- |
| **Mode Operasional Internal** | `admin1` | `Admin123!` | `admin` (CRUD penuh, Checkout ACID, Laporan, Demo Keamanan, Audit Log) |
| **Mode Operasional Internal** | `operator1` | `Operator123!` | `operator` (CRUD Products/Customers, Checkout ACID, Laporan, Demo Keamanan) |
| **Mode Operasional Internal** | `manager1` | `Manager123!` | `manager` (Read-only, view `v_customers_public` tanpa kolom sensitif, Laporan, Audit Log) |
| **Portal Pembelian Customer** | `customer1` | `Customer123!` | Portal Customer otomatis untuk pelanggan `#10001` (Katalog, Checkout, Riwayat) |
| **Portal Pembelian Customer** | `10001` s/d `20000` | `Customer123!` | Portal Customer sesuai nomor pelanggan yang dimasukkan |

## Ringkasan Hasil Pengujian Utama

### 1. Populasi Data Skala Besar (Tahap 2)
- Total populasi inti: **1.299.977 baris** lintas 8 tabel utama, dengan tabel terbesar `orderdetails` sebanyak **1.014.909 baris**.
- Total ukuran database (`DATA_LENGTH + INDEX_LENGTH`): **118,60 MB**.
- Durasi muat `LOAD DATA INFILE` (dengan `FOREIGN_KEY_CHECKS = 1` dan CSV terurut sesuai clustered PK): **79,30 detik**.

### 2. Pengujian Beban & Stress Test JMeter 2 Device (Tahap 4)
- **Load Test 4 skenario** (termasuk transaksi Checkout ACID): **0,00% error**, dengan waktu respons rata-rata endpoint `Checkout` sebesar **131,52 ms**.
- **Batas aman (0% error):** stabil hingga **50 concurrent threads**.
- **Breaking point:** mulai muncul penurunan performa dan error pada beban **100-200 threads**.
- **Integritas transaksi:** pengecekan pasca uji beban memastikan tidak ada race condition stok (`stok_negatif = 0`). Laporan lengkap tersimpan di `jmeter/hasil_2dev/`.

### 3. Backup, Simulasi Bencana, dan PITR (Tahap 5)
- **Full backup:** `mysqldump --single-transaction --routines --triggers --source-data=2` menghasilkan dump **53,54 MB** dalam **2,62 detik**.
- **Simulasi bencana & pemulihan:** setelah menyisipkan 5 baris baru (`PITR_NEW_001` s/d `PITR_NEW_005`) dan menjalankan `DELETE FROM payments` tanpa `WHERE`, pemulihan full backup diikuti replay `mysqlbinlog` selesai dengan total RTO aktual **62,89 detik (1,05 menit)**, jauh di bawah target RTO 10 menit.
- **Verifikasi integritas:** **5/5 baris baru** kembali utuh dan hasil `CHECKSUM TABLE` pada seluruh tabel target (`payments`, `orders`, `orderdetails`, `products`, `customers`) **100% identik** sebelum bencana dan sesudah recovery. Detail jadwal 3-2-1 dan Task Scheduler tersedia di `docs/rencana_backup_321.md`.

### 4. Keamanan Database & Aplikasi (Tahap 6)
- **RBAC & Least Privilege:** 3 role MySQL (`role_admin`, `role_operator`, `role_manager`) dan akun aplikasi `app_backend` tervalidasi dengan **25/25 skenario lulus** pada `scripts/test_rbac.py` (termasuk pengujian `REVOKE` dan proteksi DDL/audit log).
- **Perlindungan Data & Autentikasi:** enkripsi AES pada kolom `customers.phone_encrypted`, hashing password `bcrypt` cost 12, pembatasan data sensitif untuk `manager` melalui view `v_customers_public`, mitigasi SQL Injection dengan *prepared statement*, serta pencatatan perubahan otomatis ke tabel `audit_logs`. Pembahasan lengkap tersedia di `docs/analisis_keamanan.md`.
