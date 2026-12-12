-- =============================================================================
-- Tahap 6A: Keamanan Database MySQL - Classic-Scale-DB
-- Mencakup: RBAC (3 Role + 3 User Uji), Prinsip Least Privilege (app_backend),
-- dan Trigger Audit Otomatis ke tabel audit_logs.
-- =============================================================================

USE classicmodels_sbd;

-- -----------------------------------------------------------------------------
-- 1. Pembersihan Role & User Lama (agar skrip idempotent jika dijalankan ulang)
-- -----------------------------------------------------------------------------
DROP USER IF EXISTS
  'user_admin'@'localhost',
  'user_operator'@'localhost',
  'user_manager'@'localhost',
  'app_backend'@'localhost';

DROP ROLE IF EXISTS
  'role_admin',
  'role_operator',
  'role_manager';

-- -----------------------------------------------------------------------------
-- 2. Pembuatan Role dan User Uji RBAC
-- -----------------------------------------------------------------------------
CREATE ROLE IF NOT EXISTS 'role_admin', 'role_operator', 'role_manager';

CREATE USER IF NOT EXISTS 'user_admin'@'localhost'    IDENTIFIED BY 'AdminSBD_2026!';
CREATE USER IF NOT EXISTS 'user_operator'@'localhost' IDENTIFIED BY 'OperatorSBD_2026!';
CREATE USER IF NOT EXISTS 'user_manager'@'localhost'  IDENTIFIED BY 'ManagerSBD_2026!';

-- -----------------------------------------------------------------------------
-- 3. Daftar Pengaturan Akses (Subject - Access - Object) untuk RBAC
--    Total lebih dari 10 perintah GRANT terpisah di luar kepemilikan (ownership)
-- -----------------------------------------------------------------------------

-- [A] role_admin: kendali penuh DML pada tabel operasional dan autentikasi,
--     hanya baca pada audit_logs (tanpa DDL DROP/ALTER global).
-- (1) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: offices
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.offices TO 'role_admin';
-- (2) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: employees
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.employees TO 'role_admin';
-- (3) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: productlines
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.productlines TO 'role_admin';
-- (4) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: products
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.products TO 'role_admin';
-- (5) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: customers
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.customers TO 'role_admin';
-- (6) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: orders
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orders TO 'role_admin';
-- (7) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: orderdetails
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orderdetails TO 'role_admin';
-- (8) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: payments
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.payments TO 'role_admin';
-- (9) Subject: role_admin | Access: SELECT, INSERT, UPDATE, DELETE | Object: app_users
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.app_users TO 'role_admin';
-- (10) Subject: role_admin | Access: SELECT | Object: audit_logs
GRANT SELECT ON classicmodels_sbd.audit_logs TO 'role_admin';
-- (11) Subject: user_admin@localhost | Access: SELECT, UPDATE + WITH GRANT OPTION | Object: products
--      Diberikan langsung ke user agar delegasi hak valid di MySQL 8/9.
GRANT SELECT, UPDATE ON classicmodels_sbd.products TO 'user_admin'@'localhost' WITH GRANT OPTION;

-- [B] role_operator: proses transaksi harian (orders, orderdetails, payments),
--     baca katalog & view publik, update stok produk saja (tanpa DELETE master/akses audit).
-- (12) Subject: role_operator | Access: SELECT | Object: productlines
GRANT SELECT ON classicmodels_sbd.productlines TO 'role_operator';
-- (13) Subject: role_operator | Access: SELECT, UPDATE(quantityInStock) | Object: products
GRANT SELECT, UPDATE (quantityInStock) ON classicmodels_sbd.products TO 'role_operator';
-- (14) Subject: role_operator | Access: SELECT | Object: v_customers_public
GRANT SELECT ON classicmodels_sbd.v_customers_public TO 'role_operator';
-- (15) Subject: role_operator | Access: SELECT, INSERT, UPDATE | Object: orders
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.orders TO 'role_operator';
-- (16) Subject: role_operator | Access: SELECT, INSERT, UPDATE | Object: orderdetails
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.orderdetails TO 'role_operator';
-- (17) Subject: role_operator | Access: SELECT, INSERT | Object: payments
GRANT SELECT, INSERT ON classicmodels_sbd.payments TO 'role_operator';

-- [C] role_manager: monitoring laporan penjualan, audit, dan penyesuaian creditLimit,
--     tanpa akses SELECT ke kolom sensitif phone / phone_encrypted pada customers.
-- (18) Subject: role_manager | Access: SELECT(kolom non-sensitif), UPDATE(creditLimit) | Object: customers
GRANT SELECT (customerNumber, customerName, city, country), UPDATE (creditLimit)
  ON classicmodels_sbd.customers TO 'role_manager';
