"""Aplikasi Web FastAPI Classic-Scale-DB (Tahap 3 & Tahap 6B)."""

from decimal import Decimal
import math
from pathlib import Path
import time
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import mysql.connector

from backend.auth import (
    COOKIE_NAME,
    create_access_token,
    get_current_user,
    require_roles,
    verify_password,
)
from backend.config import AES_SECRET_KEY, DB_APP_USER, DB_NAME, JWT_EXPIRE_MINUTES
from backend.db import get_db_connection
from backend.schemas import (
    CheckoutRequest,
    CustomerCreate,
    CustomerUpdate,
    LoginRequest,
    ProductCreate,
    ProductUpdate,
)


STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Classic-Scale-DB API",
    description="Sistem Manajemen Order Skala Besar (1 Juta+ Baris) dengan Keamanan RBAC, AES, dan Transaksi ACID.",
    version="1.0.0",
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def serialize_row(row: dict) -> dict:
    """Konversi nilai Decimal/datetime/bytes dari MySQL agar aman diserialisasi ke JSON."""
    clean = {}
    for key, val in row.items():
        if isinstance(val, Decimal):
            clean[key] = float(val)
        elif isinstance(val, (bytes, bytearray)):
            clean[key] = val.hex()
        elif hasattr(val, "isoformat"):
            clean[key] = val.isoformat()
        else:
            clean[key] = val
    return clean


@app.get("/", include_in_schema=False)
def serve_frontend():
    """Sajikan antarmuka web utama pada root URL."""
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Halaman index.html belum tersedia.")
    return FileResponse(str(index_file))


@app.get("/api/health")
def health_check():
    """Cek kesehatan server aplikasi dan koneksi pool MySQL."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1, CURRENT_USER()")
        ok, current_user = cursor.fetchone()
        cursor.close()
    return {
        "status": "ok" if ok == 1 else "error",
        "database": DB_NAME,
        "db_user": DB_APP_USER,
        "mysql_session_user": current_user,
    }


# =============================================================================
# 1. AUTENTIKASI MULTI-ROLE (BCRYPT + JWT JSON & HTTPONLY COOKIE)
# =============================================================================
@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response):
    """Verifikasi kredensial dengan bcrypt lalu terbitkan JWT di JSON & HttpOnly cookie."""
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT user_id, username, password_hash, role, employeeNumber
            FROM app_users
            WHERE username = %s
            """,
            (payload.username.strip(),),
        )
        user = cursor.fetchone()
        cursor.close()

    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau password salah.",
        )

    user_info = {
        "user_id": user["user_id"],
        "username": user["username"],
        "role": user["role"],
        "employeeNumber": user["employeeNumber"],
    }
    token = create_access_token(user_info)

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_info,
    }


@app.get("/api/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    """Kembalikan profil user yang sedang aktif."""
    return {"user": current_user}


@app.post("/api/auth/logout")
def logout(response: Response):
    """Hapus cookie autentikasi untuk mengakhiri sesi."""
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"message": "Berhasil logout."}


# =============================================================================
# 2. CRUD PRODUCTS (Hanya admin/operator yang boleh Create/Update/Delete)
# =============================================================================
@app.get("/api/productlines")
def list_productlines(current_user: dict = Depends(get_current_user)):
    """Ambil daftar lini produk untuk keperluan filter & dropdown form."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT productLine FROM productlines ORDER BY productLine ASC")
        lines = [row[0] for row in cursor.fetchall()]
        cursor.close()
    return {"items": lines}


@app.get("/api/products")
def list_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=70),
    productLine: Optional[str] = Query(None, max_length=50),
    current_user: dict = Depends(get_current_user),
):
    """Daftar produk berpaginasi dengan opsi pencarian kode/nama dan filter kategori."""
    conditions = []
    params: list = []

    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append("(productCode LIKE %s OR productName LIKE %s)")
        params.extend([like, like])
    if productLine and productLine.strip():
        conditions.append("productLine = %s")
        params.append(productLine.strip())

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size

    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(f"SELECT COUNT(*) AS total FROM products {where_sql}", tuple(params))
        total = cursor.fetchone()["total"]

        cursor.execute(
            f"""
            SELECT productCode, productName, productLine, productScale,
                   productVendor, productDescription, quantityInStock, buyPrice, MSRP
            FROM products
            {where_sql}
            ORDER BY productCode ASC
            LIMIT %s OFFSET %s
            """,
            tuple(params + [page_size, offset]),
        )
        items = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": math.ceil(total / page_size) if total else 0,
    }


@app.post("/api/products", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Tambah produk baru (khusus role admin dan operator)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO products (
                    productCode, productName, productLine, productScale,
                    productVendor, productDescription, quantityInStock, buyPrice, MSRP
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    payload.productCode,
                    payload.productName,
                    payload.productLine,
                    payload.productScale,
                    payload.productVendor,
                    payload.productDescription,
                    payload.quantityInStock,
                    payload.buyPrice,
                    payload.MSRP,
                ),
            )
        except mysql.connector.Error as err:
            if err.errno == 1062:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Produk dengan kode '{payload.productCode}' sudah ada.",
                ) from err
            if err.errno == 1452:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"productLine '{payload.productLine}' tidak ditemukan di master productlines.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil ditambahkan.", "productCode": payload.productCode}


