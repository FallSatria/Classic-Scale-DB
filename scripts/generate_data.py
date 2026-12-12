"""Skrip generator dan loader data skala besar untuk database classicmodels_sbd."""

from bisect import bisect_left
from datetime import date, timedelta
from pathlib import Path
import csv
import os
import random
import time

from faker import Faker
import mysql.connector


# Konfigurasi koneksi database dan lokasi file
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_NAME = os.environ.get("DB_NAME", "classicmodels_sbd")
DB_USER = os.environ.get("DB_USER", "root")
DB_PASS = os.environ.get("DB_PASS", "")

UPLOAD_DIR = Path(r"D:\Uploads")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
JMETER_OUTPUT = PROJECT_ROOT / "jmeter" / "test_data.csv"

# Target jumlah baris setiap tabel
NUM_OFFICES = 10
NUM_EMPLOYEES = 50
NUM_PRODUCTS = 5_000
NUM_CUSTOMERS = 10_000
NUM_ORDERS = 250_000
MIN_ORDERDETAILS = 1_000_000
NUM_PAYMENTS = 20_000
NUM_JMETER_SAMPLES = 2_000

SEED = 42

# Daftar 8 lini produk dengan bobot tidak seragam agar realistis
PRODUCT_LINES = [
    ("Classic Cars", 0.24, "Replika mobil klasik ikonik era 1950 hingga 1970 dengan detail interior lengkap."),
    ("Vintage Cars", 0.17, "Koleksi mobil antik pra-perang dan awal abad ke-20 berbahan die-cast."),
    ("Motorcycles", 0.14, "Model sepeda motor balap, cruiser, dan touring dengan detail mesin presisi."),
    ("Sports Cars", 0.13, "Miniatur mobil sport modern dan supercar dengan aerodinamika autentik."),
    ("Trucks and Buses", 0.10, "Kendaraan komersial, truk logistik, pemadam kebakaran, dan bus kota klasik."),
    ("Planes", 0.09, "Replika pesawat komersial, baling-baling bersejarah, dan jet penerbangan."),
    ("Ships", 0.07, "Model kapal layar klasik, kapal pesiar, dan kapal kargo skala koleksi."),
    ("Trains", 0.06, "Lokomotif uap, kereta diesel, dan rangkaian gerbong penumpang bergaya klasik."),
]

PRODUCT_SCALES = ["1:10", "1:12", "1:18", "1:24", "1:32", "1:50", "1:72"]
SCALE_WEIGHTS = [0.06, 0.10, 0.28, 0.24, 0.14, 0.10, 0.08]

VENDORS = [
    ("Classic Metal Creations", 0.13),
    ("Autoart Studio Design", 0.11),
    ("Min Lin Diecast", 0.10),
    ("Exoto Designs", 0.09),
    ("Gearbox Collectibles", 0.08),
    ("Motor City Art Classics", 0.08),
    ("Highway 66 Mini Classics", 0.07),
    ("Studio M Art Models", 0.07),
    ("Second Gear Diecast", 0.06),
    ("Unimax Art Galleries", 0.06),
    ("Carousel DieCast Legends", 0.05),
    ("Welly Diecast Productions", 0.04),
    ("Red Start Diecast", 0.03),
    ("Nusantara Scale Works", 0.03),
]

# Data kantor cabang (10 kantor lintas wilayah)
OFFICE_LOCATIONS = [
    ("1", "Jakarta", "DKI Jakarta", "Indonesia", "10220", "APAC"),
    ("2", "Surabaya", "Jawa Timur", "Indonesia", "60271", "APAC"),
    ("3", "Singapore", "", "Singapore", "048619", "APAC"),
    ("4", "Tokyo", "Tokyo", "Japan", "100-0005", "APAC"),
    ("5", "Sydney", "NSW", "Australia", "2000", "APAC"),
    ("6", "New York", "NY", "USA", "10018", "NA"),
    ("7", "San Francisco", "CA", "USA", "94107", "NA"),
    ("8", "London", "", "UK", "EC2N 4AY", "EMEA"),
    ("9", "Paris", "", "France", "75008", "EMEA"),
    ("10", "Berlin", "", "Germany", "10117", "EMEA"),
]

