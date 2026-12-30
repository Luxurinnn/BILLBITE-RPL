"""
main.py - Aplikasi web FJ BILLIARD (Flask + SQLite).

Jalankan:  python main.py   lalu buka http://127.0.0.1:5000

Susunan file ini:
  1. Konfigurasi
  2. Fungsi bantu (database, keamanan, hak akses)
  3. Autentikasi (login / register / logout)
  4. Dashboard
  5. Meja & sesi bermain
  6. Booking
  7. Menu & pesanan
  8. Pembayaran / transaksi
  9. Pengaturan (owner)
"""
import math
import os
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import helpers
from database import DB_PATH, create_database, get_connection

BASE_DIR = Path(__file__).resolve().parent

# =====================================================================
# 1. KONFIGURASI
# =====================================================================
OPEN_HOUR = 10             # jam buka
CLOSE_HOUR = 24            # jam tutup (24 = tengah malam)
MAX_BOOKING_HOURS = 5      # durasi booking maksimal (jam)
MAX_ADVANCE_DAYS = 30      # booking maksimal H+30
MAX_ACTIVE_BOOKINGS = 5    # batas booking aktif per member
BOOKING_HOLD_MINUTES = 30  # booking 'pending' kedaluwarsa bila tidak dikonfirmasi
BILLING_BLOCK_MINUTES = 30 # tagihan dihitung per blok 30 menit (minimal 1 blok)
DEFAULT_RATE = 40000       # tarif per jam bila belum diatur owner
DEMO_MODE = os.environ.get("DEMO_MODE", "1") == "1"  # tampilkan tombol akun demo di halaman login

app = Flask(__name__)


def _load_secret_key():
    """Kunci sesi disimpan di file agar pengguna tidak logout setiap server restart."""
    env_key = os.environ.get("FLASK_SECRET_KEY")
    if env_key:
        return env_key
    key_file = BASE_DIR / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    return key_file.read_text().strip()


app.secret_key = _load_secret_key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

if not DB_PATH.exists():  # pertama kali dijalankan: buat database + data demo otomatis
    from setup_demo import main as seed_demo
    seed_demo()
else:
    create_database()

# =====================================================================
# 2. FUNGSI BANTU
# =====================================================================
ALL_ROLES = ("member", "staff", "kitchen", "waiter", "owner")
STAFF_ROLES = ("staff", "owner")
SERVICE_ROLES = ("staff", "waiter", "owner")

NAV = [  # (endpoint, label, ikon, role yang boleh melihat)
    ("dashboard", "Dashboard", "dashboard", ALL_ROLES),
    ("meja", "Meja Billiard", "table", ALL_ROLES),
    ("booking", "Booking", "calendar", ("member", *SERVICE_ROLES)),
    ("menu", "Menu F&B", "menu", ALL_ROLES),
    ("pesanan", "Pesanan", "orders", ALL_ROLES),
    ("transaksi", "Transaksi", "wallet", ("member", "staff", "owner")),
    ("pengaturan", "Pengaturan", "settings", ("owner",)),
]

app.jinja_env.filters.update(rupiah=helpers.rupiah, tgl=helpers.tgl, jam=helpers.jam,
                             tglwaktu=helpers.tglwaktu, bln=helpers.bln)
app.jinja_env.globals.update(foto=helpers.foto, slugify=helpers.slugify, STATUS=helpers.STATUS,
                             ICONS=helpers.ICONS, ROLE_LABEL=helpers.ROLE_LABEL,
                             CATEGORY_LABEL=helpers.CATEGORY_LABEL,
                             METHOD_LABEL=helpers.METHOD_LABEL)


def now():
    return datetime.now().replace(microsecond=0)


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def get_db():
    if "db" not in g:
        g.db = get_connection()
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def load_user_and_check_csrf():
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        row = get_db().execute(
            "SELECT id, full_name, email, role, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row and row["is_active"]:
            g.user = row
        else:
            session.clear()
    if request.method == "POST":
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(expected, sent):
            abort(400, "Token keamanan tidak valid. Muat ulang halaman lalu coba lagi.")


@app.context_processor
def inject_globals():
    nav = []
    if g.get("user"):
        nav = [n for n in NAV if g.user["role"] in n[3]]
    return {"user": g.get("user"), "nav": nav, "demo_mode": DEMO_MODE, "now_str": fmt(now())}


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not g.user:
            flash("Silakan login terlebih dahulu.", "info")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def log_action(action, details=""):
    get_db().execute("INSERT INTO audit_logs (user_id, action, details, created_at) VALUES (?, ?, ?, ?)",
                     (g.user["id"] if g.get("user") else None, action, details, fmt(now())))


def get_rate():
    row = get_db().execute("SELECT hourly_rate FROM rate_settings ORDER BY id DESC LIMIT 1").fetchone()
    return row["hourly_rate"] if row else DEFAULT_RATE


def unique_code(prefix, table, column):
    db = get_db()
    while True:
        code = f"{prefix}{now().strftime('%y%m%d')}{secrets.randbelow(9000) + 1000}"
        if not db.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (code,)).fetchone():
            return code


def calc_bill(started_at, ended_at, rate):
    """Tagihan sesi: dibulatkan ke atas per blok 30 menit (minimal 1 blok)."""
    minutes = max(0, (helpers.parse(ended_at) - helpers.parse(started_at)).total_seconds() / 60)
    blocks = max(1, math.ceil(minutes / BILLING_BLOCK_MINUTES))
    return minutes, blocks, int(blocks * rate * BILLING_BLOCK_MINUTES / 60)