-- (19) Subject: role_manager | Access: SELECT | Object: v_customers_public
GRANT SELECT ON classicmodels_sbd.v_customers_public TO 'role_manager';
-- (20) Subject: role_manager | Access: SELECT | Object: products
GRANT SELECT ON classicmodels_sbd.products TO 'role_manager';
-- (21) Subject: role_manager | Access: SELECT | Object: orders
GRANT SELECT ON classicmodels_sbd.orders TO 'role_manager';
-- (22) Subject: role_manager | Access: SELECT | Object: orderdetails
GRANT SELECT ON classicmodels_sbd.orderdetails TO 'role_manager';
-- (23) Subject: role_manager | Access: SELECT | Object: payments
GRANT SELECT ON classicmodels_sbd.payments TO 'role_manager';
-- (24) Subject: role_manager | Access: SELECT | Object: audit_logs
GRANT SELECT ON classicmodels_sbd.audit_logs TO 'role_manager';

-- Pemetaan Role ke User dan aktivasi otomatis saat login
GRANT 'role_admin'    TO 'user_admin'@'localhost';
GRANT 'role_operator' TO 'user_operator'@'localhost';
GRANT 'role_manager'  TO 'user_manager'@'localhost';

SET DEFAULT ROLE ALL TO
  'user_admin'@'localhost',
  'user_operator'@'localhost',
  'user_manager'@'localhost';

-- -----------------------------------------------------------------------------
-- 4. Prinsip Least Privilege: Akun Khusus Aplikasi Backend (bukan root)
--    Hanya hak DML operasional yang dibutuhkan aplikasi; tanpa DROP, ALTER,
--    GRANT OPTION, DELETE pada audit_logs, atau akses ke database lain.
-- -----------------------------------------------------------------------------
CREATE USER IF NOT EXISTS 'app_backend'@'localhost' IDENTIFIED BY 'AppBackend_SBD_2026!';

GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.offices TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.employees TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.productlines TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.products TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.customers TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orders TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orderdetails TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.payments TO 'app_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.app_users TO 'app_backend'@'localhost';
GRANT SELECT, INSERT ON classicmodels_sbd.audit_logs TO 'app_backend'@'localhost';
GRANT SELECT ON classicmodels_sbd.v_customers_public TO 'app_backend'@'localhost';

FLUSH PRIVILEGES;

-- -----------------------------------------------------------------------------
-- 5. Audit Sederhana: Trigger Otomatis ke tabel audit_logs
-- -----------------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_orders_after_insert;
DROP TRIGGER IF EXISTS trg_orders_after_update;
DROP TRIGGER IF EXISTS trg_products_after_update;

DELIMITER $$

-- Catat setiap pesanan baru yang masuk ke tabel orders
CREATE TRIGGER trg_orders_after_insert
AFTER INSERT ON orders
FOR EACH ROW
BEGIN
  INSERT INTO audit_logs (table_name, action_type, record_id, changed_by, details)
  VALUES (
    'orders',
    'INSERT',
    CAST(NEW.orderNumber AS CHAR),
    CURRENT_USER(),
    CONCAT('Order baru: customerNumber=', NEW.customerNumber, ', status=', NEW.status, ', orderDate=', NEW.orderDate)
  );
END$$

-- Catat perubahan status atau tanggal pengiriman pada tabel orders
CREATE TRIGGER trg_orders_after_update
AFTER UPDATE ON orders
FOR EACH ROW
BEGIN
  INSERT INTO audit_logs (table_name, action_type, record_id, changed_by, details)
  VALUES (
    'orders',
    'UPDATE',
    CAST(NEW.orderNumber AS CHAR),
    CURRENT_USER(),
    CONCAT(
      'status: ', OLD.status, ' -> ', NEW.status,
      '; shippedDate: ', IFNULL(CAST(OLD.shippedDate AS CHAR), 'NULL'),
      ' -> ', IFNULL(CAST(NEW.shippedDate AS CHAR), 'NULL')
    )
  );
END$$

-- Catat perubahan stok atau harga pada tabel products
CREATE TRIGGER trg_products_after_update
AFTER UPDATE ON products
FOR EACH ROW
BEGIN
  INSERT INTO audit_logs (table_name, action_type, record_id, changed_by, details)
  VALUES (
    'products',
    'UPDATE',
    NEW.productCode,
    CURRENT_USER(),
    CONCAT(
      'quantityInStock: ', OLD.quantityInStock, ' -> ', NEW.quantityInStock,
      '; buyPrice: ', OLD.buyPrice, ' -> ', NEW.buyPrice,
      '; MSRP: ', OLD.MSRP, ' -> ', NEW.MSRP
    )
  );
END$$

DELIMITER ;