# Distribusi kota pelanggan tidak seragam (kota hub utama mendominasi)
CUSTOMER_CITIES = [
    # Tier 1 (~46% pelanggan)
    ("Jakarta", "DKI Jakarta", "Indonesia", 0.14),
    ("New York", "NY", "USA", 0.10),
    ("London", "", "UK", 0.08),
    ("Tokyo", "Tokyo", "Japan", 0.07),
    ("Singapore", "", "Singapore", 0.07),
    # Tier 2 (~34% pelanggan)
    ("Surabaya", "Jawa Timur", "Indonesia", 0.055),
    ("Bandung", "Jawa Barat", "Indonesia", 0.050),
    ("Los Angeles", "CA", "USA", 0.045),
    ("Chicago", "IL", "USA", 0.035),
    ("Paris", "", "France", 0.035),
    ("Berlin", "", "Germany", 0.030),
    ("Sydney", "NSW", "Australia", 0.030),
    ("Osaka", "Osaka", "Japan", 0.030),
    ("Toronto", "ON", "Canada", 0.030),
    # Tier 3 (~20% pelanggan)
    ("Medan", "Sumatera Utara", "Indonesia", 0.022),
    ("Semarang", "Jawa Tengah", "Indonesia", 0.020),
    ("Makassar", "Sulawesi Selatan", "Indonesia", 0.018),
    ("Yogyakarta", "DI Yogyakarta", "Indonesia", 0.018),
    ("Madrid", "", "Spain", 0.017),
    ("Milan", "", "Italy", 0.016),
    ("Amsterdam", "", "Netherlands", 0.015),
    ("Seoul", "", "South Korea", 0.015),
    ("Melbourne", "VIC", "Australia", 0.015),
    ("Boston", "MA", "USA", 0.014),
    ("Seattle", "WA", "USA", 0.012),
    ("Munich", "Bavaria", "Germany", 0.010),
    ("Auckland", "", "New Zealand", 0.008),
]

ORDER_COMMENTS_BY_STATUS = {
    "Shipped": [
        "Pesanan dikirim sesuai jadwal dan dikemas dengan pelindung tambahan.",
        "Pengiriman prioritas untuk pelanggan korporat.",
        "Pelanggan meminta faktur fisik disertakan dalam paket.",
        "Konfirmasi pengiriman telah dikirim melalui email.",
    ],
    "Resolved": [
        "Kendala keterlambatan kurir sudah diselesaikan bersama pelanggan.",
        "Selisih item berhasil diganti dan pesanan dinyatakan selesai.",
        "Verifikasi ulang pembayaran selesai, pengiriman tuntas.",
    ],
    "Cancelled": [
        "Pelanggan membatalkan pesanan sebelum proses pengepakan.",
        "Pembatalan akibat perubahan jadwal proyek pelanggan.",
        "Stok varian warna tidak sesuai permintaan khusus pelanggan.",
    ],
    "In Process": [
        "Pesanan sedang dalam antrean pengepakan di gudang utama.",
        "Menunggu verifikasi dokumen pengiriman ekspor.",
        "Sedang disiapkan untuk pengambilan kurir hari ini.",
    ],
    "On Hold": [
        "Pesanan ditahan sementara karena batas kredit pelanggan terlampaui.",
        "Menunggu konfirmasi alamat pengiriman terbaru dari pelanggan.",
        "Verifikasi pembayaran transfer bank masih berlangsung.",
    ],
    "Disputed": [
        "Pelanggan melaporkan kerusakan kemasan saat paket diterima.",
        "Klaim ketidaksesuaian harga satuan sedang ditinjau tim keuangan.",
        "Pelanggan mengajukan komplain keterlambatan pengiriman.",
    ],
}

TABLES_LOAD_ORDER = [
    "offices",
    "employees",
    "productlines",
    "products",
    "customers",
    "orders",
    "orderdetails",
    "payments",
]


def clean_text(value: str, max_len: int) -> str:
    """Bersihkan karakter pemecah CSV dan potong sesuai panjang kolom."""
    cleaned = (
        value.replace("\r", " ")
        .replace("\n", " ")
        .replace("\t", " ")
        .replace('"', "")
        .replace("\\", "")
        .strip()
    )
    return cleaned[:max_len]


def build_cum_weights(weights: list[float]) -> tuple[list[float], float]:
    """Bangun daftar bobot kumulatif untuk pemilihan acak cepat berbasis bisect."""
    cum = []
    total = 0.0
    for w in weights:
        total += w
        cum.append(total)
    return cum, total


def weighted_pick(items, cum_weights: list[float], total_weight: float, rng: random.Random):
    """Ambil satu elemen berdasarkan bobot kumulatif."""
    idx = bisect_left(cum_weights, rng.random() * total_weight)
    if idx >= len(items):
        idx = len(items) - 1
    return items[idx]


def generate_offices(fake: Faker, rng: random.Random, csv_path: Path) -> list[str]:
    """Generate 10 data kantor cabang."""
    office_codes = []
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "officeCode", "city", "phone", "addressLine1",
            "addressLine2", "state", "country", "postalCode", "territory",
        ])
        for code, city, state, country, postal, territory in OFFICE_LOCATIONS:
            addr1 = clean_text(fake.street_address(), 50)
            addr2 = f"Suite {rng.randint(100, 950)}" if rng.random() < 0.6 else ""
            phone = clean_text(fake.phone_number(), 50)
            writer.writerow([
                code, city, phone, addr1, addr2, state, country, postal, territory
            ])
            office_codes.append(code)
    return office_codes


