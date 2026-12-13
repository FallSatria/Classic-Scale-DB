# Classic-Scale-DB

Sistem Manajemen Order skala besar (**1,29 juta+ baris**, dengan tabel `orderdetails` > 1 juta baris) berbasis **MySQL 8.x/9.x** dan **FastAPI**, lengkap dengan keamanan RBAC, enkripsi kolom AES, trigger audit, transaksi ACID (`SELECT ... FOR UPDATE`), serta antarmuka web siap pakai.

## Struktur Proyek

- `database/schema.sql` — Definisi skema 10 tabel, indeks, constraint, dan View publik `v_customers_public`.
- `database/security.sql` — RBAC (`role_admin`, `role_operator`, `role_manager`), akun least privilege `app_backend`, serta 3 trigger audit otomatis ke `audit_logs`.
- `scripts/generate_data.py` — Generator & loader data sintetis realistis via `LOAD DATA INFILE` + ekspor sampel `jmeter/test_data.csv`.
- `scripts/setup_security.py` — Menerapkan `database/security.sql` dan mengenkripsi kolom `customers.phone_encrypted` memakai `AES_ENCRYPT`.
- `scripts/test_rbac.py` — Pengujian RBAC dua arah, skenario `REVOKE`, least privilege, dan trigger audit.
- `scripts/seed_users.py` — Mengisi akun awal (`admin1`, `operator1`, `manager1`) ke `app_users` dengan hash `bcrypt`.
- `backend/` — REST API FastAPI (Connection Pool `pool_size=20` memakai `app_backend`) dan frontend `backend/static/index.html`.
- `Dockerfile` & `docker-compose.yml` — Konfigurasi kontainerisasi `mysql:8.4` + `backend`.

---

## Menjalankan Secara Lokal (Windows PowerShell)

### 1. Siapkan Environment & Dependensi

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```

Sesuaikan nilai kredensial pada `.env` (jangan pernah commit `.env`).

### 2. Inisialisasi Database, Data Skala Besar, Keamanan, & Akun Awal

```powershell
# 1) Buat skema database di MySQL lokal
mysql -u root -p < database/schema.sql

# 2) Generate & muat >1 juta baris data (butuh secure_file_priv = D:\Uploads\)
$env:DB_PASS="root"
.\.venv\Scripts\python.exe scripts/generate_data.py

# 3) Terapkan RBAC, Trigger Audit, & Enkripsi AES
.\.venv\Scripts\python.exe scripts/setup_security.py
.\.venv\Scripts\python.exe scripts/test_rbac.py

# 4) Seed akun aplikasi (bcrypt)
.\.venv\Scripts\python.exe scripts/seed_users.py
```

### 3. Jalankan Server Web FastAPI

```powershell
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Buka browser ke:
- Antarmuka Web: `http://localhost:8000`
- Dokumentasi OpenAPI (Swagger): `http://localhost:8000/docs`

### Akun Demo Aplikasi (`app_users`)

| Username | Password | Role | Hak Utama |
| :--- | :--- | :--- | :--- |
| `admin1` | `Admin123!` | `admin` | CRUD penuh, Checkout ACID, Laporan, Audit Logs |
| `operator1` | `Operator123!` | `operator` | CRUD Products/Customers, Checkout ACID, Laporan |
| `manager1` | `Manager123!` | `manager` | Read-only + View `v_customers_public` (tanpa kolom sensitif), Laporan, Audit Logs |

---

## Menjalankan dengan Docker Compose

Pastikan Docker Desktop sudah berjalan dan file `.env` sudah tersedia (atau gunakan nilai default di `docker-compose.yml`):

```powershell
docker-compose up --build
```

- Service `mysql` (`mysql:8.4`) otomatis mengeksekusi `database/schema.sql` dan `database/security.sql` saat inisialisasi pertama (terekspos di port host `3307` agar tidak bentrok dengan MySQL lokal `3306`).
- Service `backend` menunggu MySQL sehat (`service_healthy`), lalu aktif di `http://localhost:8000`.
- Untuk mengisi akun awal di dalam container backend:

```powershell
docker-compose exec backend python scripts/seed_users.py
```
