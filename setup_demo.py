"""
setup_demo.py - Menyiapkan database FJ BILLIARD beserta data contoh untuk demo.

  python setup_demo.py            -> isi data contoh (aman dijalankan ulang, data lama tetap)
  python setup_demo.py --reset    -> hapus database lalu buat ulang dari nol (disarankan sebelum demo,
                                     supaya jam booking/sesi contoh kembali "segar")
"""
import random
import sys
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from database import DB_PATH, create_database, get_connection

ACCOUNTS = [  # nama, email, password, peran
    ("Fajar (Owner)", "owner@fjbilliard.com", "owner123", "owner"),
    ("Rina (Kasir)", "staff@fjbilliard.com", "staff123", "staff"),
    ("Budi (Dapur)", "kitchen@fjbilliard.com", "kitchen123", "kitchen"),
    ("Deni (Pelayan)", "waiter@fjbilliard.com", "waiter123", "waiter"),
    ("Demo Member", "user@gmail.com", "user", "member"),
    ("Sinta Member", "sinta@gmail.com", "sinta123", "member"),
]

MENU = [  # nama, kategori, harga
    ("Kopi Susu", "drink", 18000), ("Es Teh", "drink", 8000), ("Es Jeruk", "drink", 10000),
    ("Jus Alpukat", "drink", 20000), ("Air Mineral", "drink", 5000),
    ("Mie Goreng", "food", 22000), ("Nasi Goreng", "food", 25000), ("Kentang Goreng", "food", 20000),
    ("Pisang Goreng", "food", 15000), ("Roti Bakar", "food", 17000),
    ("Kapur Cue", "other", 3000),
]

RATE = 40000