def generate_employees(
    fake: Faker, rng: random.Random, office_codes: list[str], csv_path: Path
) -> list[int]:
    """Generate 50 karyawan dengan hierarki reportsTo top-down agar FK selalu valid."""
    sales_rep_ids = []
    used_emails = set()

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "employeeNumber", "lastName", "firstName", "extension",
            "email", "officeCode", "reportsTo", "jobTitle",
        ])

        for i in range(NUM_EMPLOYEES):
            emp_no = 1001 + i
            first_name = clean_text(fake.first_name(), 50)
            last_name = clean_text(fake.last_name(), 50)
            ext = f"x{2000 + emp_no}"

            # Pastikan email selalu unik
            base_local = f"{first_name.lower()}.{last_name.lower()}.{emp_no}"
            base_local = "".join(ch for ch in base_local if ch.isalnum() or ch == ".")
            email = f"{base_local}@classicscale.com"[:100]
            while email in used_emails:
                email = f"{base_local}.{rng.randint(10, 99)}@classicscale.com"[:100]
            used_emails.add(email)

            # Susun hierarki: 1 President -> 2 VP -> 10 Manager -> 37 Sales Rep
            if i == 0:
                office = office_codes[0]
                reports_to = ""
                title = "President"
            elif i in (1, 2):
                office = office_codes[i - 1]
                reports_to = 1001
                title = "VP Sales" if i == 1 else "VP Operations"
            elif i < 13:
                office = office_codes[(i - 3) % len(office_codes)]
                reports_to = 1002 if i % 2 == 1 else 1003
                title = "Sales Manager"
            else:
                office = office_codes[i % len(office_codes)]
                reports_to = 1004 + ((i - 13) % 10)
                title = "Sales Rep"
                sales_rep_ids.append(emp_no)

            writer.writerow([
                emp_no, last_name, first_name, ext, email, office, reports_to, title
            ])

    return sales_rep_ids


def generate_productlines(csv_path: Path) -> None:
    """Generate 8 lini produk utama."""
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["productLine", "textDescription", "htmlDescription", "image"])
        for line_name, _weight, desc in PRODUCT_LINES:
            html_desc = f"<p>{desc}</p>"
            writer.writerow([line_name, desc, html_desc, ""])


def generate_products(
    fake: Faker, rng: random.Random, csv_path: Path
) -> tuple[list[str], list[float], list[float]]:
    """Generate 5.000 produk dengan stok 1.000-25.000 dan terurut berdasarkan productCode."""
    line_names = [item[0] for item in PRODUCT_LINES]
    line_cum, line_total = build_cum_weights([item[1] for item in PRODUCT_LINES])
    scale_cum, scale_total = build_cum_weights(SCALE_WEIGHTS)
    vendor_names = [v[0] for v in VENDORS]
    vendor_cum, vendor_total = build_cum_weights([v[1] for v in VENDORS])

    adjectives = [
        "Classic", "Vintage", "Deluxe", "Collector", "Heritage", "Grand",
        "Turbo", "Limited", "Royal", "Imperial", "Sport", "Signature",
        "Custom", "Touring", "Premier", "Historic",
    ]
    models = {
        "Classic Cars": ["Sedan", "Coupe", "Roadster", "Convertible", "Fastback", "Cabriolet"],
        "Vintage Cars": ["Phaeton", "Limousine", "Tourer", "Brougham", "Runabout", "Torpedo"],
        "Motorcycles": ["Cruiser", "Chopper", "Superbike", "Cafe Racer", "Scrambler", "Tourer"],
        "Sports Cars": ["GT", "Spider", "Berlinetta", "Track Edition", "Apex Coupe", "V12"],
        "Trucks and Buses": ["Hauler", "Cargo Truck", "Fire Engine", "City Bus", "Double Decker"],
        "Planes": ["Biplane", "Airliner", "Jetliner", "Propeller Craft", "Seaplane"],
        "Ships": ["Galleon", "Schooner", "Cruiser", "Frigate", "Yacht", "Clipper"],
        "Trains": ["Steam Express", "Diesel Engine", "Pacific Flyer", "Cargo Rail", "Pullman"],
    }

    rows = []
    for i in range(1, NUM_PRODUCTS + 1):
        line = weighted_pick(line_names, line_cum, line_total, rng)
        scale = weighted_pick(PRODUCT_SCALES, scale_cum, scale_total, rng)
        vendor = weighted_pick(vendor_names, vendor_cum, vendor_total, rng)

        scale_code = scale.split(":")[1]
        product_code = f"S{scale_code}_{i:04d}"

        year = rng.randint(1928, 2024)
        adj = rng.choice(adjectives)
        model = rng.choice(models[line])
        brand = clean_text(fake.last_name(), 20)
        product_name = clean_text(f"{year} {adj} {brand} {model} #{i}", 70)

        desc = clean_text(
            f"Miniatur {line.lower()} skala {scale} produksi {vendor} dengan detail bodi die-cast presisi dan finishing cat berkualitas.",
            500,
        )
        qty_in_stock = rng.randint(1_000, 25_000)
        buy_price = round(rng.uniform(18.0, 165.0), 2)
        msrp = round(buy_price * rng.uniform(1.45, 2.25), 2)

        rows.append((
            product_code, product_name, line, scale, vendor,
            desc, qty_in_stock, f"{buy_price:.2f}", f"{msrp:.2f}",
            buy_price, msrp,
        ))

    # Urutkan sesuai clustered Primary Key (productCode)
    rows.sort(key=lambda r: r[0])

    product_codes = []
    buy_prices = []
    msrps = []

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "productCode", "productName", "productLine", "productScale",
            "productVendor", "productDescription", "quantityInStock", "buyPrice", "MSRP",
        ])
        for row in rows:
            writer.writerow(row[:9])
            product_codes.append(row[0])
            buy_prices.append(row[9])
            msrps.append(row[10])

    return product_codes, buy_prices, msrps


