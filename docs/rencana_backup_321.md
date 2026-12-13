# Rencana Backup 3-2-1, Target RPO/RTO, dan Hasil Simulasi PITR — Classic-Scale-DB

Dokumen ini merangkum strategi pencadangan (*backup*) dan pemulihan bencana (*disaster recovery*) untuk database **`classicmodels_sbd`** (MySQL 9.7.0, InnoDB, > 1,3 juta baris total dengan 1.014.912 baris pada `orderdetails`) beserta hasil pengujian nyata Point-in-Time Recovery (PITR).

---

## 1. Penetapan Target RPO dan RTO

| Metrik | Target | Alasan Bisnis (ClassicModels) |
| :--- | :--- | :--- |
| **RPO** (*Recovery Point Objective*) | **≤ 15 menit** (mendekati **0 detik** bila binary log lokal utuh) | ClassicModels mengelola transaksi penjualan (`orders`, `orderdetails`) dan pembayaran (`payments`) aktif dari pelanggan B2B. Kehilangan data transaksi lebih dari 15 menit berisiko menyebabkan selisih tagihan, pengiriman ganda, dan inkonsistensi stok produk (`products.quantityInStock`). Dengan pengarsipan *binary log* setiap 15 menit ke penyimpanan terpisah, batas maksimal data yang hilang pada skenario kerusakan disk total adalah 15 menit, sedangkan pada kesalahan manusia (*human error* seperti `DELETE` tanpa `WHERE`) data dapat dipulihkan hingga detik sebelum kejadian (**RPO ≈ 0**). |
| **RTO** (*Recovery Time Objective*) | **≤ 10 menit** (600 detik) | Aplikasi operasional (checkout order, pengelolaan stok, dan pelaporan manajer) bergantung langsung pada ketersediaan database. Henti layanan di atas 10 menit akan menghambat operator dalam memproses pesanan prioritas dan memicu antrean transaksi pelanggan. Target 10 menit realistis untuk ukuran database saat ini (~54 MB dump logis) dengan tetap menyisakan margin waktu untuk deteksi insiden, identifikasi posisi binlog, restore full backup, replay PITR, serta verifikasi integritas. |

---

## 2. Prinsip Aturan Backup 3-2-1

Rencana backup Classic-Scale-DB menerapkan **Aturan 3-2-1**:
- **3 salinan data:** (1) Database produksi aktif di MySQL (`D:\Data`), (2) Salinan backup harian/binlog di penyimpanan lokal (`D:\Classic-Scale-DB\backups`), dan (3) Salinan terpisah pada media/lokasi eksternal (*off-site*).
- **2 media penyimpanan berbeda:** SSD internal server produksi + NAS/HDD eksternal atau *Cloud Object Storage* (S3 / Google Drive terenkripsi).
- **1 salinan di luar lokasi (*off-site*):** Sinkronisasi terenkripsi otomatis ke *Cloud Object Storage* di luar mesin/gedung server utama agar tahan terhadap kerusakan fisik, pencurian, atau *ransomware* lokal.

### Jadwal Backup 1 Minggu (Memenuhi Aturan 3-2-1)