@app.put("/api/products/{productCode}")
def update_product(
    productCode: str,
    payload: ProductUpdate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Perbarui data produk (otomatis memicu trigger audit_logs)."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field yang diperbarui.")

    set_clauses = [f"{col} = %s" for col in updates.keys()]
    values = list(updates.values()) + [productCode]

    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"UPDATE products SET {', '.join(set_clauses)} WHERE productCode = %s",
                tuple(values),
            )
            if cursor.rowcount == 0:
                cursor.execute("SELECT 1 FROM products WHERE productCode = %s", (productCode,))
                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail=f"Produk '{productCode}' tidak ditemukan.",
                    )
        except mysql.connector.Error as err:
            if err.errno == 1452:
                raise HTTPException(status_code=400, detail="productLine tidak valid.") from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil diperbarui.", "productCode": productCode}


@app.delete("/api/products/{productCode}")
def delete_product(
    productCode: str,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Hapus produk dari katalog (ditolak bila sudah direferensikan di orderdetails)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM products WHERE productCode = %s", (productCode,))
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail=f"Produk '{productCode}' tidak ditemukan.",
                )
        except mysql.connector.Error as err:
            if err.errno == 1451:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Produk tidak dapat dihapus karena sudah tercatat pada transaksi orderdetails.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil dihapus.", "productCode": productCode}


# =============================================================================
# 3. CRUD CUSTOMERS (View publik untuk manager + AES_ENCRYPT pada phone)
# =============================================================================
@app.get("/api/customers")
def list_customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=50),
    current_user: dict = Depends(get_current_user),
):
    """Daftar pelanggan berpaginasi; role manager otomatis membaca v_customers_public."""
    conditions = []
    params: list = []

    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append("(customerName LIKE %s OR city LIKE %s OR country LIKE %s)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size
    is_manager = current_user["role"] == "manager"

    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)

        if is_manager:
            # Role manager hanya membaca View publik agar kolom sensitif tetap tersembunyi
            cursor.execute(f"SELECT COUNT(*) AS total FROM v_customers_public {where_sql}", tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(
                f"""
                SELECT customerNumber, customerName, city, country, salesRepEmployeeNumber
                FROM v_customers_public
                {where_sql}
                ORDER BY customerNumber ASC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [page_size, offset]),
            )
            source = "v_customers_public"
        else:
            cursor.execute(f"SELECT COUNT(*) AS total FROM customers {where_sql}", tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(
                f"""
                SELECT customerNumber, customerName, contactLastName, contactFirstName,
                       phone, LEFT(HEX(phone_encrypted), 20) AS phoneEncryptedPreview,
                       addressLine1, addressLine2, city, state, postalCode, country,
                       salesRepEmployeeNumber, creditLimit
                FROM customers
                {where_sql}
                ORDER BY customerNumber ASC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [page_size, offset]),
            )
            source = "customers"

        items = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    return {
        "source": source,
        "masked_for_role": is_manager,
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": math.ceil(total / page_size) if total else 0,
    }


@app.post("/api/customers", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Tambah pelanggan baru dan otomatis enkripsi phone ke phone_encrypted memakai AES."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cust_no = payload.customerNumber
            if cust_no is None:
                cursor.execute("SELECT COALESCE(MAX(customerNumber), 10000) + 1 FROM customers")
                cust_no = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO customers (
                    customerNumber, customerName, contactLastName, contactFirstName,
                    phone, phone_encrypted, addressLine1, addressLine2,
                    city, state, postalCode, country, salesRepEmployeeNumber, creditLimit
                ) VALUES (
                    %s, %s, %s, %s,
                    %s, AES_ENCRYPT(%s, %s), %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    cust_no,
                    payload.customerName,
                    payload.contactLastName,
                    payload.contactFirstName,
                    payload.phone,
                    payload.phone,
                    AES_SECRET_KEY,
                    payload.addressLine1,
                    payload.addressLine2,
                    payload.city,
                    payload.state,
                    payload.postalCode,
                    payload.country,
                    payload.salesRepEmployeeNumber,
                    payload.creditLimit,
                ),
            )
        except mysql.connector.Error as err:
            if err.errno == 1062:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Pelanggan dengan customerNumber {cust_no} sudah terdaftar.",
                ) from err
            if err.errno == 1452:
                raise HTTPException(
                    status_code=400,
                    detail="salesRepEmployeeNumber tidak ditemukan pada tabel employees.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {
        "message": "Pelanggan berhasil ditambahkan dengan nomor telepon terenkripsi AES.",
        "customerNumber": cust_no,
    }