def generate_customers(
    fake: Faker, rng: random.Random, sales_rep_ids: list[int], csv_path: Path
) -> list[int]:
    """Generate 10.000 pelanggan dengan distribusi kota tidak seragam."""
    city_cum, city_total = build_cum_weights([c[3] for c in CUSTOMER_CITIES])
    customer_ids = []
    vip_cutoff = int(NUM_CUSTOMERS * 0.20)

    company_suffixes = ["Motors", "Collectibles", "Hobby Mart", "Trading Co", "Imports", "Gallery", "Distributors"]

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "customerNumber", "customerName", "contactLastName", "contactFirstName",
            "phone", "phone_encrypted", "addressLine1", "addressLine2",
            "city", "state", "postalCode", "country",
            "salesRepEmployeeNumber", "creditLimit",
        ])

        for i in range(NUM_CUSTOMERS):
            cust_no = 10_001 + i
            city, state, country, _w = weighted_pick(CUSTOMER_CITIES, city_cum, city_total, rng)
            first_name = clean_text(fake.first_name(), 50)
            last_name = clean_text(fake.last_name(), 50)
            company_name = clean_text(f"{last_name} {rng.choice(company_suffixes)}", 50)
            phone = clean_text(fake.phone_number(), 50)
            addr1 = clean_text(fake.street_address(), 50)
            addr2 = f"Floor {rng.randint(1, 25)}" if rng.random() < 0.35 else ""
            postal = clean_text(fake.postcode(), 15) if rng.random() < 0.92 else ""

            # Sekitar 85% pelanggan memiliki sales rep; 20% pelanggan pertama dianggap segmen VIP
            sales_rep = rng.choice(sales_rep_ids) if rng.random() < 0.85 else ""
            if i < vip_cutoff:
                credit_limit = f"{round(rng.uniform(85_000, 250_000), 2):.2f}"
            elif rng.random() < 0.90:
                credit_limit = f"{round(rng.uniform(15_000, 95_000), 2):.2f}"
            else:
                credit_limit = ""

            writer.writerow([
                cust_no, company_name, last_name, first_name,
                phone, "", addr1, addr2,
                city, state, postal, country,
                sales_rep, credit_limit,
            ])
            customer_ids.append(cust_no)

    return customer_ids


def build_seasonal_dates() -> tuple[list[str], list[float], float, list[int]]:
    """Siapkan kalender 2023-2026 dengan bobot musiman (lonjakan tajam di Q4)."""
    start_dt = date(2023, 1, 1)
    end_dt = date(2026, 12, 31)
    # Tambah buffer sampai akhir Jan 2027 agar lookup requiredDate/shippedDate selalu aman
    buffer_end = date(2027, 1, 31)

    all_date_strs = []
    cur = start_dt
    while cur <= buffer_end:
        all_date_strs.append(cur.isoformat())
        cur += timedelta(days=1)

    # Bobot bulanan: lonjakan kuat pada Oktober, November, dan Desember (Q4)
    month_weights = {
        1: 0.72, 2: 0.68, 3: 0.80,
        4: 0.88, 5: 0.94, 6: 1.00,
        7: 0.98, 8: 1.05, 9: 1.15,
        10: 1.75, 11: 2.45, 12: 2.85,
    }
    year_growth = {2023: 0.85, 2024: 0.95, 2025: 1.06, 2026: 1.16}

    valid_days_count = (end_dt - start_dt).days + 1
    daily_weights = []
    date_months = []
    for day_idx in range(valid_days_count):
        d = start_dt + timedelta(days=day_idx)
        daily_weights.append(month_weights[d.month] * year_growth[d.year])
        date_months.append(d.month)

    cum_weights, total_weight = build_cum_weights(daily_weights)
    return all_date_strs, cum_weights, total_weight, date_months