def housekeeping():
    """Merapikan status booking yang sudah lewat waktu (dipanggil tiap halaman penting dibuka)."""
    db = get_db()
    n = now()
    db.execute("UPDATE bookings SET status='expired' WHERE status='pending' AND created_at < ?",
               (fmt(n - timedelta(minutes=BOOKING_HOLD_MINUTES)),))
    db.execute("""UPDATE bookings SET status='expired'
                  WHERE status IN ('pending','confirmed') AND end_at < ?
                    AND id NOT IN (SELECT booking_id FROM sessions WHERE booking_id IS NOT NULL)""",
               (fmt(n),))
    db.commit()


def table_overview():
    """Daftar semua meja beserta status saat ini: tersedia / dipakai / dibooking / nonaktif."""
    db = get_db()
    ns = fmt(now())
    tables = db.execute("SELECT id, table_number, is_active FROM billiard_tables ORDER BY table_number").fetchall()
    sessions = {r["table_id"]: r for r in db.execute("""
        SELECT s.id, s.table_id, s.started_at, u.full_name AS customer
        FROM sessions s
        LEFT JOIN bookings b ON s.booking_id = b.id
        LEFT JOIN users u ON b.customer_id = u.id
        WHERE s.status = 'active'""")}
    bookings = db.execute("""
        SELECT b.id, b.table_id, b.start_at, b.end_at, b.status, u.full_name AS customer
        FROM bookings b JOIN users u ON u.id = b.customer_id
        WHERE b.status IN ('pending','confirmed') AND b.end_at > ?
        ORDER BY b.start_at""", (ns,)).fetchall()
    result = []
    for t in tables:
        item = dict(t)
        mine = [b for b in bookings if b["table_id"] == t["id"]]
        current = [b for b in mine if b["start_at"] <= ns]
        item["session"] = sessions.get(t["id"])
        item["current_booking"] = current[0] if current else None
        item["next_booking"] = next((b for b in mine if b["start_at"] > ns), None)
        if not t["is_active"]:
            item["status"] = "nonaktif"
        elif item["session"]:
            item["status"] = "dipakai"
        elif current:
            item["status"] = "dibooking"
        else:
            item["status"] = "tersedia"
        result.append(item)
    return result


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def show_error(error):
    messages = {400: "Permintaan tidak valid.", 403: "Anda tidak punya akses ke halaman ini.",
                404: "Halaman tidak ditemukan."}
    detail = error.description if error.code == 400 else messages.get(error.code, "")
    return render_template("error.html", code=error.code, message=detail), error.code


