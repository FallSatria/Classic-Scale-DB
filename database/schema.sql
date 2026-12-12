CREATE DATABASE IF NOT EXISTS classicmodels_sbd
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

USE classicmodels_sbd;

-- 1. Tabel Master: Offices
CREATE TABLE offices (
  officeCode VARCHAR(10) NOT NULL,
  city VARCHAR(50) NOT NULL,
  phone VARCHAR(50) NOT NULL,
  addressLine1 VARCHAR(50) NOT NULL,
  addressLine2 VARCHAR(50) DEFAULT NULL,
  state VARCHAR(50) DEFAULT NULL,
  country VARCHAR(50) NOT NULL,
  postalCode VARCHAR(15) NOT NULL,
  territory VARCHAR(10) NOT NULL,
  PRIMARY KEY (officeCode)
) ENGINE=InnoDB;

-- 2. Tabel Master: Employees
CREATE TABLE employees (
  employeeNumber INT NOT NULL,
  lastName VARCHAR(50) NOT NULL,
  firstName VARCHAR(50) NOT NULL,
  extension VARCHAR(10) NOT NULL,
  email VARCHAR(100) NOT NULL,
  officeCode VARCHAR(10) NOT NULL,
  reportsTo INT DEFAULT NULL,
  jobTitle VARCHAR(50) NOT NULL,
  PRIMARY KEY (employeeNumber),
  UNIQUE KEY uq_employees_email (email),
  KEY idx_employees_reportsTo (reportsTo),
  KEY idx_employees_officeCode (officeCode),
  CONSTRAINT fk_employees_reportsTo FOREIGN KEY (reportsTo) REFERENCES employees (employeeNumber),
  CONSTRAINT fk_employees_officeCode FOREIGN KEY (officeCode) REFERENCES offices (officeCode)
) ENGINE=InnoDB;

-- 3. Tabel Master: Product Lines
CREATE TABLE productlines (
  productLine VARCHAR(50) NOT NULL,
  textDescription VARCHAR(4000) DEFAULT NULL,
  htmlDescription MEDIUMTEXT,
  image MEDIUMBLOB,
  PRIMARY KEY (productLine)
) ENGINE=InnoDB;

-- 4. Tabel Master: Products (>= 3.000 baris)
CREATE TABLE products (
  productCode VARCHAR(15) NOT NULL,
  productName VARCHAR(70) NOT NULL,
  productLine VARCHAR(50) NOT NULL,
  productScale VARCHAR(10) NOT NULL,
  productVendor VARCHAR(50) NOT NULL,
  productDescription TEXT NOT NULL,
  quantityInStock INT NOT NULL,
  buyPrice DECIMAL(10,2) NOT NULL,
  MSRP DECIMAL(10,2) NOT NULL,
  PRIMARY KEY (productCode),
  KEY idx_products_productLine (productLine),
  KEY idx_products_vendor_price (productVendor, buyPrice),
  CONSTRAINT chk_products_stock CHECK (quantityInStock >= 0),
  CONSTRAINT chk_products_price CHECK (buyPrice >= 0 AND MSRP >= 0),
  CONSTRAINT fk_products_productLine FOREIGN KEY (productLine) REFERENCES productlines (productLine)
) ENGINE=InnoDB;

-- 5. Tabel Master: Customers (>= 3.000 baris)
CREATE TABLE customers (
  customerNumber INT NOT NULL,
  customerName VARCHAR(50) NOT NULL,
  contactLastName VARCHAR(50) NOT NULL,
  contactFirstName VARCHAR(50) NOT NULL,
  phone VARCHAR(50) NOT NULL,
  phone_encrypted VARBINARY(255) DEFAULT NULL,
  addressLine1 VARCHAR(50) NOT NULL,
  addressLine2 VARCHAR(50) DEFAULT NULL,
  city VARCHAR(50) NOT NULL,
  state VARCHAR(50) DEFAULT NULL,
  postalCode VARCHAR(15) DEFAULT NULL,
  country VARCHAR(50) NOT NULL,
  salesRepEmployeeNumber INT DEFAULT NULL,
  creditLimit DECIMAL(10,2) DEFAULT NULL,
  PRIMARY KEY (customerNumber),
  KEY idx_customers_salesRep (salesRepEmployeeNumber),
  KEY idx_customers_city_credit (city, creditLimit),
  CONSTRAINT chk_customers_credit CHECK (creditLimit IS NULL OR creditLimit >= 0),
  CONSTRAINT fk_customers_salesRep FOREIGN KEY (salesRepEmployeeNumber) REFERENCES employees (employeeNumber)
) ENGINE=InnoDB;