def generate_orders_details_payments_and_jmeter(
    rng: random.Random,
    customer_ids: list[int],
    product_codes: list[str],
    buy_prices: list[float],
    msrps: list[float],
    orders_csv: Path,
    details_csv: Path,
    payments_csv: Path,
    jmeter_csv: Path,
) -> dict[str, float]:
    """Generate orders (250k), orderdetails (>=1M), payments (20k), dan 2.000 sampel JMeter."""
    all_date_strs, date_cum, date_total, date_months = build_seasonal_dates()
    valid_days = len(date_cum)

    # Pisahkan pelanggan: 20% teratas (VIP) menyumbang 60% order
    vip_count = int(len(customer_ids) * 0.20)
    vip_customers = customer_ids[:vip_count]
    reg_customers = customer_ids[vip_count:]

    # Bangun popularitas produk berbobot Zipf dengan urutan peringkat acak
    num_products = len(product_codes)
    ranked_indices = list(range(num_products))
    rng.shuffle(ranked_indices)
    zipf_weights = [1.0 / ((rank + 1) ** 0.85) for rank in range(num_products)]
    zipf_cum, zipf_total = build_cum_weights(zipf_weights)

    # Distribusi status order realistis
    statuses = ["Shipped", "Resolved", "Cancelled", "In Process", "On Hold", "Disputed"]
    status_cum, status_total = build_cum_weights([0.80, 0.04, 0.05, 0.05, 0.03, 0.03])
    shipped_statuses = {"Shipped", "Resolved", "Disputed"}

    # Bobot jumlah item per order (3-5 produk unik, rata-rata 4,06 agar pasti > 1.000.000 baris)
    item_counts = [3, 4, 5]
    item_cum, item_total = build_cum_weights([0.24, 0.46, 0.30])

    # Pre-sample kandidat pembayaran dari order valid agar nominal payment realistis
    payment_candidates = []
    jmeter_samples = []
    sample_stride = NUM_ORDERS // NUM_JMETER_SAMPLES  # 250.000 / 2.000 = 125

    total_details = 0
    q4_orders = 0
    vip_orders = 0
    status_counter = {s: 0 for s in statuses}

    with (
        orders_csv.open("w", newline="", encoding="utf-8") as f_ord,
        details_csv.open("w", newline="", encoding="utf-8") as f_det,
    ):
        w_ord = csv.writer(f_ord, lineterminator="\n")
        w_det = csv.writer(f_det, lineterminator="\n")

        w_ord.writerow([
            "orderNumber", "orderDate", "requiredDate", "shippedDate",
            "status", "comments", "customerNumber",
        ])
        w_det.writerow([
            "orderNumber", "productCode", "quantityOrdered", "priceEach", "orderLineNumber",
        ])

        for i in range(NUM_ORDERS):
            order_no = 100_001 + i

            # Distribusi pelanggan 20% VIP -> 60% order
            if rng.random() < 0.60:
                cust_no = vip_customers[rng.randrange(vip_count)]
                vip_orders += 1
            else:
                cust_no = reg_customers[rng.randrange(len(reg_customers))]

            # Tanggal order dengan lonjakan musiman Q4
            day_idx = bisect_left(date_cum, rng.random() * date_total)
            if day_idx >= valid_days:
                day_idx = valid_days - 1
            if date_months[day_idx] >= 10:
                q4_orders += 1

            order_date = all_date_strs[day_idx]
            required_date = all_date_strs[day_idx + rng.randint(5, 14)]

            status = weighted_pick(statuses, status_cum, status_total, rng)
            status_counter[status] += 1

            if status in shipped_statuses:
                shipped_date = all_date_strs[day_idx + rng.randint(1, 8)]
            else:
                shipped_date = ""

            # Sekitar 22% order memiliki catatan (lebih sering untuk status bermasalah)
            if status in ("Disputed", "On Hold", "Cancelled") and rng.random() < 0.65:
                comment = rng.choice(ORDER_COMMENTS_BY_STATUS[status])
            elif rng.random() < 0.15:
                comment = rng.choice(ORDER_COMMENTS_BY_STATUS[status])
            else:
                comment = ""

            w_ord.writerow([
                order_no, order_date, required_date, shipped_date,
                status, comment, cust_no,
            ])

            # Pastikan total orderdetails selalu menembus minimal 1.000.000 baris
            remaining_orders = NUM_ORDERS - i - 1
            needed_min = MIN_ORDERDETAILS - total_details - (remaining_orders * 5)
            k = weighted_pick(item_counts, item_cum, item_total, rng)
            if needed_min > k:
                k = min(5, max(3, needed_min))

            # Pilih k produk unik berbobot Zipf
            chosen_idx = set()
            while len(chosen_idx) < k:
                r_pos = bisect_left(zipf_cum, rng.random() * zipf_total)
                if r_pos >= num_products:
                    r_pos = num_products - 1
                chosen_idx.add(ranked_indices[r_pos])

            # Urutkan indeks produk -> langsung terurut per (orderNumber, productCode)
            sorted_idx = sorted(chosen_idx)
            order_total = 0.0
            picked_code_for_sample = product_codes[sorted_idx[0]]

            for line_no, p_idx in enumerate(sorted_idx, start=1):
                qty = rng.randint(10, 75)
                # Harga satuan realistis di antara 115% buyPrice dan MSRP
                low_p = buy_prices[p_idx] * 1.15
                high_p = msrps[p_idx]
                if low_p > high_p:
                    low_p = high_p * 0.85
                price_each = round(rng.uniform(low_p, high_p), 2)
                order_total += qty * price_each

                w_det.writerow([
                    order_no, product_codes[p_idx], qty, f"{price_each:.2f}", line_no
                ])

            total_details += k

            # Simpan sampel data riil untuk JMeter (2.000 baris merata)
            if i % sample_stride == 0 and len(jmeter_samples) < NUM_JMETER_SAMPLES:
                jmeter_samples.append((cust_no, picked_code_for_sample, order_no, status))

            # Kumpulkan kandidat pembayaran dari order yang selesai/dikirim
            if status in ("Shipped", "Resolved") and rng.random() < 0.14:
                pay_date = all_date_strs[day_idx + rng.randint(2, 20)]
                payment_candidates.append((cust_no, pay_date, round(order_total, 2)))

    # Bangun tepat 20.000 baris payments unik dan terurut sesuai PK (customerNumber, checkNumber)
    rng.shuffle(payment_candidates)
    selected_payments = payment_candidates[:NUM_PAYMENTS]

    # Antisipasi jika kandidat kebetulan kurang dari 20.000
    while len(selected_payments) < NUM_PAYMENTS:
        cust_no = vip_customers[rng.randrange(vip_count)] if rng.random() < 0.60 else reg_customers[rng.randrange(len(reg_customers))]
        day_idx = bisect_left(date_cum, rng.random() * date_total)
        pay_date = all_date_strs[min(day_idx, valid_days - 1) + rng.randint(1, 10)]
        amount = round(rng.uniform(1_500.0, 48_000.0), 2)
        selected_payments.append((cust_no, pay_date, amount))

    payment_rows = []
    for seq, (cust_no, pay_date, amount) in enumerate(selected_payments, start=1):
        check_no = f"CHK{pay_date[:4]}{seq:06d}"
        payment_rows.append((cust_no, check_no, pay_date, f"{max(amount, 10.0):.2f}"))

    payment_rows.sort(key=lambda r: (r[0], r[1]))

    with payments_csv.open("w", newline="", encoding="utf-8") as f_pay:
        w_pay = csv.writer(f_pay, lineterminator="\n")
        w_pay.writerow(["customerNumber", "checkNumber", "paymentDate", "amount"])
        w_pay.writerows(payment_rows)

    # Tulis 2.000 sampel riil untuk stress test JMeter
    jmeter_csv.parent.mkdir(parents=True, exist_ok=True)
    rng.shuffle(jmeter_samples)
    with jmeter_csv.open("w", newline="", encoding="utf-8") as f_jm:
        w_jm = csv.writer(f_jm, lineterminator="\n")
        w_jm.writerow(["customerNumber", "productCode", "orderNumber", "status"])
        w_jm.writerows(jmeter_samples)

    return {
        "total_details": total_details,
        "q4_pct": (q4_orders / NUM_ORDERS) * 100.0,
        "vip_pct": (vip_orders / NUM_ORDERS) * 100.0,
        "shipped_pct": (status_counter["Shipped"] / NUM_ORDERS) * 100.0,
        "jmeter_rows": len(jmeter_samples),
    }


