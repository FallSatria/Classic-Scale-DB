# Classic-Scale-DB

Aplikasi manajemen katalog dan transaksi miniatur die-cast berskala lebih dari 1 juta baris berbasis FastAPI dan MySQL InnoDB. Antarmuka web utamanya, Atelier Diecast, menyediakan dua tampilan yang terpisah otomatis lewat satu halaman login: Portal Pembelian Customer (katalog produk, checkout modal, dan riwayat pesanan) serta Mode Operasional Internal (CRUD produk dan pelanggan, penelusuran `orderdetails` > 1 juta baris, checkout ACID dengan `SELECT ... FOR UPDATE`, laporan agregasi, demo SQL Injection, dan log audit).

## Struktur Proyek

```text
Classic-Scale-DB/
├── database/
│   ├── schema.sql                # Skema 10 tabel, indeks, constraint, dan view v_customers_public
│   └── security.sql              # RBAC 3 role, akun app_backend, dan 3 trigger audit
├── scripts/
│   ├── generate_data.py          # Generator & loader > 1 juta baris via LOAD DATA INFILE + data uji JMeter
│   ├── setup_security.py         # Penerapan security.sql dan enkripsi AES kolom phone_encrypted
│   ├── test_rbac.py              # Pengujian RBAC dua arah, REVOKE, least privilege, dan trigger audit
│   ├── seed_users.py             # Seeding akun staff (admin1, operator1, manager1) dengan bcrypt cost 12
│   ├── run_pitr_simulation.py    # Simulasi full backup, DELETE tanpa WHERE, PITR, dan verifikasi checksum
│   └── backup_auto.ps1           # Backup harian terjadwal dengan rotasi retensi 7 hari
├── backend/
│   ├── main.py                   # Endpoint REST API FastAPI
│   ├── auth.py                   # Verifikasi bcrypt, JWT, dan guard RBAC
│   ├── config.py                 # Konfigurasi .env dan penolakan akun root
│   ├── db.py                     # MySQL connection pool (app_backend)
│   ├── schemas.py                # Skema validasi Pydantic
│   └── static/
│       └── index.html            # Antarmuka web Atelier Diecast
├── jmeter/
│   ├── rencana_uji.jmx           # Test plan Apache JMeter (4 skenario uji beban)
│   ├── test_data.csv             # 2.000 sampel data riil hasil generator
│   └── hasil_2dev/               # Laporan HTML dan statistik pengujian beban 2 perangkat
├── docs/
│   ├── erd_classicmodels.png     # Diagram ERD database
│   ├── arsitektur.png            # Diagram arsitektur sistem
│   ├── rencana_backup_321.md     # Strategi backup 3-2-1, target RPO/RTO, dan hasil PITR
│   └── analisis_keamanan.md      # Analisis ancaman CIA, RBAC, enkripsi, dan matriks akses
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── requirements.txt
```

## Cara Menjalankan

### Opsi 1: Lokal dengan `.venv` dan MySQL / Laragon (Windows PowerShell)

Siapkan virtual environment, dependensi Python, dan file `.env`:

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```

Sesuaikan kredensial database dan kunci rahasia di `.env` sebelum melanjutkan.

Import skema database, muat data > 1 juta baris, terapkan konfigurasi keamanan, dan isi akun awal:

```powershell
mysql -u root -p < database/schema.sql

# Membutuhkan konfigurasi secure_file_priv = D:\Uploads\ pada MySQL
$env:DB_PASS="root"
.\.venv\Scripts\python.exe scripts/generate_data.py

.\.venv\Scripts\python.exe scripts/setup_security.py
.\.venv\Scripts\python.exe scripts/test_rbac.py
.\.venv\Scripts\python.exe scripts/seed_users.py
```

Jalankan server FastAPI:

```powershell
# Penggunaan lokal standar
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000

# Pengujian beban 2 perangkat dengan JMeter
.\.venv\Scripts\uvicorn.exe backend.main:app --host 0.0.0.0 --port 8000 --workers 4 --backlog 2048
```

Antarmuka web Atelier Diecast dapat dibuka di `http://127.0.0.1:8000` dan dokumentasi OpenAPI di `http://127.0.0.1:8000/docs`.