@app.put("/api/customers/{customerNumber}")
def update_customer(
    customerNumber: int,
    payload: CustomerUpdate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Perbarui data pelanggan; jika phone diubah, otomatis perbarui phone_encrypted."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field yang diperbarui.")

    set_clauses = []
    values: list = []
    for col, val in updates.items():
        set_clauses.append(f"{col} = %s")
        values.append(val)
        if col == "phone" and val is not None:
            set_clauses.append("phone_encrypted = AES_ENCRYPT(%s, %s)")
            values.extend([val, AES_SECRET_KEY])

    values.append(customerNumber)

    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"UPDATE customers SET {', '.join(set_clauses)} WHERE customerNumber = %s",
                tuple(values),
            )
            if cursor.rowcount == 0:
                cursor.execute("SELECT 1 FROM customers WHERE customerNumber = %s", (customerNumber,))
                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail=f"Pelanggan {customerNumber} tidak ditemukan.",
                    )
        except mysql.connector.Error as err:
            if err.errno == 1452:
                raise HTTPException(status_code=400, detail="salesRepEmployeeNumber tidak valid.") from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Data pelanggan berhasil diperbarui.", "customerNumber": customerNumber}


@app.delete("/api/customers/{customerNumber}")
def delete_customer(
    customerNumber: int,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Hapus pelanggan (ditolak jika sudah memiliki histori orders/payments)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM customers WHERE customerNumber = %s", (customerNumber,))
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail=f"Pelanggan {customerNumber} tidak ditemukan.",
                )
        except mysql.connector.Error as err:
            if err.errno == 1451:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Pelanggan tidak dapat dihapus karena masih memiliki data orders/payments.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Pelanggan berhasil dihapus.", "customerNumber": customerNumber}


# =============================================================================
# 4. PENCARIAN & FILTER BERPAGINASI PADA TABEL BESAR ORDERDETAILS (>1 JUTA BARIS)
# =============================================================================
@app.get("/api/orderdetails")
def search_orderdetails(
    orderNumber: Optional[int] = Query(None, ge=1),
    productCode: Optional[str] = Query(None, max_length=15),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    """Cari orderdetails (>1 juta baris) dengan filter opsional & paginasi LIMIT/OFFSET."""
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=400, detail="min_price tidak boleh lebih besar dari max_price.")

    conditions = []
    params: list = []

    if orderNumber is not None:
        conditions.append("orderNumber = %s")
        params.append(orderNumber)
    if productCode and productCode.strip():
        conditions.append("productCode = %s")
        params.append(productCode.strip())
    if min_price is not None:
        conditions.append("priceEach >= %s")
        params.append(min_price)
    if max_price is not None:
        conditions.append("priceEach <= %s")
        params.append(max_price)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size

    t0 = time.perf_counter()
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(f"SELECT COUNT(*) AS total FROM orderdetails {where_sql}", tuple(params))
        total = cursor.fetchone()["total"]

        cursor.execute(
            f"""
            SELECT orderNumber, productCode, quantityOrdered, priceEach, orderLineNumber
            FROM orderdetails
            {where_sql}
            ORDER BY orderNumber ASC, productCode ASC
            LIMIT %s OFFSET %s
            """,
            tuple(params + [page_size, offset]),
        )
        items = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": math.ceil(total / page_size) if total else 0,
        "query_time_ms": elapsed_ms,
    }


