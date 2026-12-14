# Studi Kasus, Analisis Keamanan, dan Matriks Akses

## Deskripsi studi kasus ClassicModels

ClassicModels adalah perusahaan penjual miniatur kendaraan klasik berskala dengan beberapa kantor. Karyawan di tiap kantor melayani pelanggan bisnis, pelanggan membuat pesanan yang berisi satu atau lebih produk, lalu melakukan pembayaran. Produk dikelompokkan ke dalam lini produk.

Database `classicmodels_sbd` menyimpan data tersebut dalam 10 tabel: 8 tabel bisnis (offices, employees, customers, orders, orderdetails, payments, products, productlines) serta app_users untuk login aplikasi dan audit_logs untuk jejak perubahan. Data ujinya diperbesar, antara lain 5.000 produk, 10.000 pelanggan, sekitar 250 ribu pesanan, dan lebih dari 1 juta baris detail pesanan, supaya kinerja, keamanan, dan pemulihan bisa diuji pada skala yang lebih realistis.

## Analisis ancaman (CIA)

### 1. Confidentiality: data pelanggan dan kredensial bocor

Nomor telepon, alamat, dan batas kredit pelanggan bisa dibaca pihak yang tidak berkepentingan. Kata sandi akun database juga tertulis langsung di `database/security.sql`, sehingga siapa pun yang bisa membuka repository ikut mengetahuinya.

Pengendalian yang ada: RBAC dengan least privilege, role_manager hanya boleh membaca kolom non-sensitif, view `v_customers_public` menyembunyikan telepon dan batas kredit, dan aplikasi memakai akun `app_backend`, bukan root.

Sisa risiko dan saran: kolom `phone` masih tersimpan polos di samping `phone_encrypted`, jadi sebaiknya hanya versi terenkripsi yang dipakai. Kata sandi dipindahkan ke variabel lingkungan dan diganti dengan yang baru.

### 2. Integrity: data berubah atau terhapus secara tidak sah

Contohnya stok diubah tanpa transaksi, pesanan dimanipulasi, atau perintah `DELETE` tanpa `WHERE`.

Pengendalian yang ada: foreign key, constraint CHECK (stok tidak boleh negatif, jumlah pesanan harus lebih dari 0), hak akses terbatas per role, dan trigger audit pada tabel orders dan products.

Sisa risiko dan saran: belum ada trigger untuk DELETE, dan tabel payments, customers, serta app_users belum diaudit. Trigger audit sebaiknya dilengkapi. Kolom changed_by juga memakai CURRENT_USER(), yang di dalam trigger mengembalikan akun pembuat trigger, bukan akun yang mengubah data, sehingga perlu diganti USER().

### 3. Availability: layanan atau data tidak tersedia

Penyebabnya bisa lonjakan pengguna, antrean row lock saat banyak checkout bersamaan, kerusakan disk, atau penghapusan massal.

Pengendalian yang ada: indeks pada kolom yang sering dicari, full backup harian, binary log, dan pemulihan PITR. Pada simulasi, pemulihan selesai dalam 62,89 detik, jauh di bawah target RTO 10 menit.

Sisa risiko dan saran: server masih tunggal, dan penyalinan binlog serta backup ke media kedua dan off-site masih perlu diotomasi.

## Tabel Subject-Access-Object

Sumber: perintah GRANT di `database/security.sql`. Role dipasangkan ke user: role_admin ke user_admin, role_operator ke user_operator, role_manager ke user_manager.

| No | Subject | Access | Object |
|---|---|---|---|
| 1 | role_admin | SELECT, INSERT, UPDATE, DELETE | offices |
| 2 | role_admin | SELECT, INSERT, UPDATE, DELETE | employees |
| 3 | role_admin | SELECT, INSERT, UPDATE, DELETE | productlines |
| 4 | role_admin | SELECT, INSERT, UPDATE, DELETE | products |
| 5 | role_admin | SELECT, INSERT, UPDATE, DELETE | customers |
| 6 | role_admin | SELECT, INSERT, UPDATE, DELETE | orders |
| 7 | role_admin | SELECT, INSERT, UPDATE, DELETE | orderdetails |
| 8 | role_admin | SELECT, INSERT, UPDATE, DELETE | payments |
| 9 | role_admin | SELECT, INSERT, UPDATE, DELETE | app_users |
| 10 | role_admin | SELECT | audit_logs |
| 11 | user_admin@localhost | SELECT, UPDATE + WITH GRANT OPTION | products |
| 12 | role_operator | SELECT | productlines |
| 13 | role_operator | SELECT, UPDATE (quantityInStock) | products |
| 14 | role_operator | SELECT | v_customers_public |
| 15 | role_operator | SELECT, INSERT, UPDATE | orders |
| 16 | role_operator | SELECT, INSERT, UPDATE | orderdetails |
| 17 | role_operator | SELECT, INSERT | payments |
| 18 | role_manager | SELECT (customerNumber, customerName, city, country), UPDATE (creditLimit) | customers |
| 19 | role_manager | SELECT | v_customers_public |
| 20 | role_manager | SELECT | products |
| 21 | role_manager | SELECT | orders |
| 22 | role_manager | SELECT | orderdetails |
| 23 | role_manager | SELECT | payments |
| 24 | role_manager | SELECT | audit_logs |
| 25 | app_backend@localhost | 'role_admin' TO 'user_admin'@'localhost'; GRANT 'role_operator' TO 'user_operator'@'localhost'; GRANT 'role_manager' TO 'user_manager'@'localhost'; SET DEFAULT ROLE ALL TO 'user_admin'@'localhost', 'user_operator'@'localhost', 'user_manager'@'localhost'; -- ----------------------------------------------------------------------------- -- 4. Prinsip Least Privilege: Akun Khusus Aplikasi Backend (bukan root) -- Hanya hak DML operasional yang dibutuhkan aplikasi; tanpa DROP, ALTER, -- GRANT OPTION, DELETE pada audit_logs, atau akses ke database lain. -- ----------------------------------------------------------------------------- CREATE USER IF NOT EXISTS 'app_backend'@'localhost' IDENTIFIED BY 'AppBackend_SBD_2026!'; GRANT SELECT, INSERT, UPDATE | offices |
| 26 | app_backend@localhost | SELECT, INSERT, UPDATE | employees |
| 27 | app_backend@localhost | SELECT, INSERT, UPDATE | productlines |
| 28 | app_backend@localhost | SELECT, INSERT, UPDATE, DELETE | products |
| 29 | app_backend@localhost | SELECT, INSERT, UPDATE, DELETE | customers |
| 30 | app_backend@localhost | SELECT, INSERT, UPDATE, DELETE | orders |
| 31 | app_backend@localhost | SELECT, INSERT, UPDATE, DELETE | orderdetails |
| 32 | app_backend@localhost | SELECT, INSERT, UPDATE | payments |
| 33 | app_backend@localhost | SELECT, INSERT, UPDATE | app_users |
| 34 | app_backend@localhost | SELECT, INSERT | audit_logs |
| 35 | app_backend@localhost | SELECT | v_customers_public |