### Opsi 2: Docker Compose

Jalankan container database dan aplikasi di latar belakang, lalu isi akun staff awal:

```powershell
docker compose up --build -d
docker compose exec backend python scripts/seed_users.py
```

Container MySQL (`mysql:8.4`) memetakan port host `3307->3306` dan memakai volume Docker `mysql_data` yang terpisah dari instalasi MySQL lokal pada port `3306`. File `database/schema.sql` dan `database/security.sql` dijalankan otomatis saat volume pertama kali dibuat, dan aplikasi web diakses melalui `http://localhost:8000`.

## Akun Login

Halaman login mengarahkan sesi secara otomatis berdasarkan username yang digunakan:

| Mode Tujuan | Username | Password | Role / Cakupan Akses |
| :--- | :--- | :--- | :--- |
| Mode Operasional Internal | `admin1` | `Admin123!` | `admin` (CRUD penuh, Checkout ACID, Laporan, Demo Keamanan, Audit Log) |
| Mode Operasional Internal | `operator1` | `Operator123!` | `operator` (CRUD Products/Customers, Checkout ACID, Laporan, Demo Keamanan) |
| Mode Operasional Internal | `manager1` | `Manager123!` | `manager` (Read-only, view `v_customers_public`, Laporan, Audit Log) |
| Portal Pembelian Customer | `customer1` | `Customer123!` | Pelanggan `#10001` (Katalog Produk, Checkout, Riwayat Pembelian) |
| Portal Pembelian Customer | `10001` s/d `20000` | `Customer123!` | Pelanggan sesuai nomor ID yang dimasukkan |

## Ringkasan Hasil Pengujian

### Populasi Data Skala Besar
Generator data memuat 1.299.977 baris inti ke 8 tabel bisnis, termasuk 1.014.909 baris pada `orderdetails`, dengan total ukuran tabel dan indeks sebesar 118,60 MB. Seluruh CSV dimuat menggunakan `LOAD DATA INFILE` dengan `FOREIGN_KEY_CHECKS = 1` dalam 79,30 detik.

### Uji Beban dan Stress Test JMeter (2 Perangkat)
Pada load test gabungan 4 skenario (termasuk Checkout ACID), seluruh permintaan selesai dengan 0,00% error dan rata-rata waktu respons endpoint Checkout sebesar 131,52 ms. Sistem bertahan pada 0% error hingga 50 concurrent threads, mengalami breaking point pada rentang 100 sampai 200 threads, dan menjaga konsistensi stok tanpa race condition (`stok_negatif = 0`). Laporan lengkap tersimpan di `jmeter/hasil_2dev/`.

### Backup, Simulasi Bencana, dan PITR
Full backup memakai `mysqldump --single-transaction --routines --triggers --source-data=2` menghasilkan berkas 53,54 MB dalam 2,62 detik. Setelah penyisipan 5 transaksi baru (`PITR_NEW_001` sampai `PITR_NEW_005`) dan simulasi penghapusan `DELETE FROM payments` tanpa `WHERE`, pemulihan full backup beserta replay `mysqlbinlog` selesai dalam total RTO aktual 62,89 detik (target RTO maksimal 10 menit). Kelima baris baru kembali utuh dan nilai `CHECKSUM TABLE` pada 5 tabel uji cocok sebelum bencana maupun sesudah pemulihan. Rincian jadwal 3-2-1 ada di `docs/rencana_backup_321.md`.

### Keamanan Database dan Aplikasi
Konfigurasi RBAC 3 role MySQL (`role_admin`, `role_operator`, `role_manager`) dan akun aplikasi least privilege `app_backend` lulus 25/25 skenario uji pada `scripts/test_rbac.py`. Aplikasi menerapkan enkripsi AES pada `customers.phone_encrypted`, hashing password `bcrypt` cost 12, pembatasan kolom sensitif bagi `manager` melalui view `v_customers_public`, prepared statement untuk mencegah SQL Injection, serta pencatatan perubahan otomatis ke `audit_logs` (lihat `docs/analisis_keamanan.md`).