# =====================================================================
# 3. AUTENTIKASI
# =====================================================================
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.route("/", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row and row["is_active"] and check_password_hash(row["password_hash"], password):
            session.clear()
            session["user_id"] = row["id"]
            flash(f"Selamat datang, {row['full_name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Email atau password salah.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        error = None
        if len(name) < 3:
            error = "Nama lengkap minimal 3 karakter."
        elif not EMAIL_RE.match(email):
            error = "Format email tidak valid."
        elif len(password) < 6:
            error = "Password minimal 6 karakter."
        elif password != confirm:
            error = "Konfirmasi password tidak sama."
        elif get_db().execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            error = "Email sudah terdaftar."
        if error:
            flash(error, "error")
        else:
            # email_verified=1: demo kelas tidak memakai pengiriman email sungguhan
            get_db().execute(
                "INSERT INTO users (full_name, email, password_hash, role, email_verified, is_active, created_at)"
                " VALUES (?, ?, ?, 'member', 1, 1, ?)", (name, email, generate_password_hash(password), fmt(now())))
            get_db().commit()
            flash("Akun berhasil dibuat. Silakan login.", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Anda sudah keluar.", "info")
    return redirect(url_for("login"))


# =====================================================================
# 4. DASHBOARD
# =====================================================================
@app.route("/dashboard")
@login_required
def dashboard():
    housekeeping()
    db = get_db()
    n = now()
    today = n.strftime("%Y-%m-%d")
    role = g.user["role"]
    data = {"tables": table_overview(), "rate": get_rate()}
    data["tables_in_use"] = sum(1 for t in data["tables"] if t["status"] == "dipakai")
    data["tables_free"] = sum(1 for t in data["tables"] if t["status"] == "tersedia")

    if role in STAFF_ROLES:
        data["revenue_today"] = db.execute(
            "SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid' AND paid_at LIKE ?",
            (today + "%",)).fetchone()[0]
        data["bookings_today"] = db.execute(
            "SELECT COUNT(*) FROM bookings WHERE start_at LIKE ? AND status IN ('pending','confirmed','completed')",
            (today + "%",)).fetchone()[0]
        data["pending_bookings"] = db.execute("SELECT COUNT(*) FROM bookings WHERE status='pending'").fetchone()[0]
        data["upcoming"] = db.execute("""
            SELECT b.*, bt.table_number, u.full_name AS customer FROM bookings b
            JOIN billiard_tables bt ON bt.id=b.table_id JOIN users u ON u.id=b.customer_id
            WHERE b.status IN ('pending','confirmed') AND b.end_at > ? ORDER BY b.start_at LIMIT 5""",
            (fmt(n),)).fetchall()
        # pendapatan 7 hari terakhir untuk grafik batang
        days = [(n - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
        sums = {r["d"]: r["t"] for r in db.execute(
            "SELECT substr(paid_at,1,10) d, SUM(amount) t FROM payments WHERE status='paid' AND paid_at >= ? GROUP BY d",
            (days[0],))}
        series = [{"date": d, "total": sums.get(d, 0)} for d in days]
        peak = max([s["total"] for s in series] + [1])
        for s in series:
            s["pct"] = max(4, round(s["total"] * 100 / peak)) if s["total"] else 4
        data["revenue_series"] = series
        data["week_total"] = sum(s["total"] for s in series)

    if role in STAFF_ROLES or role in ("kitchen", "waiter"):
        data["orders_active"] = db.execute(
            "SELECT COUNT(*) FROM orders WHERE status IN ('queued','preparing','ready')").fetchone()[0]
        data["orders_recent"] = orders_query(limit=5, only_active=True)

    if role == "member":
        data["my_bookings"] = db.execute("""
            SELECT b.*, bt.table_number FROM bookings b JOIN billiard_tables bt ON bt.id=b.table_id
            WHERE b.customer_id=? AND b.status IN ('pending','confirmed') AND b.end_at > ?
            ORDER BY b.start_at LIMIT 3""", (g.user["id"], fmt(n))).fetchall()
        data["my_orders"] = orders_query(customer_id=g.user["id"], limit=3, only_active=True)
    return render_template("dashboard.html", **data)


# =====================================================================
# 5. MEJA & SESI BERMAIN
# =====================================================================
@app.route("/meja")
@login_required
def meja():
    housekeeping()
    return render_template("meja.html", tables=table_overview(), rate=get_rate(),
                           block_minutes=BILLING_BLOCK_MINUTES)


@app.route("/meja/<int:table_id>/mulai", methods=["POST"])
@roles_required(*STAFF_ROLES)
def start_walkin(table_id):
    """Mulai sesi tanpa booking (pelanggan datang langsung)."""
    db = get_db()
    info = next((t for t in table_overview() if t["id"] == table_id), None)
    if not info or info["status"] == "nonaktif":
        flash("Meja tidak tersedia.", "error")
    elif info["status"] == "dipakai":
        flash("Meja sedang dipakai.", "error")
    elif info["status"] == "dibooking":
        flash("Meja sedang dibooking. Mulai sesi lewat menu Booking.", "error")
    else:
        db.execute("INSERT INTO sessions (table_id, staff_id, started_at, status) VALUES (?, ?, ?, 'active')",
                   (table_id, g.user["id"], fmt(now())))
        log_action("session_start", f"Meja {info['table_number']} (walk-in)")
        db.commit()
        flash(f"Sesi Meja {info['table_number']} dimulai.", "success")
    return redirect(url_for("meja"))


@app.route("/sesi/<int:session_id>/selesai", methods=["POST"])
@roles_required(*STAFF_ROLES)
def end_session(session_id):
    db = get_db()
    method = request.form.get("method", "cash")
    sess = db.execute("""SELECT s.*, bt.table_number FROM sessions s
                         JOIN billiard_tables bt ON bt.id=s.table_id
                         WHERE s.id=? AND s.status='active'""", (session_id,)).fetchone()
    if not sess or method not in ("cash", "qris"):
        flash("Sesi tidak ditemukan atau metode pembayaran tidak valid.", "error")
        return redirect(url_for("meja"))
    end = fmt(now())
    minutes, blocks, amount = calc_bill(sess["started_at"], end, get_rate())
    db.execute("UPDATE sessions SET status='completed', ended_at=? WHERE id=?", (end, session_id))
    if sess["booking_id"]:
        db.execute("UPDATE bookings SET status='completed' WHERE id=?", (sess["booking_id"],))
        booking_payment = db.execute(
            "SELECT id FROM payments WHERE booking_id=? AND status='paid' ORDER BY id DESC LIMIT 1",
            (sess["booking_id"],)).fetchone()
        if booking_payment:
            db.execute("UPDATE payments SET session_id=? WHERE id=?", (session_id, booking_payment["id"]))
            log_action("session_end", f"Meja {sess['table_number']} - {round(minutes)} menit - Rp{amount}")
            db.commit()
            flash(f"Meja {sess['table_number']} selesai: {round(minutes)} menit. Pembayaran booking sudah lunas "
                  f"sebelum bermain.", "success")
            return redirect(url_for("meja"))
    ref = "QRIS-" + secrets.token_hex(4).upper() if method == "qris" else None
    db.execute("""INSERT INTO payments (payment_code, booking_id, session_id, recorded_by, method, amount,
                  status, provider_reference, paid_at, created_at) VALUES (?, ?, ?, ?, ?, ?, 'paid', ?, ?, ?)""",
               (unique_code("PAY", "payments", "payment_code"), sess["booking_id"], session_id, g.user["id"],
                method, amount, ref, end, end))
    log_action("session_end", f"Meja {sess['table_number']} - {round(minutes)} menit - Rp{amount}")
    db.commit()
    flash(f"Meja {sess['table_number']} selesai: {round(minutes)} menit, tagihan {helpers.rupiah(amount)} "
          f"({helpers.METHOD_LABEL[method]}) lunas.", "success")
    return redirect(url_for("meja"))


@app.route("/meja/<int:table_id>/toggle", methods=["POST"])
@roles_required("owner")
def toggle_table(table_id):
    db = get_db()
    info = next((t for t in table_overview() if t["id"] == table_id), None)
    if not info:
        abort(404)
    if info["status"] == "dipakai":
        flash("Meja sedang dipakai, tidak bisa dinonaktifkan.", "error")
    else:
        db.execute("UPDATE billiard_tables SET is_active = 1 - is_active WHERE id=?", (table_id,))
        log_action("table_toggle", f"Meja {info['table_number']}")
        db.commit()
        flash(f"Meja {info['table_number']} {'diaktifkan' if not info['is_active'] else 'dinonaktifkan'}.", "success")
    return redirect(url_for("meja"))


# =====================================================================
# 6. BOOKING
# =====================================================================
def time_options():
    return [f"{h:02d}:{m:02d}" for h in range(OPEN_HOUR, CLOSE_HOUR) for m in (0, 30)]


def find_conflict(table_id, start_dt, end_dt):
    """Cek bentrok dengan booking lain / sesi yang sedang berjalan. Mengembalikan pesan atau None."""
    db = get_db()
    clash = db.execute("""SELECT start_at, end_at FROM bookings WHERE table_id=? AND status IN ('pending','confirmed')
                          AND start_at < ? AND end_at > ? LIMIT 1""",
                       (table_id, fmt(end_dt), fmt(start_dt))).fetchone()
    if clash:
        return f"Meja sudah dibooking pada {helpers.jam(clash['start_at'])}-{helpers.jam(clash['end_at'])}."
    active = db.execute("SELECT 1 FROM sessions WHERE table_id=? AND status='active'", (table_id,)).fetchone()
    if active and start_dt < now() + timedelta(minutes=BILLING_BLOCK_MINUTES):
        return "Meja sedang dipakai. Pilih jam yang lebih lambat."
    return None


@app.route("/booking")
@roles_required("member", *SERVICE_ROLES)
def booking():
    housekeeping()
    db = get_db()
    is_staff = g.user["role"] in SERVICE_ROLES
    status_filter = request.args.get("status", "semua")
    groups = {"menunggu": ("pending",), "aktif": ("confirmed",), "riwayat": ("completed", "cancelled", "expired")}
    sql = """SELECT b.*, bt.table_number, u.full_name AS customer,
                    (SELECT p.id FROM payments p WHERE p.booking_id=b.id ORDER BY p.id DESC LIMIT 1) AS payment_id,
                    (SELECT p.status FROM payments p WHERE p.booking_id=b.id ORDER BY p.id DESC LIMIT 1) AS payment_status,
                    (SELECT p.method FROM payments p WHERE p.booking_id=b.id ORDER BY p.id DESC LIMIT 1) AS payment_method,
                    (SELECT p.amount FROM payments p WHERE p.booking_id=b.id ORDER BY p.id DESC LIMIT 1) AS payment_amount
             FROM bookings b
             JOIN billiard_tables bt ON bt.id=b.table_id JOIN users u ON u.id=b.customer_id WHERE 1=1"""
    params = []
    if not is_staff:
        sql += " AND b.customer_id=?"
        params.append(g.user["id"])
    if status_filter in groups:
        sql += f" AND b.status IN ({','.join('?' * len(groups[status_filter]))})"
        params += groups[status_filter]
    sql += " ORDER BY CASE WHEN b.status IN ('pending','confirmed') THEN 0 ELSE 1 END, b.start_at"
    rows = db.execute(sql + " LIMIT 100", params).fetchall()
    active_sessions = {r["booking_id"] for r in db.execute(
        "SELECT booking_id FROM sessions WHERE status='active' AND booking_id IS NOT NULL")}
    busy_tables = {t["id"] for t in table_overview() if t["status"] == "dipakai"}
    counts = {"semua": 0, "menunggu": 0, "aktif": 0, "riwayat": 0}
    count_sql = "SELECT status, COUNT(*) c FROM bookings" + ("" if is_staff else " WHERE customer_id=?") + " GROUP BY status"
    for r in db.execute(count_sql, () if is_staff else (g.user["id"],)):
        counts["semua"] += r["c"]
        for key, sts in groups.items():
            if r["status"] in sts:
                counts[key] += r["c"]
    members = db.execute("SELECT id, full_name FROM users WHERE role='member' AND is_active=1 ORDER BY full_name"
                         ).fetchall() if is_staff else []
    return render_template("booking.html", bookings=rows, tables=table_overview(), rate=get_rate(),
                           times=time_options(), members=members, status_filter=status_filter, counts=counts,
                           selected_table=request.args.get("table", type=int), today=now().strftime("%Y-%m-%d"),
                           max_date=(now() + timedelta(days=MAX_ADVANCE_DAYS)).strftime("%Y-%m-%d"),
                           max_hours=MAX_BOOKING_HOURS, active_sessions=active_sessions, busy_tables=busy_tables,
                           open_hour=OPEN_HOUR, close_hour=CLOSE_HOUR, hold_minutes=BOOKING_HOLD_MINUTES)


@app.route("/booking/baru", methods=["POST"])
@roles_required("member", *SERVICE_ROLES)
def booking_create():
    db = get_db()
    is_staff = g.user["role"] in SERVICE_ROLES
    try:
        table_id = int(request.form.get("table_id", ""))
        hours = int(request.form.get("hours", ""))
        start_dt = datetime.strptime(f"{request.form.get('date')} {request.form.get('start')}", "%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        flash("Data booking belum lengkap atau tidak valid.", "error")
        return redirect(url_for("booking"))
    end_dt = start_dt + timedelta(hours=hours)
    customer_id = g.user["id"]
    if is_staff:
        customer_id = request.form.get("customer_id", type=int)
        if not customer_id or not db.execute("SELECT 1 FROM users WHERE id=? AND role='member'", (customer_id,)).fetchone():
            flash("Pilih member untuk booking ini.", "error")
            return redirect(url_for("booking"))

    table = db.execute("SELECT * FROM billiard_tables WHERE id=? AND is_active=1", (table_id,)).fetchone()
    midnight = datetime.combine(start_dt.date(), datetime.min.time()) + timedelta(hours=CLOSE_HOUR)
    error = None
    if not table:
        error = "Meja tidak tersedia."
    elif not 1 <= hours <= MAX_BOOKING_HOURS:
        error = f"Durasi booking 1-{MAX_BOOKING_HOURS} jam."
    elif start_dt < now() - timedelta(minutes=5):
        error = "Waktu booking sudah lewat."
    elif start_dt > now() + timedelta(days=MAX_ADVANCE_DAYS):
        error = f"Booking maksimal {MAX_ADVANCE_DAYS} hari ke depan."
    elif start_dt.hour < OPEN_HOUR or end_dt > midnight:
        error = f"Jam operasional {OPEN_HOUR:02d}:00 - {CLOSE_HOUR % 24:02d}:00. Booking harus selesai sebelum tutup."
    elif db.execute("SELECT COUNT(*) FROM bookings WHERE customer_id=? AND status IN ('pending','confirmed') AND end_at>?",
                    (customer_id, fmt(now()))).fetchone()[0] >= MAX_ACTIVE_BOOKINGS:
        error = f"Maksimal {MAX_ACTIVE_BOOKINGS} booking aktif per member."
    else:
        error = find_conflict(table_id, start_dt, end_dt)
    if error:
        flash(error, "error")
        return redirect(url_for("booking", table=table_id))

    status = "confirmed" if is_staff else "pending"
    code = unique_code("BK", "bookings", "booking_code")
    db.execute("INSERT INTO bookings (booking_code, customer_id, table_id, start_at, end_at, status, created_at)"
               " VALUES (?, ?, ?, ?, ?, ?, ?)",
               (code, customer_id, table_id, fmt(start_dt), fmt(end_dt), status, fmt(now())))
    booking_id = db.execute("SELECT id FROM bookings WHERE booking_code=?", (code,)).fetchone()["id"]
    method = request.form.get("method", "qris")
    if method not in ("cash", "qris"):
        method = "qris"
    amount = get_rate() * hours
    payment_status = "paid" if is_staff else "pending"
    provider_reference = ("QRIS-" + secrets.token_hex(4).upper()) if is_staff and method == "qris" else None
    payment_code = unique_code("PAY", "payments", "payment_code")
    db.execute("""INSERT INTO payments (payment_code, booking_id, recorded_by, method, amount, status,
                  provider_reference, paid_at, created_at)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
               (payment_code, booking_id, g.user["id"] if is_staff else None, method, amount,
                payment_status, provider_reference, fmt(now()) if is_staff else None, fmt(now())))
    log_action("booking_create", f"{code} Meja {table['table_number']}")
    db.commit()
    if is_staff:
        flash(f"Booking {code} untuk Meja {table['table_number']} langsung terkonfirmasi.", "success")
    else:
        flash(f"Booking {code} dibuat. Menunggu konfirmasi kasir (maks. {BOOKING_HOLD_MINUTES} menit).", "success")
    return redirect(url_for("booking"))


@app.route("/booking/<int:booking_id>/<action>", methods=["POST"])
@roles_required("member", *SERVICE_ROLES)
def booking_action(booking_id, action):
    db = get_db()
    is_staff = g.user["role"] in SERVICE_ROLES
    b = db.execute("""SELECT b.*, bt.table_number FROM bookings b JOIN billiard_tables bt ON bt.id=b.table_id
                      WHERE b.id=?""", (booking_id,)).fetchone()
    if not b or (not is_staff and b["customer_id"] != g.user["id"]):
        abort(404)

    if action == "batal":
        if b["status"] not in ("pending", "confirmed"):
            flash("Booking ini tidak bisa dibatalkan.", "error")
        elif db.execute("SELECT 1 FROM sessions WHERE booking_id=?", (booking_id,)).fetchone():
            flash("Sesi untuk booking ini sudah berjalan.", "error")
        else:
            db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
            db.execute("""UPDATE payments SET status=CASE WHEN status='paid' THEN 'refunded'
                          ELSE 'failed' END WHERE booking_id=?""", (booking_id,))
            log_action("booking_cancel", b["booking_code"])
            db.commit()
            flash(f"Booking {b['booking_code']} dibatalkan.", "success")
    elif action == "konfirmasi" and is_staff:
        if b["status"] != "pending":
            flash("Booking ini sudah tidak menunggu konfirmasi.", "error")
        else:
            payment = db.execute(
                "SELECT id, method, status FROM payments WHERE booking_id=? ORDER BY id DESC LIMIT 1",
                (booking_id,)).fetchone()
            if not payment:
                flash("Pembayaran booking tidak ditemukan.", "error")
                return redirect(url_for("booking"))
            if payment["status"] == "pending" and payment["method"] == "qris":
                flash("Booking QRIS belum dibayar oleh member.", "error")
                return redirect(url_for("booking"))
            if payment["status"] != "paid":
                db.execute("""UPDATE payments SET status='paid', paid_at=?, recorded_by=?, provider_reference=?
                              WHERE id=?""",
                           (fmt(now()), g.user["id"], "CASH-" + secrets.token_hex(4).upper(),
                            payment["id"]))
            db.execute("UPDATE bookings SET status='confirmed' WHERE id=?", (booking_id,))
            log_action("booking_confirm", b["booking_code"])
            db.commit()
            flash(f"Booking {b['booking_code']} dikonfirmasi.", "success")
    elif action == "mulai" and is_staff:
        if b["status"] != "confirmed":
            flash("Hanya booking terkonfirmasi yang bisa dimulai.", "error")
        elif b["start_at"][:10] != now().strftime("%Y-%m-%d"):
            flash("Sesi hanya bisa dimulai pada hari booking.", "error")
        elif db.execute("SELECT 1 FROM sessions WHERE table_id=? AND status='active'", (b["table_id"],)).fetchone():
            flash(f"Meja {b['table_number']} masih dipakai.", "error")
        else:
            db.execute("INSERT INTO sessions (booking_id, table_id, staff_id, started_at, status) VALUES (?, ?, ?, ?, 'active')",
                       (booking_id, b["table_id"], g.user["id"], fmt(now())))
            log_action("session_start", f"{b['booking_code']} Meja {b['table_number']}")
            db.commit()
            flash(f"Sesi Meja {b['table_number']} dimulai dari booking {b['booking_code']}.", "success")
            return redirect(url_for("meja"))
    else:
        abort(404)
    return redirect(url_for("booking"))


@app.route("/api/booking/slots")
@login_required
def booking_slots():
    """Jadwal terisi untuk satu meja pada satu tanggal (dipakai grafik ketersediaan di halaman booking)."""
    table_id = request.args.get("table_id", type=int)
    date = request.args.get("date", "")
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return jsonify([])
    rows = get_db().execute("""SELECT start_at, end_at, status FROM bookings WHERE table_id=?
                               AND status IN ('pending','confirmed') AND start_at < ? AND end_at > ?""",
                            (table_id, fmt(day + timedelta(days=1)), fmt(day))).fetchall()
    slots = [{"start": helpers.jam(r["start_at"]) if r["start_at"][:10] == date else "00:00",
              "end": helpers.jam(r["end_at"]) if r["end_at"][:10] == date else "24:00",
              "status": r["status"]} for r in rows]
    if date == now().strftime("%Y-%m-%d"):
        busy = get_db().execute("SELECT started_at FROM sessions WHERE table_id=? AND status='active'", (table_id,)).fetchone()
        if busy:
            end = now() + timedelta(minutes=BILLING_BLOCK_MINUTES)
            slots.append({"start": helpers.jam(busy["started_at"]), "end": end.strftime("%H:%M"), "status": "playing"})
    return jsonify(slots)


# =====================================================================
# 7. MENU & PESANAN
# =====================================================================
FLOW = {"queued": "preparing", "preparing": "ready", "ready": "served"}
FLOW_ROLES = {"queued": ("kitchen", "owner"), "preparing": ("kitchen", "owner"),
              "ready": ("waiter", "owner")}


@app.route("/menu")
@login_required
def menu():
    db = get_db()
    items = db.execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()
    active_tables = []
    if g.user["role"] in ("waiter", "owner"):
        active_tables = db.execute("""SELECT s.id, bt.table_number FROM sessions s
                                      JOIN billiard_tables bt ON bt.id = s.table_id
                                      WHERE s.status='active' ORDER BY bt.table_number""").fetchall()
    return render_template("menu.html", items=items, active_tables=active_tables)


@app.route("/menu/tambah", methods=["POST"])
@roles_required("owner")
def menu_add():
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "")
    price = request.form.get("price", type=int)
    if len(name) < 2 or category not in helpers.CATEGORY_LABEL or price is None or price < 0:
        flash("Data menu tidak valid.", "error")
    else:
        get_db().execute("INSERT INTO menu_items (name, category, price, is_available) VALUES (?, ?, ?, 1)",
                         (name, category, price))
        log_action("menu_add", name)
        get_db().commit()
        flash(f"Menu '{name}' ditambahkan. Foto: static/img/menu/{helpers.slugify(name)}.jpg", "success")
    return redirect(url_for("menu"))


@app.route("/menu/<int:item_id>/ubah", methods=["POST"])
@roles_required("owner")
def menu_edit(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM menu_items WHERE id=?", (item_id,)).fetchone()
    if not item:
        abort(404)
    if request.form.get("toggle"):
        db.execute("UPDATE menu_items SET is_available = 1 - is_available WHERE id=?", (item_id,))
        flash(f"Status '{item['name']}' diubah.", "success")
    else:
        price = request.form.get("price", type=int)
        if price is None or price < 0:
            flash("Harga tidak valid.", "error")
            return redirect(url_for("menu"))
        db.execute("UPDATE menu_items SET price=? WHERE id=?", (price, item_id))
        flash(f"Harga '{item['name']}' diperbarui.", "success")
    log_action("menu_edit", item["name"])
    db.commit()
    return redirect(url_for("menu"))


def orders_query(customer_id=None, status=None, limit=100, only_active=False):
    """Daftar pesanan lengkap dengan item, meja, dan info pembayaran."""
    db = get_db()
    sql = """SELECT o.*, u.full_name AS customer, bt.table_number,
                    p.id AS pay_id, p.method, p.status AS pay_status, p.amount
             FROM orders o
             LEFT JOIN users u ON u.id = o.customer_id
             LEFT JOIN sessions s ON s.id = o.session_id
             LEFT JOIN billiard_tables bt ON bt.id = s.table_id
             LEFT JOIN payments p ON p.order_id = o.id
             WHERE 1=1"""
    params = []
    if customer_id:
        sql += " AND o.customer_id = ?"
        params.append(customer_id)
    if status:
        sql += " AND o.status = ?"
        params.append(status)
    if only_active:
        sql += " AND o.status IN ('awaiting_payment','queued','preparing','ready')"
    sql += " ORDER BY o.created_at DESC, o.id DESC LIMIT ?"
    params.append(limit)
    orders = [dict(r) for r in db.execute(sql, params).fetchall()]
    if orders:
        ids = [o["id"] for o in orders]
        items = db.execute(f"SELECT * FROM order_items WHERE order_id IN ({','.join('?' * len(ids))})", ids).fetchall()
        for o in orders:
            o["items"] = [i for i in items if i["order_id"] == o["id"]]
            o["total"] = sum(i["quantity"] * i["unit_price"] for i in o["items"])
    return orders


@app.route("/pesanan")
@login_required
def pesanan():
    role = g.user["role"]
    db = get_db()
    status = request.args.get("status", "aktif")
    scope = g.user["id"] if role == "member" else None
    all_orders = orders_query(customer_id=scope, limit=200)
    counts = {"aktif": 0, "semua": len(all_orders)}
    for o in all_orders:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
        if o["status"] not in ("served", "cancelled"):
            counts["aktif"] += 1
    if status == "aktif":
        shown = [o for o in all_orders if o["status"] not in ("served", "cancelled")]
    elif status == "semua":
        shown = all_orders
    else:
        shown = [o for o in all_orders if o["status"] == status]
    return render_template("pesanan.html", orders=shown, counts=counts, status_filter=status,
                           flow=FLOW, flow_roles=FLOW_ROLES)


@app.route("/pesanan/baru", methods=["POST"])
@roles_required("member", "waiter", "owner")
def order_create():
    db = get_db()
    is_service = g.user["role"] in ("waiter", "owner")
    method = request.form.get("method", "cash")
    if method not in ("cash", "qris"):
        method = "cash"
    wanted = {}
    for key, value in request.form.items():
        if key.startswith("qty_") and key[4:].isdigit():
            try:
                qty = int(value)
            except ValueError:
                continue
            if 1 <= qty <= 20:
                wanted[int(key[4:])] = qty
    if not wanted:
        flash("Keranjang masih kosong.", "error")
        return redirect(url_for("menu"))
    rows = db.execute(f"SELECT * FROM menu_items WHERE is_available=1 AND id IN ({','.join('?' * len(wanted))})",
                      list(wanted)).fetchall()
    if len(rows) != len(wanted):
        flash("Ada menu yang tidak tersedia lagi. Periksa kembali pesanan Anda.", "error")
        return redirect(url_for("menu"))

    session_id = None
    customer_id = None if is_service else g.user["id"]
    if is_service:
        session_id = request.form.get("session_id", type=int) or None
        customer_id = request.form.get("customer_id", type=int) or None
    else:  # member yang sedang bermain otomatis ditautkan ke mejanya
        active = db.execute("""SELECT s.id FROM sessions s JOIN bookings b ON b.id=s.booking_id
                               WHERE s.status='active' AND b.customer_id=? LIMIT 1""", (g.user["id"],)).fetchone()
        session_id = active["id"] if active else None
    paid_now = g.user["role"] == "owner" and request.form.get("paid_now") == "1"
    ts = fmt(now())
    count_today = db.execute("SELECT COUNT(*) FROM orders WHERE created_at LIKE ?", (ts[:10] + "%",)).fetchone()[0]
    number = f"ORD-{now().strftime('%Y%m%d')}-{count_today + 1:03d}"
    while db.execute("SELECT 1 FROM orders WHERE order_number=?", (number,)).fetchone():
        count_today += 1
        number = f"ORD-{now().strftime('%Y%m%d')}-{count_today + 1:03d}"
    cur = db.execute("INSERT INTO orders (order_number, customer_id, session_id, status, created_at) VALUES (?, ?, ?, ?, ?)",
                     (number, customer_id, session_id, "queued" if paid_now else "awaiting_payment", ts))
    order_id = cur.lastrowid
    total = 0
    for item in rows:
        qty = wanted[item["id"]]
        total += qty * item["price"]
        db.execute("INSERT INTO order_items (order_id, menu_item_id, item_name, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
                   (order_id, item["id"], item["name"], qty, item["price"]))
    db.execute("""INSERT INTO payments (payment_code, order_id, recorded_by, method, amount, status,
                  provider_reference, paid_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
               (unique_code("PAY", "payments", "payment_code"), order_id, g.user["id"] if paid_now else None,
                method, total, "paid" if paid_now else "pending",
                ("QRIS-" + secrets.token_hex(4).upper()) if (paid_now and method == "qris") else None,
                ts if paid_now else None, ts))
    log_action("order_create", f"{number} {helpers.rupiah(total)}")
    db.commit()
    flash(f"Pesanan {number} dibuat. Total {helpers.rupiah(total)}." +
          ("" if paid_now else " Silakan selesaikan pembayaran."), "success")
    return redirect(url_for("pesanan"))


@app.route("/pesanan/<int:order_id>/status", methods=["POST"])
@roles_required("kitchen", "waiter", "owner")
def order_status(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        abort(404)
    nxt = FLOW.get(order["status"])
    if not nxt or g.user["role"] not in FLOW_ROLES[order["status"]]:
        flash("Status pesanan tidak bisa diubah oleh Anda.", "error")
    else:
        db.execute("UPDATE orders SET status=? WHERE id=?", (nxt, order_id))
        log_action("order_status", f"{order['order_number']} -> {nxt}")
        db.commit()
        flash(f"{order['order_number']}: {helpers.STATUS['order'][nxt][0]}.", "success")
    return redirect(request.referrer or url_for("pesanan"))


@app.route("/pesanan/<int:order_id>/batal", methods=["POST"])
@roles_required("member", "waiter", "owner")
def order_cancel(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        abort(404)
    is_service = g.user["role"] in ("waiter", "owner")
    allowed = ("awaiting_payment", "queued") if is_service else ("awaiting_payment",)
    if (not is_service and order["customer_id"] != g.user["id"]) or order["status"] not in allowed:
        flash("Pesanan ini tidak bisa dibatalkan.", "error")
    else:
        db.execute("UPDATE orders SET status='cancelled' WHERE id=?", (order_id,))
        db.execute("UPDATE payments SET status='failed' WHERE order_id=? AND status='pending'", (order_id,))
        db.execute("UPDATE payments SET status='refunded' WHERE order_id=? AND status='paid'", (order_id,))
        log_action("order_cancel", order["order_number"])
        db.commit()
        flash(f"Pesanan {order['order_number']} dibatalkan.", "success")
    return redirect(url_for("pesanan"))


# =====================================================================
# 8. PEMBAYARAN / TRANSAKSI
# =====================================================================
@app.route("/transaksi")
@roles_required("member", *STAFF_ROLES)
def transaksi():
    db = get_db()
    is_staff = g.user["role"] in STAFF_ROLES
    status = request.args.get("status", "semua")
    sql = """SELECT p.*, o.order_number, bt.table_number, u.full_name AS customer,
                    COALESCE(b.booking_code, '') AS booking_code,
                    CASE WHEN p.order_id IS NOT NULL THEN 'Pesanan'
                         WHEN p.session_id IS NOT NULL THEN 'Sesi Meja' ELSE 'Booking' END AS kind
             FROM payments p
             LEFT JOIN orders o ON o.id = p.order_id
             LEFT JOIN sessions s ON s.id = p.session_id
             LEFT JOIN bookings b ON b.id = COALESCE(p.booking_id, s.booking_id)
             LEFT JOIN billiard_tables bt ON bt.id = s.table_id
             LEFT JOIN users u ON u.id = COALESCE(o.customer_id, b.customer_id)
             WHERE 1=1"""
    params = []
    if not is_staff:
        sql += " AND COALESCE(o.customer_id, b.customer_id) = ?"
        params.append(g.user["id"])
    base_sql, base_params = sql, list(params)
    if status in helpers.STATUS["payment"]:
        sql += " AND p.status = ?"
        params.append(status)
    rows = db.execute(sql + " ORDER BY COALESCE(p.paid_at, p.created_at) DESC, p.id DESC LIMIT 150", params).fetchall()
    counts = {"semua": 0}
    for r in db.execute(base_sql, base_params).fetchall():
        counts["semua"] += 1
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    summary = None
    if is_staff:
        today = now().strftime("%Y-%m-%d")
        q = lambda where, *a: db.execute(f"SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid' {where}", a).fetchone()[0]
        summary = {"today": q("AND paid_at LIKE ?", today + "%"), "total": q(""),
                   "cash": q("AND method='cash'"), "qris": q("AND method='qris'"),
                   "pending": db.execute("SELECT COUNT(*) FROM payments WHERE status='pending'").fetchone()[0]}
    return render_template("transaksi.html", payments=rows, counts=counts, status_filter=status, summary=summary)


@app.route("/pembayaran/<int:payment_id>/bayar", methods=["POST"])
@roles_required("member", *STAFF_ROLES)
def pay(payment_id):
    db = get_db()
    p = db.execute("""SELECT p.*, o.customer_id AS order_customer,
                             b.customer_id AS booking_customer
                      FROM payments p
                      LEFT JOIN orders o ON o.id = p.order_id
                      LEFT JOIN bookings b ON b.id = p.booking_id
                      WHERE p.id=?""", (payment_id,)).fetchone()
    if not p:
        abort(404)
    is_staff = g.user["role"] in STAFF_ROLES
    is_cashier = g.user["role"] in STAFF_ROLES
    if (p["status"] != "pending"
            or (is_cashier and not p["order_id"] and not p["booking_id"])
            or (not is_staff and not (
                (p["order_customer"] == g.user["id"] and p["method"] == "qris")
                or (p["booking_customer"] == g.user["id"] and p["method"] == "qris")
            ))):
        flash("Pembayaran ini tidak bisa diproses.", "error")
        return redirect(url_for("transaksi"))
    ts = fmt(now())
    ref = ("QRIS-SIM-" + secrets.token_hex(4).upper()) if p["method"] == "qris" else None
    db.execute("UPDATE payments SET status='paid', paid_at=?, recorded_by=?, provider_reference=? WHERE id=?",
               (ts, g.user["id"] if is_staff else None, ref, payment_id))
    if p["order_id"]:
        db.execute("UPDATE orders SET status='queued' WHERE id=? AND status='awaiting_payment'", (p["order_id"],))
    if p["booking_id"]:
        db.execute("UPDATE bookings SET status='confirmed' WHERE id=? AND status='pending'", (p["booking_id"],))
    log_action("payment_paid", p["payment_code"])
    db.commit()
    flash(f"Pembayaran {p['payment_code']} ({helpers.rupiah(p['amount'])}) berhasil.", "success")
    return redirect(request.referrer or url_for("transaksi"))


# =====================================================================
# 9. PENGATURAN (OWNER)
# =====================================================================
@app.route("/pengaturan")
@roles_required("owner")
def pengaturan():
    db = get_db()
    users = db.execute("SELECT id, full_name, email, role, is_active FROM users ORDER BY role, full_name").fetchall()
    logs = db.execute("""SELECT a.*, u.full_name FROM audit_logs a LEFT JOIN users u ON u.id=a.user_id
                         ORDER BY a.id DESC LIMIT 12""").fetchall()
    return render_template("pengaturan.html", rate=get_rate(), users=users, logs=logs,
                           block_minutes=BILLING_BLOCK_MINUTES)


@app.route("/pengaturan/tarif", methods=["POST"])
@roles_required("owner")
def set_rate():
    rate = request.form.get("hourly_rate", type=int)
    if rate is None or rate < 1000 or rate > 1000000:
        flash("Tarif harus antara Rp 1.000 dan Rp 1.000.000 per jam.", "error")
    else:
        get_db().execute("INSERT INTO rate_settings (hourly_rate, effective_from, updated_by) VALUES (?, ?, ?)",
                         (rate, fmt(now()), g.user["id"]))
        log_action("rate_update", helpers.rupiah(rate))
        get_db().commit()
        flash(f"Tarif per jam diubah menjadi {helpers.rupiah(rate)}.", "success")
    return redirect(url_for("pengaturan"))


@app.route("/pengaturan/user/<int:user_id>", methods=["POST"])
@roles_required("owner")
def set_user(user_id):
    role = request.form.get("role", "")
    active = 1 if request.form.get("is_active") == "1" else 0
    if user_id == g.user["id"]:
        flash("Anda tidak bisa mengubah akun Anda sendiri.", "error")
    elif role not in helpers.ROLE_LABEL:
        flash("Peran tidak valid.", "error")
    else:
        get_db().execute("UPDATE users SET role=?, is_active=? WHERE id=?", (role, active, user_id))
        log_action("user_update", f"user {user_id} -> {role}, aktif={active}")
        get_db().commit()
        flash("Data pengguna diperbarui.", "success")
    return redirect(url_for("pengaturan"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG", "1") == "1")