# =============================================================================
# 5. TRANSAKSI MULTI-TABEL ACID (CHECKOUT DENGAN SELECT ... FOR UPDATE)
# =============================================================================
@app.post("/api/orders/checkout", status_code=status.HTTP_201_CREATED)
def checkout_order(
    payload: CheckoutRequest,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Checkout ACID multi-tabel: kunci stok FOR UPDATE, cek stok, kurangi stok, buat order & orderdetails."""
    # Gabungkan item dengan productCode sama dan urutkan kode untuk mencegah deadlock
    merged_qty: dict[str, int] = {}
    for item in payload.items or []:
        merged_qty[item.productCode] = merged_qty.get(item.productCode, 0) + item.quantityOrdered
    sorted_items = sorted(merged_qty.items(), key=lambda x: x[0])

    with get_db_connection(autocommit=False) as conn:
        cursor = conn.cursor(dictionary=True)
        try:
                for attempt in range(5):
                    try:
                        cursor.execute("START TRANSACTION")

                        # Pastikan pelanggan valid sebelum memproses transaksi
                        cursor.execute(
                            "SELECT customerNumber FROM customers WHERE customerNumber = %s",
                            (payload.customerNumber,),
                        )
                        if not cursor.fetchone():
                            conn.rollback()
                            raise HTTPException(
                                status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Pelanggan {payload.customerNumber} tidak ditemukan.",
                            )

                        locked_items = []
                        # 1) Kunci baris produk secara eksklusif (SELECT ... FOR UPDATE)
                        for prod_code, qty_ordered in sorted_items:
                            cursor.execute(
                                "SELECT quantityInStock, MSRP FROM products WHERE productCode = %s FOR UPDATE",
                                (prod_code,),
                            )
                            prod = cursor.fetchone()
                            if not prod:
                                conn.rollback()
                                raise HTTPException(
                                    status_code=status.HTTP_404_NOT_FOUND,
                                    detail=f"Produk '{prod_code}' tidak ditemukan.",
                                )

                            current_stock = int(prod["quantityInStock"])
                            unit_price = float(prod["MSRP"])

                            # 2) Validasi stok -> ROLLBACK dan HTTP 400 jika tidak mencukupi
                            if current_stock < qty_ordered:
                                conn.rollback()
                                raise HTTPException(
                                    status_code=status.HTTP_400_BAD_REQUEST,
                                    detail=(
                                        f"Stok produk '{prod_code}' tidak mencukupi "
                                        f"(tersedia: {current_stock}, diminta: {qty_ordered}). Transaksi dibatalkan."
                                    ),
                                )

                            locked_items.append((prod_code, qty_ordered, unit_price, current_stock - qty_ordered))

                        # 3) Kurangi stok produk, lalu INSERT ke orders dan orderdetails
                        for prod_code, qty_ordered, _unit_price, _remaining in locked_items:
                            cursor.execute(
                                "UPDATE products SET quantityInStock = quantityInStock - %s WHERE productCode = %s",
                                (qty_ordered, prod_code),
                            )

                        cursor.execute("SELECT COALESCE(MAX(orderNumber), 10425) + 1 AS next_order_no FROM orders")
                        order_number = int(cursor.fetchone()["next_order_no"])
                        cursor.execute(
                            """
                            INSERT INTO orders (orderNumber, orderDate, requiredDate, shippedDate, status, comments, customerNumber)
                            VALUES (%s, CURDATE(), DATE_ADD(CURDATE(), INTERVAL 7 DAY), NULL, 'In Process', %s, %s)
                            """
                            ,
                            (order_number, payload.comments or f"Checkout oleh {current_user['username']}", payload.customerNumber),
                        )

                        total_amount = 0.0
                        detail_summary = []
                        for line_no, (prod_code, qty_ordered, unit_price, remaining_stock) in enumerate(locked_items, start=1):
                            cursor.execute(
                                """
                                INSERT INTO orderdetails (orderNumber, productCode, quantityOrdered, priceEach, orderLineNumber)
                                VALUES (%s, %s, %s, %s, %s)
                                """,
                                (order_number, prod_code, qty_ordered, unit_price, line_no),
                            )
                            subtotal = round(qty_ordered * unit_price, 2)
                            total_amount = round(total_amount + subtotal, 2)
                            detail_summary.append({
                                "orderLineNumber": line_no,
                                "productCode": prod_code,
                                "quantityOrdered": qty_ordered,
                                "priceEach": unit_price,
                                "subtotal": subtotal,
                                "remainingStock": remaining_stock,
                            })

                        conn.commit()
                        break
                    except HTTPException:
                        raise
                    except mysql.connector.Error as err:
                        conn.rollback()
                        if getattr(err, "errno", None) in (1062, 1213, 1205) and attempt < 4:
                            import time
                            time.sleep(0.02 * (attempt + 1))
                            continue
                        raise HTTPException(status_code=500, detail=f"Transaksi gagal dan di-rollback: {err.msg}") from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil ditambahkan.", "productCode": payload.productCode}


@app.put("/api/products/{productCode}")
def update_product(
    productCode: str,
    payload: ProductUpdate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Perbarui data produk (otomatis memicu trigger audit_logs)."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field yang diperbarui.")

    set_clauses = [f"{col} = %s" for col in updates.keys()]
    values = list(updates.values()) + [productCode]

    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"UPDATE products SET {', '.join(set_clauses)} WHERE productCode = %s",
                tuple(values),
            )
            if cursor.rowcount == 0:
                cursor.execute("SELECT 1 FROM products WHERE productCode = %s", (productCode,))
                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail=f"Produk '{productCode}' tidak ditemukan.",
                    )
        except mysql.connector.Error as err:
            if err.errno == 1452:
                raise HTTPException(status_code=400, detail="productLine tidak valid.") from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil diperbarui.", "productCode": productCode}


@app.delete("/api/products/{productCode}")
def delete_product(
    productCode: str,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Hapus produk dari katalog (ditolak bila sudah direferensikan di orderdetails)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM products WHERE productCode = %s", (productCode,))
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail=f"Produk '{productCode}' tidak ditemukan.",
                )
        except mysql.connector.Error as err:
            if err.errno == 1451:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Produk tidak dapat dihapus karena sudah tercatat pada transaksi orderdetails.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Produk berhasil dihapus.", "productCode": productCode}


# =============================================================================
# 3. CRUD CUSTOMERS (View publik untuk manager + AES_ENCRYPT pada phone)
# =============================================================================
@app.get("/api/customers")
def list_customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=50),
    current_user: dict = Depends(get_current_user),
):
    """Daftar pelanggan berpaginasi; role manager otomatis membaca v_customers_public."""
    conditions = []
    params: list = []

    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append("(customerName LIKE %s OR city LIKE %s OR country LIKE %s)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size
    is_manager = current_user["role"] == "manager"

    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)

        if is_manager:
            # Role manager hanya membaca View publik agar kolom sensitif tetap tersembunyi
            cursor.execute(f"SELECT COUNT(*) AS total FROM v_customers_public {where_sql}", tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(
                f"""
                SELECT customerNumber, customerName, city, country, salesRepEmployeeNumber
                FROM v_customers_public
                {where_sql}
                ORDER BY customerNumber ASC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [page_size, offset]),
            )
            source = "v_customers_public"
        else:
            cursor.execute(f"SELECT COUNT(*) AS total FROM customers {where_sql}", tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(
                f"""
                SELECT customerNumber, customerName, contactLastName, contactFirstName,
                       phone, LEFT(HEX(phone_encrypted), 20) AS phoneEncryptedPreview,
                       addressLine1, addressLine2, city, state, postalCode, country,
                       salesRepEmployeeNumber, creditLimit
                FROM customers
                {where_sql}
                ORDER BY customerNumber ASC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [page_size, offset]),
            )
            source = "customers"

        items = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    return {
        "source": source,
        "masked_for_role": is_manager,
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": math.ceil(total / page_size) if total else 0,
    }


@app.post("/api/customers", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Tambah pelanggan baru dan otomatis enkripsi phone ke phone_encrypted memakai AES."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cust_no = payload.customerNumber
            if cust_no is None:
                cursor.execute("SELECT COALESCE(MAX(customerNumber), 10000) + 1 FROM customers")
                cust_no = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO customers (
                    customerNumber, customerName, contactLastName, contactFirstName,
                    phone, phone_encrypted, addressLine1, addressLine2,
                    city, state, postalCode, country, salesRepEmployeeNumber, creditLimit
                ) VALUES (
                    %s, %s, %s, %s,
                    %s, AES_ENCRYPT(%s, %s), %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    cust_no,
                    payload.customerName,
                    payload.contactLastName,
                    payload.contactFirstName,
                    payload.phone,
                    payload.phone,
                    AES_SECRET_KEY,
                    payload.addressLine1,
                    payload.addressLine2,
                    payload.city,
                    payload.state,
                    payload.postalCode,
                    payload.country,
                    payload.salesRepEmployeeNumber,
                    payload.creditLimit,
                ),
            )
        except mysql.connector.Error as err:
            if err.errno == 1062:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Pelanggan dengan customerNumber {cust_no} sudah terdaftar.",
                ) from err
            if err.errno == 1452:
                raise HTTPException(
                    status_code=400,
                    detail="salesRepEmployeeNumber tidak ditemukan pada tabel employees.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {
        "message": "Pelanggan berhasil ditambahkan dengan nomor telepon terenkripsi AES.",
        "customerNumber": cust_no,
    }


@app.put("/api/customers/{customerNumber}")
def update_customer(
    customerNumber: int,
    payload: CustomerUpdate,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Perbarui data pelanggan; jika phone diubah, otomatis perbarui phone_encrypted."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field yang diperbarui.")

    set_clauses = []
    values: list = []
    for col, val in updates.items():
        set_clauses.append(f"{col} = %s")
        values.append(val)
        if col == "phone" and val is not None:
            set_clauses.append("phone_encrypted = AES_ENCRYPT(%s, %s)")
            values.extend([val, AES_SECRET_KEY])

    values.append(customerNumber)

    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"UPDATE customers SET {', '.join(set_clauses)} WHERE customerNumber = %s",
                tuple(values),
            )
            if cursor.rowcount == 0:
                cursor.execute("SELECT 1 FROM customers WHERE customerNumber = %s", (customerNumber,))
                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail=f"Pelanggan {customerNumber} tidak ditemukan.",
                    )
        except mysql.connector.Error as err:
            if err.errno == 1452:
                raise HTTPException(status_code=400, detail="salesRepEmployeeNumber tidak valid.") from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Data pelanggan berhasil diperbarui.", "customerNumber": customerNumber}


@app.delete("/api/customers/{customerNumber}")
def delete_customer(
    customerNumber: int,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Hapus pelanggan (ditolak jika sudah memiliki histori orders/payments)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM customers WHERE customerNumber = %s", (customerNumber,))
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail=f"Pelanggan {customerNumber} tidak ditemukan.",
                )
        except mysql.connector.Error as err:
            if err.errno == 1451:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Pelanggan tidak dapat dihapus karena masih memiliki data orders/payments.",
                ) from err
            raise HTTPException(status_code=400, detail=err.msg) from err
        finally:
            cursor.close()

    return {"message": "Pelanggan berhasil dihapus.", "customerNumber": customerNumber}


# =============================================================================
# 4. PENCARIAN & FILTER BERPAGINASI PADA TABEL BESAR ORDERDETAILS (>1 JUTA BARIS)
# =============================================================================
@app.get("/api/orderdetails")
def search_orderdetails(
    orderNumber: Optional[int] = Query(None, ge=1),
    productCode: Optional[str] = Query(None, max_length=15),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    """Cari orderdetails (>1 juta baris) dengan filter opsional & paginasi LIMIT/OFFSET."""
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=400, detail="min_price tidak boleh lebih besar dari max_price.")

    conditions = []
    params: list = []

    if orderNumber is not None:
        conditions.append("orderNumber = %s")
        params.append(orderNumber)
    if productCode and productCode.strip():
        conditions.append("productCode = %s")
        params.append(productCode.strip())
    if min_price is not None:
        conditions.append("priceEach >= %s")
        params.append(min_price)
    if max_price is not None:
        conditions.append("priceEach <= %s")
        params.append(max_price)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size

    t0 = time.perf_counter()
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(f"SELECT COUNT(*) AS total FROM orderdetails {where_sql}", tuple(params))
        total = cursor.fetchone()["total"]

        cursor.execute(
            f"""
            SELECT orderNumber, productCode, quantityOrdered, priceEach, orderLineNumber
            FROM orderdetails
            {where_sql}
            ORDER BY orderNumber ASC, productCode ASC
            LIMIT %s OFFSET %s
            """,
            tuple(params + [page_size, offset]),
        )
        items = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": math.ceil(total / page_size) if total else 0,
        "query_time_ms": elapsed_ms,
    }


# =============================================================================
# 5. TRANSAKSI MULTI-TABEL ACID (CHECKOUT DENGAN SELECT ... FOR UPDATE)
# =============================================================================
@app.post("/api/orders/checkout", status_code=status.HTTP_201_CREATED)
def checkout_order(
    payload: CheckoutRequest,
    current_user: dict = Depends(require_roles("admin", "operator")),
):
    """Checkout ACID multi-tabel: kunci stok FOR UPDATE, cek stok, kurangi stok, buat order & orderdetails."""
    # Gabungkan item dengan productCode sama dan urutkan kode untuk mencegah deadlock
    merged_qty: dict[str, int] = {}
    for item in payload.items or []:
        merged_qty[item.productCode] = merged_qty.get(item.productCode, 0) + item.quantityOrdered
    sorted_items = sorted(merged_qty.items(), key=lambda x: x[0])

    with get_db_connection(autocommit=False) as conn:
        cursor = conn.cursor(dictionary=True)
        try:
                for attempt in range(5):
                        cursor.execute("START TRANSACTION")

                        # Pastikan pelanggan valid sebelum memproses transaksi
                        cursor.execute(
                            "SELECT customerNumber FROM customers WHERE customerNumber = %s",
                            (payload.customerNumber,),
                        )
                        if not cursor.fetchone():
                            conn.rollback()
                            raise HTTPException(
                                status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Pelanggan {payload.customerNumber} tidak ditemukan.",
                            )

                        locked_items = []
                        # 1) Kunci baris produk secara eksklusif (SELECT ... FOR UPDATE)
                        for prod_code, qty_ordered in sorted_items:
                            cursor.execute(
                                "SELECT quantityInStock, MSRP FROM products WHERE productCode = %s FOR UPDATE",
                                (prod_code,),
                            )
                            prod = cursor.fetchone()
                            if not prod:
                                conn.rollback()
                                raise HTTPException(
                                    status_code=status.HTTP_404_NOT_FOUND,
                                    detail=f"Produk '{prod_code}' tidak ditemukan.",
                                )

                            current_stock = int(prod["quantityInStock"])
                            unit_price = float(prod["MSRP"])

                            # 2) Validasi stok -> ROLLBACK dan HTTP 400 jika tidak mencukupi
                            if current_stock < qty_ordered:
                                conn.rollback()
                                raise HTTPException(
                                    status_code=status.HTTP_400_BAD_REQUEST,
                                    detail=(
                                        f"Stok produk '{prod_code}' tidak mencukupi "
                                        f"(tersedia: {current_stock}, diminta: {qty_ordered}). Transaksi dibatalkan."
                                    ),
                                )

                            locked_items.append((prod_code, qty_ordered, unit_price, current_stock - qty_ordered))

                        # 3) Kurangi stok produk, lalu INSERT ke orders dan orderdetails
                        for prod_code, qty_ordered, _unit_price, _remaining in locked_items:
                            cursor.execute(
                                "UPDATE products SET quantityInStock = quantityInStock - %s WHERE productCode = %s",
                                (qty_ordered, prod_code),
                            )

                        cursor.execute("SELECT COALESCE(MAX(orderNumber), 10425) + 1 AS next_order_no FROM orders")
                        order_number = int(cursor.fetchone()["next_order_no"])
                        cursor.execute(
                            """
                            INSERT INTO orders (orderNumber, orderDate, requiredDate, shippedDate, status, comments, customerNumber)
                            VALUES (%s, CURDATE(), DATE_ADD(CURDATE(), INTERVAL 7 DAY), NULL, 'In Process', %s, %s)
                            """
                            ,
                            (order_number, payload.comments or f"Checkout oleh {current_user['username']}", payload.customerNumber),
                        )

                        total_amount = 0.0
                        detail_summary = []
                        for line_no, (prod_code, qty_ordered, unit_price, remaining_stock) in enumerate(locked_items, start=1):
                            cursor.execute(
                                """
                                INSERT INTO orderdetails (orderNumber, productCode, quantityOrdered, priceEach, orderLineNumber)
                                VALUES (%s, %s, %s, %s, %s)
                                """,
                                (order_number, prod_code, qty_ordered, unit_price, line_no),
                            )
                            subtotal = round(qty_ordered * unit_price, 2)
                            total_amount = round(total_amount + subtotal, 2)
                            detail_summary.append({
                                "orderLineNumber": line_no,
                                "productCode": prod_code,
                                "quantityOrdered": qty_ordered,
                                "priceEach": unit_price,
                                "subtotal": subtotal,
                                "remainingStock": remaining_stock,
                            })

                            conn.commit()
        except HTTPException:
            raise
        except mysql.connector.Error as err:
            conn.rollback()
            raise HTTPException(status_code=500, detail=f"Transaksi gagal dan di-rollback: {err.msg}") from err
        finally:
            cursor.close()

    return {
        "message": "Checkout berhasil (COMMIT transaksi ACID).",
        "orderNumber": order_number,
        "customerNumber": payload.customerNumber,
        "status": "In Process",
        "totalAmount": total_amount,
        "items": detail_summary,
    }


# =============================================================================
# 6. LAPORAN / AGREGASI (PENJUALAN BULANAN & TOP PRODUK TERLARIS)
# =============================================================================
@app.get("/api/reports/monthly-sales")
def report_monthly_sales(
    year: int = Query(2025, ge=2020, le=2030),
    current_user: dict = Depends(get_current_user),
):
    """Agregasi total transaksi & omzet bulanan menggunakan range filter ramah indeks."""
    start_date = f"{year}-01-01"
    end_date = f"{year + 1}-01-01"

    t0 = time.perf_counter()
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT
                MONTH(o.orderDate) AS month,
                COUNT(DISTINCT o.orderNumber) AS total_orders,
                SUM(od.quantityOrdered) AS total_quantity,
                ROUND(SUM(od.quantityOrdered * od.priceEach), 2) AS total_revenue
            FROM orders o
            JOIN orderdetails od ON o.orderNumber = od.orderNumber
            WHERE o.orderDate >= %s AND o.orderDate < %s
            GROUP BY MONTH(o.orderDate)
            ORDER BY month ASC
            """,
            (start_date, end_date),
        )
        rows = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "year": year,
        "query_time_ms": elapsed_ms,
        "months": rows,
    }