| Hari / Jam | Jenis Backup | Mode | Lokasi Simpan | Keterangan & Retensi |
| :--- | :--- | :--- | :--- | :--- |
| **Minggu, 01:00 WIB** | **Full Backup** (`mysqldump --single-transaction --routines --triggers --source-data=2`) | **Hot** (tanpa mengunci tabel InnoDB) | 1. Lokal: `D:\Classic-Scale-DB\backups\`<br>2. Media ke-2: NAS / HDD Eksternal<br>3. Off-site: Cloud Object Storage (terenkripsi) | Basis mingguan (*weekly baseline*), disimpan 4 minggu di off-site dan 7 hari di lokal. |
| **Senin – Sabtu, 01:00 WIB** | **Full Backup Harian** (`scripts/backup_auto.ps1`) | **Hot** | 1. Lokal: `D:\Classic-Scale-DB\backups\`<br>2. Media ke-2: NAS / HDD Eksternal<br>3. Off-site: Cloud Object Storage | Otomatis via Windows Task Scheduler; rotasi otomatis hapus file lokal > 7 hari. |
| **Setiap Hari, setiap 15 menit** (`:00, :15, :30, :45`) | **Incremental / Binary Log Archive** (`mysqlbinlog --read-from-remote-server --raw` / salin binlog) | **Hot** | 1. Lokal: `D:\Classic-Scale-DB\backups\binlogs\`<br>2. Off-site: Cloud Object Storage | Menjamin **RPO ≤ 15 menit** dan memungkinkan *Point-in-Time Recovery* (PITR) hingga posisi transaksi spesifik. |
| **Minggu, 03:00 WIB (Mingguan, opsional saat maintenance)** | **Full Physical Verification / Cold Copy** (uji restore di server staging) | **Cold** (di lingkungan staging/uji, tidak mengganggu produksi) | Staging Server / HDD Eksternal | Memastikan file backup benar-benar dapat di-restore (*restore drill*) dan checksum konsisten. |

---

## 3. Hasil Pengujian Nyata PITR & Perbandingan Target RTO vs RTO Aktual

Pengujian nyata dilakukan menggunakan skrip [`scripts/run_pitr_simulation.py`](../scripts/run_pitr_simulation.py) pada MySQL **9.7.0** (`binlog_format=ROW`, `gtid_mode=ON`) terhadap database `classicmodels_sbd` (**1.300.000+ baris** lintas 5 tabel utama).

### Ringkasan Eksekusi Simulasi
- **Full Backup (`backups/full_backup.sql`):**
  - Ukuran file: **53,54 MB** (`56.136.833 bytes`)
  - Lama proses backup: **2,62 detik**
  - Posisi awal binlog (`CHANGE REPLICATION SOURCE TO`): `LAPTOP-EI3IAENF-bin.000307`, posisi `11081`
- **Transaksi Pasca Full Backup:** Penyisipan 5 pembayaran baru (`PITR_NEW_001` s/d `PITR_NEW_005`) pada `2026-12-13 19:34:23`, posisi binlog menjadi `11525`.
- **Simulasi Bencana:** Eksekusi `DELETE FROM payments;` (tanpa `WHERE`) pada `2026-12-13 19:34:25`, menghapus **20.005 baris** hingga `COUNT(*) = 0`.
- **Pemulihan PITR:** Restore `full_backup.sql` diikuti replay binlog rentang `--start-position=11081 --stop-position=11525 --skip-gtids` (tepat sebelum event `Delete_rows` pada posisi `11772`).

### Tabel Perbandingan Target RTO vs RTO Aktual

| Komponen Pemulihan | Waktu Aktual | Proporsi | Target RTO | Status |
| :--- | ---: | ---: | ---: | :--- |
| Restore Full Backup (`full_backup.sql`, 53,54 MB / >1 juta baris) | **62,83 detik** (1,05 menit) | 99,90% | — | Lulus |
| Replay Binary Log PITR (`pos 11081 -> 11525`) | **0,06 detik** | 0,10% | — | Lulus |
| **Total RTO Aktual (Eksekusi Teknis)** | **62,89 detik (1,05 menit)** | **100%** | **≤ 600 detik (10 menit)** | **MEMENUHI TARGET (89,5% lebih cepat dari batas)** |

### Verifikasi Integritas Data (Sebelum Bencana vs Sesudah Recovery)

| Tabel | `COUNT(*)` Sebelum | `COUNT(*)` Sesudah | `CHECKSUM TABLE` Sebelum | `CHECKSUM TABLE` Sesudah | Status |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `payments` | 20.005 | 20.005 | `1552315784` | `1552315784` | **COCOK** |
| `orders` | 250.003 | 250.003 | `4180747785` | `4180747785` | **COCOK** |
| `orderdetails` | 1.014.912 | 1.014.912 | `2635891745` | `2635891745` | **COCOK** |
| `products` | 5.000 | 5.000 | `1179244018` | `1179244018` | **COCOK** |
| `customers` | 10.000 | 10.000 | `3421487074` | `3421487074` | **COCOK** |

Seluruh **5 baris pasca full backup** (`PITR_NEW_001` s/d `PITR_NEW_005`) kembali utuh 100%.

### Analisis Kinerja & Usulan Perbaikan Skalabilitas

1. **Analisis Hasil Saat Ini:**
   - Total RTO aktual (**62,89 detik / 1,05 menit**) jauh di bawah target **10 menit**, sehingga masih tersedia ~8,95 menit waktu cadangan untuk deteksi insiden dan inspeksi binlog oleh DBA/operator.
   - Namun terlihat jelas bahwa **99,9% waktu recovery (62,83 detik)** dihabiskan pada proses restore logis `full_backup.sql` yang berjalan **single-threaded** (membangun ulang indeks InnoDB pada 1.014.912 baris `orderdetails` dan 250.003 baris `orders` secara sekuensial).
   - **Risiko di masa depan:** Jika data `orderdetails` tumbuh **10x lipat** (~10 juta baris / ~540 MB dump), waktu restore `mysql < full_backup.sql` diperkirakan membengkak menjadi **~10–15 menit**, sehingga berisiko **melampaui target RTO 10 menit** (ditambah waktu deteksi insiden).

2. **Usulan Perbaikan (Optimasi Backup & Recovery):**
   - **Logical Backup Paralel (`mydumper` / `myloader` atau MySQL Shell `util.dumpInstance()` / `util.loadDump()`):** Memecah dump per tabel/chunk dan melakukan restore multi-thread (misalnya 4–8 thread), sehingga waktu restore dapat turun 3–5x lipat pada CPU multi-core.
   - **Physical Hot Backup (Percona XtraBackup / MySQL Enterprise Backup / Volume Snapshot):** Menyalin berkas fisik InnoDB (`.ibd`) secara langsung tanpa perlu mengeksekusi ulang jutaan pernyataan `INSERT` maupun membangun ulang B-Tree index saat restore, menjaga RTO tetap stabil di kisaran menit bahkan untuk database puluhan GB.
   - **Optimasi Temporer Saat Restore Logis:** Menonaktifkan sementara pengecekan unik/durabilitas per transaksi pada sesi restore (atau mengatur `innodb_flush_log_at_trx_commit = 2` selama maintenance restore) serta memisahkan disk target data dan binlog.
   - **Otomasi Pengarsipan Binlog & Monitoring Alert:** Menambahkan skrip sinkronisasi binlog per 15 menit ke penyimpanan off-site dan notifikasi otomatis bila tugas backup gagal.

---

## 4. Otomasi Jadwal Backup di Windows Task Scheduler

Skrip backup otomatis tersedia di [`scripts/backup_auto.ps1`](../scripts/backup_auto.ps1). Skrip ini menjalankan `mysqldump --single-transaction --routines --triggers --source-data=2` ke `backups/classicmodels_sbd_full_YYYYMMDD_HHmmss.sql` dan otomatis menghapus file backup bertanggal yang lebih lama dari **7 hari**.

### Pendaftaran Tugas Harian (Setiap Hari Pukul 01:00 WIB)

Jalankan perintah berikut di **Command Prompt / PowerShell (Run as Administrator)**:

```cmd
schtasks /create /tn "ClassicScaleDB_DailyBackup" /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"D:\Classic-Scale-DB\scripts\backup_auto.ps1\"" /sc DAILY /st 01:00 /f
```

### Perintah Manajemen & Verifikasi Jadwal

- **Cek status tugas terjadwal:**
  ```cmd
  schtasks /query /tn "ClassicScaleDB_DailyBackup" /v /fo LIST
  ```
- **Uji jalankan tugas secara manual sekarang:**
  ```cmd
  schtasks /run /tn "ClassicScaleDB_DailyBackup"
  ```
- **Hapus jadwal jika tidak diperlukan:**
  ```cmd
  schtasks /delete /tn "ClassicScaleDB_DailyBackup" /f
  ```