-- 6. Tabel Transaksi: Orders (>= 5.000 baris)
CREATE TABLE orders (
  orderNumber INT NOT NULL AUTO_INCREMENT,
  orderDate DATE NOT NULL,
  requiredDate DATE NOT NULL,
  shippedDate DATE DEFAULT NULL,
  status VARCHAR(15) NOT NULL,
  comments TEXT,
  customerNumber INT NOT NULL,
  PRIMARY KEY (orderNumber),
  KEY idx_orders_customerNumber (customerNumber),
  KEY idx_orders_status_date (status, orderDate),
  KEY idx_orders_orderDate (orderDate),
  CONSTRAINT fk_orders_customer FOREIGN KEY (customerNumber) REFERENCES customers (customerNumber)
) ENGINE=InnoDB;

-- 7. Tabel Transaksi Besar: Order Details (>= 1.000.000 baris)
CREATE TABLE orderdetails (
  orderNumber INT NOT NULL,
  productCode VARCHAR(15) NOT NULL,
  quantityOrdered INT NOT NULL,
  priceEach DECIMAL(10,2) NOT NULL,
  orderLineNumber SMALLINT NOT NULL,
  PRIMARY KEY (orderNumber, productCode),
  KEY idx_orderdetails_productCode (productCode),
  CONSTRAINT chk_orderdetails_qty CHECK (quantityOrdered > 0),
  CONSTRAINT chk_orderdetails_price CHECK (priceEach >= 0),
  CONSTRAINT fk_orderdetails_order FOREIGN KEY (orderNumber) REFERENCES orders (orderNumber),
  CONSTRAINT fk_orderdetails_product FOREIGN KEY (productCode) REFERENCES products (productCode)
) ENGINE=InnoDB;

-- 8. Tabel Transaksi: Payments (>= 5.000 baris)
CREATE TABLE payments (
  customerNumber INT NOT NULL,
  checkNumber VARCHAR(50) NOT NULL,
  paymentDate DATE NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  PRIMARY KEY (customerNumber, checkNumber),
  KEY idx_payments_date (paymentDate),
  CONSTRAINT chk_payments_amount CHECK (amount > 0),
  CONSTRAINT fk_payments_customer FOREIGN KEY (customerNumber) REFERENCES customers (customerNumber)
) ENGINE=InnoDB;

-- 9. Tabel Autentikasi Aplikasi (Tahap 3 & 6)
CREATE TABLE app_users (
  user_id INT NOT NULL AUTO_INCREMENT,
  username VARCHAR(50) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin', 'operator', 'manager') NOT NULL,
  employeeNumber INT DEFAULT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  UNIQUE KEY uq_app_users_username (username),
  CONSTRAINT fk_app_users_employee FOREIGN KEY (employeeNumber) REFERENCES employees (employeeNumber)
) ENGINE=InnoDB;

-- 10. Tabel Audit Log (Tahap 6)
CREATE TABLE audit_logs (
  log_id BIGINT NOT NULL AUTO_INCREMENT,
  table_name VARCHAR(50) NOT NULL,
  action_type ENUM('INSERT', 'UPDATE', 'DELETE') NOT NULL,
  record_id VARCHAR(100) NOT NULL,
  changed_by VARCHAR(100) NOT NULL,
  changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  details TEXT,
  PRIMARY KEY (log_id),
  KEY idx_audit_table_time (table_name, changed_at)
) ENGINE=InnoDB;

-- View publik untuk menyembunyikan data sensitif pelanggan (Tahap 6)
CREATE OR REPLACE VIEW v_customers_public AS
SELECT
  customerNumber,
  customerName,
  city,
  country,
  salesRepEmployeeNumber
FROM customers;