@app.get("/api/reports/top-products")
def report_top_products(
    limit: int = Query(10, ge=1, le=50),
    current_user: dict = Depends(get_current_user),
):
    """Agregasi Top N produk terlaris berdasarkan total kuantitas terjual dan omzet."""
    t0 = time.perf_counter()
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT
                p.productCode,
                p.productName,
                p.productLine,
                SUM(od.quantityOrdered) AS total_quantity_sold,
                COUNT(DISTINCT od.orderNumber) AS total_orders,
                ROUND(SUM(od.quantityOrdered * od.priceEach), 2) AS total_revenue
            FROM orderdetails od
            JOIN products p ON od.productCode = p.productCode
            GROUP BY p.productCode, p.productName, p.productLine
            ORDER BY total_quantity_sold DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "limit": limit,
        "query_time_ms": elapsed_ms,
        "items": rows,
    }


# =============================================================================
# 7. DEMO KEAMANAN (SQL INJECTION RENTAN VS AMAN + AUDIT LOGS)
# =============================================================================
@app.get("/api/security/sqli-vulnerable")
def demo_sqli_vulnerable(
    customerName: str = Query(..., min_length=1, max_length=200),
    current_user: dict = Depends(get_current_user),
):
    """[DEMO LOKAL] Versi RENTAN memakai string concatenation langsung (jangan dipakai di produksi)."""
    raw_query = (
        "SELECT customerNumber, customerName, city, country "
        f"FROM customers WHERE customerName = '{customerName}' LIMIT 25"
    )
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(raw_query)
            rows = [serialize_row(r) for r in cursor.fetchall()]
        except mysql.connector.Error as err:
            raise HTTPException(
                status_code=400,
                detail=f"Error sintaks SQL pada query rentan: {err.msg}",
            ) from err
        finally:
            cursor.close()

    return {
        "mode": "vulnerable",
        "warning": "Endpoint ini sengaja rentan SQL Injection untuk pembuktian edukatif lokal.",
        "executed_query": raw_query,
        "count": len(rows),
        "rows": rows,
    }