def clear_existing_tables(cursor) -> None:
    """Bersihkan 8 tabel utama secara aman dari child ke parent dengan FK tetap aktif."""
    cursor.execute("SELECT COUNT(*) FROM offices")
    if cursor.fetchone()[0] == 0:
        cursor.execute("SELECT COUNT(*) FROM orders")
        if cursor.fetchone()[0] == 0:
            return

    print("Membersihkan data lama terlebih dahulu (FOREIGN_KEY_CHECKS = 1)...")
    cursor.execute("DELETE FROM payments")
    cursor.execute("DELETE FROM orderdetails")
    cursor.execute("DELETE FROM orders")
    cursor.execute("DELETE FROM customers")
    cursor.execute("DELETE FROM products")
    cursor.execute("DELETE FROM productlines")
    cursor.execute("UPDATE employees SET reportsTo = NULL")
    cursor.execute("DELETE FROM employees")
    cursor.execute("DELETE FROM offices")


def load_all_csv_to_mysql(conn, upload_dir: Path) -> None:
    """Muat seluruh CSV ke MySQL dengan LOAD DATA INFILE, autocommit=0, dan FK aktif."""
    cursor = conn.cursor()
    cursor.execute("SET autocommit = 0")
    cursor.execute("SET FOREIGN_KEY_CHECKS = 1")

    clear_existing_tables(cursor)
    conn.commit()

    def sql_path(filename: str) -> str:
        return (upload_dir / filename).as_posix()

    load_statements = [
        (
            "offices",
            f"""
            LOAD DATA INFILE '{sql_path("offices.csv")}'
            INTO TABLE offices
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (officeCode, city, phone, addressLine1, @addressLine2, @state, country, postalCode, territory)
            SET
              addressLine2 = NULLIF(@addressLine2, ''),
              state = NULLIF(@state, '')
            """,
        ),
        (
            "employees",
            f"""
            LOAD DATA INFILE '{sql_path("employees.csv")}'
            INTO TABLE employees
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (employeeNumber, lastName, firstName, extension, email, officeCode, @reportsTo, jobTitle)
            SET
              reportsTo = NULLIF(@reportsTo, '')
            """,
        ),
        (
            "productlines",
            f"""
            LOAD DATA INFILE '{sql_path("productlines.csv")}'
            INTO TABLE productlines
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (productLine, @textDescription, @htmlDescription, @image)
            SET
              textDescription = NULLIF(@textDescription, ''),
              htmlDescription = NULLIF(@htmlDescription, ''),
              image = NULLIF(@image, '')
            """,
        ),
        (
            "products",
            f"""
            LOAD DATA INFILE '{sql_path("products.csv")}'
            INTO TABLE products
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (productCode, productName, productLine, productScale, productVendor,
             productDescription, quantityInStock, buyPrice, MSRP)
            """,
        ),
        (
            "customers",
            f"""
            LOAD DATA INFILE '{sql_path("customers.csv")}'
            INTO TABLE customers
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (customerNumber, customerName, contactLastName, contactFirstName,
             phone, @phone_encrypted, addressLine1, @addressLine2, city, @state,
             @postalCode, country, @salesRepEmployeeNumber, @creditLimit)
            SET
              phone_encrypted = NULLIF(@phone_encrypted, ''),
              addressLine2 = NULLIF(@addressLine2, ''),
              state = NULLIF(@state, ''),
              postalCode = NULLIF(@postalCode, ''),
              salesRepEmployeeNumber = NULLIF(@salesRepEmployeeNumber, ''),
              creditLimit = NULLIF(@creditLimit, '')
            """,
        ),
        (
            "orders",
            f"""
            LOAD DATA INFILE '{sql_path("orders.csv")}'
            INTO TABLE orders
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (orderNumber, orderDate, requiredDate, @shippedDate, status, @comments, customerNumber)
            SET
              shippedDate = NULLIF(@shippedDate, ''),
              comments = NULLIF(@comments, '')
            """,
        ),
        (
            "orderdetails",
            f"""
            LOAD DATA INFILE '{sql_path("orderdetails.csv")}'
            INTO TABLE orderdetails
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (orderNumber, productCode, quantityOrdered, priceEach, orderLineNumber)
            """,
        ),
        (
            "payments",
            f"""
            LOAD DATA INFILE '{sql_path("payments.csv")}'
            INTO TABLE payments
            CHARACTER SET utf8mb4
            FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
            LINES TERMINATED BY '\\n'
            IGNORE 1 LINES
            (customerNumber, checkNumber, paymentDate, amount)
            """,
        ),
    ]

    for table_name, stmt in load_statements:
        t0 = time.perf_counter()
        cursor.execute(stmt)
        conn.commit()
        elapsed = time.perf_counter() - t0
        print(f"  [OK] Import tabel {table_name:<14} selesai dalam {elapsed:.2f} detik")

    # Perbarui statistik InnoDB agar ukuran di information_schema.TABLES akurat
    analyze_tables = ", ".join(TABLES_LOAD_ORDER)
    cursor.execute(f"ANALYZE TABLE {analyze_tables}")
    cursor.fetchall()
    cursor.close()