def f(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def main(reset=False):
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
        print("Database lama dihapus.")
    create_database()
    db = get_connection()
    now = datetime.now().replace(microsecond=0)

    # --- akun ---
    for name, email, pw, role in ACCOUNTS:
        db.execute("""INSERT INTO users (full_name, email, password_hash, role, email_verified, is_active, created_at)
                      VALUES (?, ?, ?, ?, 1, 1, ?)
                      ON CONFLICT(email) DO UPDATE SET password_hash=excluded.password_hash, role=excluded.role,
                      is_active=1, email_verified=1""", (name, email, generate_password_hash(pw), role, f(now)))
    uid = {r["email"]: r["id"] for r in db.execute("SELECT id, email FROM users")}

    # --- meja, menu, tarif ---
    db.executemany("INSERT INTO billiard_tables (table_number, is_active) VALUES (?, 1) ON CONFLICT DO NOTHING",
                   [(f"{i:02d}",) for i in range(1, 13)])
    for name, cat, price in MENU:
        if not db.execute("SELECT 1 FROM menu_items WHERE name=?", (name,)).fetchone():
            db.execute("INSERT INTO menu_items (name, category, price, is_available) VALUES (?, ?, ?, 1)",
                       (name, cat, price))
    if not db.execute("SELECT 1 FROM rate_settings").fetchone():
        db.execute("INSERT INTO rate_settings (hourly_rate, effective_from, updated_by) VALUES (?, ?, ?)",
                   (RATE, f(now), uid["owner@fjbilliard.com"]))
    table_id = {r["table_number"]: r["id"] for r in db.execute("SELECT id, table_number FROM billiard_tables")}
    menu_id = {r["name"]: (r["id"], r["price"]) for r in db.execute("SELECT id, name, price FROM menu_items")}

    already_seeded = db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] > 0
    if already_seeded:
        db.commit()
        db.close()
        print("Data transaksi contoh sudah ada, dilewati. Gunakan --reset untuk data yang benar-benar baru.")
        print_accounts()
        return

    rnd = random.Random(7)
    staff, owner = uid["staff@fjbilliard.com"], uid["owner@fjbilliard.com"]
    members = [uid["user@gmail.com"], uid["sinta@gmail.com"]]
    counter = {"pay": 0, "bk": 0, "ord": 0}

    def code(prefix, key, at):
        counter[key] += 1
        return f"{prefix}{at.strftime('%y%m%d')}{counter[key]:04d}"

    def add_paid_session(day_start, table, minutes, member=None, method="cash"):
        """Riwayat sesi selesai + pembayarannya (untuk grafik pendapatan)."""
        end = day_start + timedelta(minutes=minutes)
        booking_id = None
        if member:
            booking_start = day_start - timedelta(minutes=5)
            cur = db.execute("""INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)
                                VALUES (?, ?, ?, ?, ?, 'completed', ?)""",
                             (code("BK", "bk", day_start), member, table_id[table], f(booking_start),
                              f(day_start + timedelta(minutes=max(60, minutes))), f(booking_start - timedelta(hours=3))))
            booking_id = cur.lastrowid
        cur = db.execute("INSERT INTO sessions (booking_id, table_id, staff_id, started_at, ended_at, status) VALUES (?, ?, ?, ?, ?, 'completed')",
                         (booking_id, table_id[table], staff, f(day_start), f(end)))
        blocks = max(1, -(-minutes // 30))
        db.execute("""INSERT INTO payments (payment_code, booking_id, session_id, recorded_by, method, amount, status,
                      provider_reference, paid_at, created_at) VALUES (?, ?, ?, ?, ?, ?, 'paid', ?, ?, ?)""",
                   (code("PAY", "pay", end), booking_id, cur.lastrowid, staff, method, blocks * RATE // 2,
                    "QRIS-" + format(rnd.randrange(16**8), "08X") if method == "qris" else None, f(end), f(end)))

    # --- riwayat 6 hari ke belakang (ramai di akhir pekan) ---
    for days_ago in range(6, 0, -1):
        day = (now - timedelta(days=days_ago)).replace(hour=13, minute=0, second=0)
        for _ in range(rnd.randint(4, 9)):
            start = day + timedelta(minutes=rnd.randrange(0, 600, 15))
            add_paid_session(start, f"{rnd.randint(1, 12):02d}", rnd.choice([60, 90, 120, 150, 180]),
                             member=rnd.choice(members + [None, None]), method=rnd.choice(["cash", "qris"]))
    # riwayat pesanan makanan yang sudah selesai
    for days_ago in range(5, 0, -1):
        at = (now - timedelta(days=days_ago)).replace(hour=19, minute=30)
        cur = db.execute("INSERT INTO orders (order_number, customer_id, status, created_at) VALUES (?, ?, 'served', ?)",
                         (f"ORD-{at.strftime('%Y%m%d')}-001", rnd.choice(members), f(at)))
        total = 0
        for name in rnd.sample(list(menu_id), 3):
            qty = rnd.randint(1, 3)
            total += qty * menu_id[name][1]
            db.execute("INSERT INTO order_items (order_id, menu_item_id, item_name, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
                       (cur.lastrowid, menu_id[name][0], name, qty, menu_id[name][1]))
        db.execute("""INSERT INTO payments (payment_code, order_id, recorded_by, method, amount, status, paid_at, created_at)
                      VALUES (?, ?, ?, 'cash', ?, 'paid', ?, ?)""", (code("PAY", "pay", at), cur.lastrowid, staff, total, f(at), f(at)))

    # --- kondisi "hari ini" ---
    # Sesi berjalan di meja 03 dan 08 (dari booking member)
    cur = db.execute("INSERT INTO sessions (table_id, staff_id, started_at, status) VALUES (?, ?, ?, 'active')",
                     (table_id["03"], staff, f(now - timedelta(minutes=50))))
    walkin_session = cur.lastrowid
    start08 = now - timedelta(minutes=20)
    cur = db.execute("""INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)
                        VALUES (?, ?, ?, ?, ?, 'confirmed', ?)""",
                     (code("BK", "bk", now), members[1], table_id["08"], f(start08),
                      f(start08 + timedelta(hours=2)), f(now - timedelta(hours=2))))
    cur2 = db.execute("INSERT INTO sessions (booking_id, table_id, staff_id, started_at, status) VALUES (?, ?, ?, ?, 'active')",
                      (cur.lastrowid, table_id["08"], staff, f(start08)))
    booked_session = cur2.lastrowid

    # Booking mendatang: 1 terkonfirmasi (Meja 05), 1 menunggu konfirmasi (Meja 07)
    def future_slot(hours_from_now, duration):
        start = (now + timedelta(hours=hours_from_now)).replace(minute=0 if now.minute < 30 else 30, second=0)
        start = max(start, now.replace(hour=10, minute=0))
        return start, start + timedelta(hours=duration)

    s1, e1 = future_slot(1.5, 2)
    s2, e2 = future_slot(3.5, 1)
    if e1.date() == now.date() and e2.date() == now.date() and e2.hour < 24:
        db.execute("""INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)
                      VALUES (?, ?, ?, ?, ?, 'confirmed', ?)""",
                   (code("BK", "bk", now), members[0], table_id["05"], f(s1), f(e1), f(now - timedelta(hours=1))))
        db.execute("""INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)
                      VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                   (code("BK", "bk", now), members[1], table_id["07"], f(s2), f(e2), f(now - timedelta(minutes=2))))
    tomorrow = (now + timedelta(days=1)).replace(hour=19, minute=0, second=0)
    db.execute("""INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)
                  VALUES (?, ?, ?, ?, ?, 'confirmed', ?)""",
               (code("BK", "bk", now), members[0], table_id["02"], f(tomorrow), f(tomorrow + timedelta(hours=3)), f(now)))

    # Pesanan dengan berbagai status (untuk demo alur dapur)
    def add_order(status, customer, session_id, items, pay_status, method, minutes_ago):
        at = now - timedelta(minutes=minutes_ago)
        counter["ord"] += 1
        cur = db.execute("INSERT INTO orders (order_number, customer_id, session_id, status, created_at) VALUES (?, ?, ?, ?, ?)",
                         (f"ORD-{now.strftime('%Y%m%d')}-{counter['ord']:03d}", customer, session_id, status, f(at)))
        total = 0
        for name, qty in items:
            total += qty * menu_id[name][1]
            db.execute("INSERT INTO order_items (order_id, menu_item_id, item_name, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
                       (cur.lastrowid, menu_id[name][0], name, qty, menu_id[name][1]))
        paid = pay_status == "paid"
        db.execute("""INSERT INTO payments (payment_code, order_id, recorded_by, method, amount, status, paid_at, created_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (code("PAY", "pay", at), cur.lastrowid, staff if paid else None,
                      method, total, pay_status, f(at) if paid else None, f(at)))

    add_order("queued", None, walkin_session, [("Mie Goreng", 2), ("Es Teh", 2)], "paid", "cash", 4)
    add_order("preparing", members[1], booked_session, [("Kentang Goreng", 1), ("Kopi Susu", 2)], "paid", "qris", 9)
    add_order("ready", None, walkin_session, [("Nasi Goreng", 1), ("Air Mineral", 1)], "paid", "cash", 16)
    add_order("awaiting_payment", members[0], None, [("Roti Bakar", 1), ("Jus Alpukat", 1)], "pending", "qris", 1)

    db.execute("INSERT INTO audit_logs (user_id, action, details, created_at) VALUES (?, 'seed', 'Data demo dibuat', ?)",
               (owner, f(now)))
    db.commit()
    db.close()
    print("Database demo berhasil dibuat:", DB_PATH)
    print_accounts()


def print_accounts():
    print("\nAkun demo (email / password / peran):")
    for name, email, pw, role in ACCOUNTS:
        print(f"  {email:<26} {pw:<11} {role}")


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