@app.get("/api/security/sqli-safe")
def demo_sqli_safe(
    customerName: str = Query(..., min_length=1, max_length=100),
    current_user: dict = Depends(get_current_user),
):
    """Versi AMAN memakai prepared statement (%s) dan validasi input."""
    safe_sql = (
        "SELECT customerNumber, customerName, city, country "
        "FROM customers WHERE customerName = %s LIMIT 25"
    )
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(safe_sql, (customerName,))
        rows = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    return {
        "mode": "safe",
        "parameterized_query": safe_sql,
        "bound_param": customerName,
        "count": len(rows),
        "rows": rows,
    }


@app.get("/api/security/audit-logs")
def get_audit_logs(
    current_user: dict = Depends(require_roles("admin", "manager")),
):
    """Menampilkan 20 catatan audit terbaru dari tabel audit_logs."""
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT log_id, table_name, action_type, record_id, changed_by, changed_at, details
            FROM audit_logs
            ORDER BY log_id DESC
            LIMIT 20
            """
        )
        rows = [serialize_row(r) for r in cursor.fetchall()]
        cursor.close()

    return {"count": len(rows), "items": rows}


# =============================================================================
# 8. RIWAYAT PEMBELIAN CUSTOMER (READ-ONLY UNTUK PORTAL PEMBELIAN CUSTOMER)
# =============================================================================
@app.get("/api/customers/{customer_number}/orders")
def get_customer_orders(
    customer_number: int,
    limit: int = Query(50, ge=1, le=50),
    current_user: dict = Depends(get_current_user),
):
    """Ambil daftar riwayat pesanan terbaru milik customer tertentu (orders JOIN orderdetails & products)."""
    with get_db_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT orderNumber, orderDate, requiredDate, shippedDate, status, comments, customerNumber
                FROM orders
                WHERE customerNumber = %s
                ORDER BY orderNumber DESC
                LIMIT %s
                """,
                (customer_number, limit),
            )
            orders = [serialize_row(r) for r in cursor.fetchall()]

            if not orders:
                return {"customerNumber": customer_number, "count": 0, "items": []}

            order_numbers = [int(o["orderNumber"]) for o in orders]
            placeholders = ", ".join(["%s"] * len(order_numbers))
            cursor.execute(
                f"""
                SELECT
                    od.orderNumber,
                    od.orderLineNumber,
                    od.productCode,
                    p.productName,
                    od.quantityOrdered,
                    od.priceEach,
                    ROUND(od.quantityOrdered * od.priceEach, 2) AS subtotal,
                    p.quantityInStock AS remainingStock
                FROM orderdetails od
                JOIN products p ON od.productCode = p.productCode
                WHERE od.orderNumber IN ({placeholders})
                ORDER BY od.orderNumber DESC, od.orderLineNumber ASC
                """,
                tuple(order_numbers),
            )
            details = [serialize_row(r) for r in cursor.fetchall()]
        finally:
            cursor.close()

    items_by_order: dict[int, list[dict]] = {}
    for d in details:
        ord_no = int(d["orderNumber"])
        items_by_order.setdefault(ord_no, []).append({
            "orderLineNumber": int(d["orderLineNumber"]),
            "productCode": d["productCode"],
            "productName": d["productName"],
            "quantityOrdered": int(d["quantityOrdered"]),
            "priceEach": float(d["priceEach"]),
            "subtotal": float(d["subtotal"]),
            "remainingStock": int(d["remainingStock"]),
        })

    result_orders = []
    for o in orders:
        ord_no = int(o["orderNumber"])
        line_items = items_by_order.get(ord_no, [])
        total_qty = sum(int(i["quantityOrdered"]) for i in line_items)
        total_amount = round(sum(float(i["subtotal"]) for i in line_items), 2)
        if line_items:
            first_name = line_items[0]["productName"]
            product_summary = (
                first_name if len(line_items) == 1 else f"{first_name} (+{len(line_items) - 1} lainnya)"
            )
            primary_code = line_items[0]["productCode"]
        else:
            product_summary = "-"
            primary_code = "-"

        result_orders.append({
            "orderNumber": ord_no,
            "customerNumber": int(o["customerNumber"]),
            "orderDate": o["orderDate"],
            "requiredDate": o["requiredDate"],
            "shippedDate": o["shippedDate"],
            "status": o["status"],
            "comments": o["comments"],
            "primaryProductCode": primary_code,
            "productSummary": product_summary,
            "totalQuantity": total_qty,
            "totalAmount": total_amount,
            "items": line_items,
        })

    return {
        "customerNumber": customer_number,
        "count": len(result_orders),
        "items": result_orders,
    }