def print_verification_report(
    conn, gen_time: float, import_time: float, total_time: float, stats: dict[str, float]
) -> None:
    """Cetak laporan durasi, SELECT COUNT(*), dan ukuran tabel dari information_schema."""
    cursor = conn.cursor()

    print("\n" + "=" * 72)
    print("RINGKASAN VERIFIKASI TAHAP 2 - CLASSIC-SCALE-DB")
    print("=" * 72)
    print(f"Waktu Generate CSV : {gen_time:.2f} detik")
    print(f"Waktu Import MySQL : {import_time:.2f} detik")
    print(f"Total Waktu Proses : {total_time:.2f} detik")
    print("-" * 72)
    print(
        f"Karakteristik Distribusi -> Q4 Orders: {stats['q4_pct']:.2f}% | "
        f"20% Pelanggan VIP: {stats['vip_pct']:.2f}% order | "
        f"Status Shipped: {stats['shipped_pct']:.2f}%"
    )
    print(f"Sampel JMeter      -> {int(stats['jmeter_rows']):,} baris diekspor ke {JMETER_OUTPUT}")

    # a. Verifikasi SELECT COUNT(*) untuk setiap tabel
    print("\n[1] Hasil SELECT COUNT(*) per Tabel:")
    print(f"  {'Tabel':<18} {'Jumlah Baris':>15}")
    print("  " + "-" * 35)
    grand_rows = 0
    for table in TABLES_LOAD_ORDER:
        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        count = cursor.fetchone()[0]
        grand_rows += count
        print(f"  {table:<18} {count:>15,}")
    print("  " + "-" * 35)
    print(f"  {'TOTAL':<18} {grand_rows:>15,}")

    # b. Ukuran tabel dari information_schema.TABLES (dalam MB)
    print("\n[2] Ukuran Tabel dari information_schema.TABLES (MB):")
    cursor.execute(
        """
        SELECT
            TABLE_NAME,
            ROUND(DATA_LENGTH / 1024 / 1024, 2) AS data_mb,
            ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS index_mb,
            ROUND((DATA_LENGTH + INDEX_LENGTH) / 1024 / 1024, 2) AS total_mb
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s
          AND TABLE_TYPE = 'BASE TABLE'
        ORDER BY FIELD(
            TABLE_NAME,
            'offices', 'employees', 'productlines', 'products',
            'customers', 'orders', 'orderdetails', 'payments',
            'app_users', 'audit_logs'
        )
        """,
        (DB_NAME,),
    )
    rows = cursor.fetchall()

    print(f"  {'Tabel':<18} {'Data (MB)':>12} {'Index (MB)':>12} {'Total (MB)':>12}")
    print("  " + "-" * 58)
    total_data_mb = 0.0
    total_index_mb = 0.0
    total_all_mb = 0.0
    for table_name, data_mb, index_mb, total_mb in rows:
        d_mb = float(data_mb or 0)
        i_mb = float(index_mb or 0)
        t_mb = float(total_mb or 0)
        total_data_mb += d_mb
        total_index_mb += i_mb
        total_all_mb += t_mb
        print(f"  {table_name:<18} {d_mb:>12.2f} {i_mb:>12.2f} {t_mb:>12.2f}")

    print("  " + "-" * 58)
    print(f"  {'TOTAL':<18} {total_data_mb:>12.2f} {total_index_mb:>12.2f} {total_all_mb:>12.2f}")
    print("=" * 72)

    cursor.close()


