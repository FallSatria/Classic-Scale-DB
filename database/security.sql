USE classicmodels_sbd;

-- Bersihkan user dan role lama agar skrip aman dijalankan ulang.
DROP USER IF EXISTS
  'user_admin'@'localhost',
  'user_operator'@'localhost',
  'user_manager'@'localhost',
  'app_backend'@'localhost';

DROP ROLE IF EXISTS
  'role_admin',
  'role_operator',
  'role_manager';

-- Role dan user uji RBAC.
CREATE ROLE IF NOT EXISTS 'role_admin', 'role_operator', 'role_manager';

CREATE USER IF NOT EXISTS 'user_admin'@'localhost'    IDENTIFIED BY 'AdminSBD_2026!';
CREATE USER IF NOT EXISTS 'user_operator'@'localhost' IDENTIFIED BY 'OperatorSBD_2026!';
CREATE USER IF NOT EXISTS 'user_manager'@'localhost'  IDENTIFIED BY 'ManagerSBD_2026!';

-- Hak akses role_admin: DML penuh tabel operasional dan autentikasi, hanya baca audit_logs.
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.offices TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.employees TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.productlines TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.products TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.customers TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orders TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.orderdetails TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.payments TO 'role_admin';
GRANT SELECT, INSERT, UPDATE, DELETE ON classicmodels_sbd.app_users TO 'role_admin';
GRANT SELECT ON classicmodels_sbd.audit_logs TO 'role_admin';
-- Diberikan langsung ke user_admin agar delegasi WITH GRANT OPTION valid di MySQL 8/9.
GRANT SELECT, UPDATE ON classicmodels_sbd.products TO 'user_admin'@'localhost' WITH GRANT OPTION;

-- Hak akses role_operator: transaksi harian, katalog, view publik, dan update stok saja.
GRANT SELECT ON classicmodels_sbd.productlines TO 'role_operator';
GRANT SELECT, UPDATE (quantityInStock) ON classicmodels_sbd.products TO 'role_operator';
GRANT SELECT ON classicmodels_sbd.v_customers_public TO 'role_operator';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.orders TO 'role_operator';
GRANT SELECT, INSERT, UPDATE ON classicmodels_sbd.orderdetails TO 'role_operator';
GRANT SELECT, INSERT ON classicmodels_sbd.payments TO 'role_operator';

-- Hak akses role_manager: laporan, audit, dan update creditLimit tanpa akses kolom telepon.
GRANT SELECT (customerNumber, customerName, city, country), UPDATE (creditLimit)
  ON classicmodels_sbd.customers TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.v_customers_public TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.products TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.orders TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.orderdetails TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.payments TO 'role_manager';
GRANT SELECT ON classicmodels_sbd.audit_logs TO 'role_manager';

-- Pemetaan role ke user dan aktivasi otomatis saat login.
GRANT 'role_admin'    TO 'user_admin'@'localhost';
GRANT 'role_operator' TO 'user_operator'@'localhost';
GRANT 'role_manager'  TO 'user_manager'@'localhost';

SET DEFAULT ROLE ALL TO
  'user_admin'@'localhost',
  'user_operator'@'localhost',
  'user_manager'@'localhost';

-- Akun aplikasi least privilege (bukan root): hanya DML operasional, tanpa DDL atau DELETE audit_logs.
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

-- Trigger audit otomatis ke tabel audit_logs.
DROP TRIGGER IF EXISTS trg_orders_after_insert;
DROP TRIGGER IF EXISTS trg_orders_after_update;
DROP TRIGGER IF EXISTS trg_products_after_update;

DELIMITER $$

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
