# Rencana Backup 3-2-1, Target RPO/RTO, dan Hasil Simulasi PITR

Dokumen ini merangkum strategi pencadangan dan pemulihan bencana untuk database `classicmodels_sbd` (MySQL 9.7.0, InnoDB, lebih dari 1,3 juta baris total dengan 1.014.912 baris pada `orderdetails`) beserta hasil pengujian Point-in-Time Recovery (PITR).

## Target RPO dan RTO

| Metrik | Target | Alasan Bisnis (ClassicModels) |
| :--- | :--- | :--- |
| RPO (Recovery Point Objective) | <= 15 menit (mendekati 0 detik bila binary log lokal utuh) | ClassicModels memproses pesanan (`orders`, `orderdetails`) dan pembayaran (`payments`) pelanggan bisnis secara aktif. Kehilangan transaksi lebih dari 15 menit berisiko memicu selisih tagihan, pengiriman ganda, dan stok produk (`products.quantityInStock`) yang tidak sinkron. Dengan pengarsipan binary log tiap 15 menit ke penyimpanan terpisah, batas data yang hilang saat kerusakan disk total maksimal 15 menit, sedangkan kesalahan perintah seperti `DELETE` tanpa `WHERE` dapat dipulihkan tepat sebelum transaksi tersebut dijalankan. |
| RTO (Recovery Time Objective) | <= 10 menit (600 detik) | Operasional checkout, pembaruan stok, dan pelaporan manajer bergantung langsung pada database utama. Henti layanan di atas 10 menit menghambat pemrosesan pesanan dan menahan antrean transaksi. Target 10 menit memberikan ruang yang cukup untuk deteksi insiden, pencarian posisi binlog, restore full backup (~54 MB dump logis), replay PITR, dan verifikasi checksum. |

## Penerapan Aturan Backup 3-2-1

Strategi pencadangan `classicmodels_sbd` mengikuti aturan 3-2-1. Tiga salinan data dijaga secara paralel: data produksi aktif di MySQL (`D:\Data`), salinan backup harian serta binlog di direktori lokal (`D:\Classic-Scale-DB\backups`), dan salinan cadangan di luar lokasi utama. Dua jenis media berbeda digunakan, yaitu SSD internal server produksi dan NAS atau HDD eksternal / object storage. Satu salinan selalu disinkronkan secara terenkripsi ke penyimpanan cloud off-site agar tetap aman jika perangkat lokal mengalami kerusakan fisik atau ransomware.

### Jadwal Backup Mingguan