def main() -> None:
    """Jalankan seluruh alur generate CSV, import MySQL, dan verifikasi."""
    overall_start = time.perf_counter()

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    rng = random.Random(SEED)
    fake = Faker("en_US")
    Faker.seed(SEED)

    print("Tahap 1/3: Membuat file CSV sementara di", UPLOAD_DIR)
    gen_start = time.perf_counter()

    office_codes = generate_offices(fake, rng, UPLOAD_DIR / "offices.csv")
    sales_rep_ids = generate_employees(fake, rng, office_codes, UPLOAD_DIR / "employees.csv")
    generate_productlines(UPLOAD_DIR / "productlines.csv")
    product_codes, buy_prices, msrps = generate_products(fake, rng, UPLOAD_DIR / "products.csv")
    customer_ids = generate_customers(fake, rng, sales_rep_ids, UPLOAD_DIR / "customers.csv")
    stats = generate_orders_details_payments_and_jmeter(
        rng=rng,
        customer_ids=customer_ids,
        product_codes=product_codes,
        buy_prices=buy_prices,
        msrps=msrps,
        orders_csv=UPLOAD_DIR / "orders.csv",
        details_csv=UPLOAD_DIR / "orderdetails.csv",
        payments_csv=UPLOAD_DIR / "payments.csv",
        jmeter_csv=JMETER_OUTPUT,
    )

    gen_time = time.perf_counter() - gen_start
    print(f"  [OK] Semua CSV selesai dibuat dalam {gen_time:.2f} detik "
          f"(orderdetails: {int(stats['total_details']):,} baris).")

    print("\nTahap 2/3: Menghubungkan ke MySQL dan memuat data via LOAD DATA INFILE...")
    conn = mysql.connector.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME,
    )

    try:
        import_start = time.perf_counter()
        load_all_csv_to_mysql(conn, UPLOAD_DIR)
        import_time = time.perf_counter() - import_start

        total_time = time.perf_counter() - overall_start
        print("\nTahap 3/3: Menjalankan query verifikasi...")
        print_verification_report(conn, gen_time, import_time, total_time, stats)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