| Hari / Jam | Jenis Backup | Mode | Lokasi Simpan | Keterangan & Retensi |
| :--- | :--- | :--- | :--- | :--- |
| Minggu, 01:00 WIB | Full backup (`mysqldump --single-transaction --routines --triggers --source-data=2`) | Hot (tanpa mengunci tabel InnoDB) | Lokal (`D:\Classic-Scale-DB\backups\`), NAS/HDD eksternal, Cloud object storage | Baseline mingguan; retensi 7 hari di lokal dan 4 minggu di off-site. |
| Senin s/d Sabtu, 01:00 WIB | Full backup harian (`scripts/backup_auto.ps1`) | Hot | Lokal (`D:\Classic-Scale-DB\backups\`), NAS/HDD eksternal, Cloud object storage | Dijadwalkan lewat Windows Task Scheduler dengan penghapusan otomatis file lokal berusia > 7 hari. |
| Setiap hari, tiap 15 menit (`:00, :15, :30, :45`) | Arsip incremental binary log (`mysqlbinlog --read-from-remote-server --raw`) | Hot | Lokal (`D:\Classic-Scale-DB\backups\binlogs\`), Cloud object storage | Menjaga RPO <= 15 menit dan menyediakan jejak transaksi untuk PITR. |
| Minggu, 03:00 WIB | Verifikasi restore berkala di server staging | Cold (dijalankan di server uji, di luar produksi) | Server staging / HDD eksternal | Memastikan file dump dan binlog dapat di-restore tanpa korup dan checksum cocok. |

## Hasil Simulasi PITR dan Perbandingan RTO

Pengujian dijalankan menggunakan [`scripts/run_pitr_simulation.py`](../scripts/run_pitr_simulation.py) pada MySQL 9.7.0 (`binlog_format=ROW`, `gtid_mode=ON`).

Urutan pengujian dan hasil pengukurannya:
1. Full backup ke `backups/full_backup.sql` berukuran 53,54 MB (`56.136.833 bytes`) selesai dalam 2,62 detik, dengan titik awal binlog `LAPTOP-EI3IAENF-bin.000307` pada posisi `11081`.
2. Lima pembayaran baru (`PITR_NEW_001` sampai `PITR_NEW_005`) dimasukkan ke tabel `payments` pada `2026-12-13 19:34:23`, menggeser posisi binlog ke `11525`.
3. Perintah `DELETE FROM payments;` dijalankan tanpa `WHERE` pada `2026-12-13 19:34:25` sehingga seluruh 20.005 baris terhapus (`COUNT(*) = 0`).
4. Pemulihan dilakukan dengan me-restore `full_backup.sql` lalu me-replay binlog pada rentang `--start-position=11081 --stop-position=11525 --skip-gtids`, tepat sebelum transaksi `Delete_rows` pada posisi `11772`.

### Perbandingan Target RTO vs RTO Aktual

| Komponen Pemulihan | Waktu Aktual | Proporsi | Target RTO | Status |
| :--- | ---: | ---: | ---: | :--- |
| Restore full backup (`full_backup.sql`, 53,54 MB) | 62,83 detik (1,05 menit) | 99,90% | - | Lulus |
| Replay binary log PITR (`pos 11081 -> 11525`) | 0,06 detik | 0,10% | - | Lulus |
| Total RTO aktual (eksekusi teknis) | 62,89 detik (1,05 menit) | 100,00% | <= 600 detik (10 menit) | Memenuhi target |

### Verifikasi Jumlah Baris dan Checksum Tabel

| Tabel | `COUNT(*)` Sebelum | `COUNT(*)` Sesudah | `CHECKSUM TABLE` Sebelum | `CHECKSUM TABLE` Sesudah | Status |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `payments` | 20.005 | 20.005 | `1552315784` | `1552315784` | Cocok |
| `orders` | 250.003 | 250.003 | `4180747785` | `4180747785` | Cocok |
| `orderdetails` | 1.014.912 | 1.014.912 | `2635891745` | `2635891745` | Cocok |
| `products` | 5.000 | 5.000 | `1179244018` | `1179244018` | Cocok |
| `customers` | 10.000 | 10.000 | `3421487074` | `3421487074` | Cocok |

Kelima baris pembayaran yang disisipkan sesudah full backup (`PITR_NEW_001` sampai `PITR_NEW_005`) ikut pulih seluruhnya.

### Analisis Bottleneck dan Rencana Skalabilitas

Total RTO aktual sebesar 62,89 detik berada jauh di bawah batas 10 menit, menyisakan sekitar 8,95 menit untuk deteksi insiden dan pemeriksaan posisi binlog. Meski demikian, 99,9% waktu pemulihan habis pada proses restore logis `mysql < full_backup.sql` yang berjalan single-threaded saat membangun ulang indeks InnoDB di tabel `orderdetails` dan `orders`. Jika volume transaksi tumbuh 10 kali lipat (~10 juta baris `orderdetails` atau ~540 MB file dump), durasi restore sekuensial diperkirakan naik ke kisaran 10 sampai 15 menit dan berisiko melewati target RTO.

Beberapa perbaikan yang disarankan saat volume data membesar:
- Gunakan tool logical dump paralel seperti `mydumper`/`myloader` atau MySQL Shell (`util.dumpInstance` dan `util.loadDump`) agar proses restore memanfaatkan banyak thread CPU sekaligus.
- Beralih ke physical hot backup (misalnya Percona XtraBackup) untuk menyalin tablespace InnoDB secara langsung tanpa mengeksekusi ulang jutaan pernyataan `INSERT`.
- Selama sesi maintenance restore logis, longgarkan sementara `innodb_flush_log_at_trx_commit = 2` dan pisahkan disk penyimpanan data dari disk binary log untuk mengurangi antrean I/O.
- Tambahkan jadwal sinkronisasi binlog otomatis tiap 15 menit ke penyimpanan off-site beserta notifikasi jika proses backup gagal.

## Pendaftaran Jadwal Otomatis di Windows Task Scheduler

Skrip [`scripts/backup_auto.ps1`](../scripts/backup_auto.ps1) menyimpan full backup bertanggal ke `backups/classicmodels_sbd_full_YYYYMMDD_HHmmss.sql` dan menghapus file backup lokal yang berumur lebih dari 7 hari.

Daftarkan tugas harian pukul 01:00 WIB melalui Command Prompt atau PowerShell (Run as Administrator):

```cmd
schtasks /create /tn "ClassicScaleDB_DailyBackup" /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"D:\Classic-Scale-DB\scripts\backup_auto.ps1\"" /sc DAILY /st 01:00 /f
```

Perintah untuk memeriksa status, menguji eksekusi manual, atau menghapus jadwal:

```cmd
schtasks /query /tn "ClassicScaleDB_DailyBackup" /v /fo LIST
schtasks /run /tn "ClassicScaleDB_DailyBackup"
schtasks /delete /tn "ClassicScaleDB_DailyBackup" /f
```
