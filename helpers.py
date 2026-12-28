"""
helpers.py - Fungsi bantu tampilan: format rupiah/tanggal, label status, ikon, dan pencarian foto.
"""
import re
from datetime import datetime
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


# ---------- Waktu & uang ----------
def parse(value):
    if not value:
        return None
    text = str(value)
    if len(text) >= 19:
        return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    if len(text) >= 16:
        return datetime.strptime(text[:16], "%Y-%m-%d %H:%M")
    return datetime.strptime(text[:10], "%Y-%m-%d")


def rupiah(value):
    return "Rp " + f"{int(value or 0):,}".replace(",", ".")


def tgl(value):
    d = parse(value)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else "-"


def jam(value):
    d = parse(value)
    return d.strftime("%H:%M") if d else "-"


def tglwaktu(value):
    d = parse(value)
    return f"{d.day} {MONTHS[d.month - 1]}, {d.strftime('%H:%M')}" if d else "-"


def bln(value):
    d = parse(value)
    return MONTHS[d.month - 1] if d else ""


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


# ---------- Foto ----------
def foto(*names):
    """Mengembalikan path static dari foto pertama yang ada (jpg/jpeg/png/webp), atau None."""
    for name in names:
        for ext in ("jpg", "jpeg", "png", "webp"):
            if (STATIC_DIR / "img" / f"{name}.{ext}").exists():
                return f"img/{name}.{ext}"
    return None


# ---------- Label status ----------
# tone: ok (hijau), warn (kuning), info (biru), danger (merah), muted (abu), live (hijau berdenyut)
STATUS = {
    "table": {
        "tersedia": ("Tersedia", "ok"),
        "dipakai": ("Sedang Dipakai", "live"),
        "dibooking": ("Dibooking", "warn"),
        "nonaktif": ("Nonaktif", "muted"),
    },
    "booking": {
        "pending": ("Menunggu Konfirmasi", "warn"),
        "confirmed": ("Terkonfirmasi", "ok"),
        "completed": ("Selesai", "info"),
        "cancelled": ("Dibatalkan", "danger"),
        "expired": ("Kedaluwarsa", "muted"),
    },
    "order": {
        "awaiting_payment": ("Menunggu Bayar", "warn"),
        "queued": ("Antrian", "info"),
        "preparing": ("Diproses", "live"),
        "ready": ("Siap Disajikan", "ok"),
        "served": ("Selesai", "muted"),
        "cancelled": ("Dibatalkan", "danger"),
    },
    "payment": {
        "pending": ("Belum Dibayar", "warn"),
        "paid": ("Lunas", "ok"),
        "failed": ("Gagal", "danger"),
        "refunded": ("Dikembalikan", "muted"),
    },
}

ROLE_LABEL = {"member": "Member", "owner": "Owner", "staff": "Kasir / Staff", "kitchen": "Dapur", "waiter": "Pelayan"}
CATEGORY_LABEL = {"food": "Makanan", "drink": "Minuman", "other": "Lainnya"}
METHOD_LABEL = {"cash": "Tunai", "qris": "QRIS"}

# ---------- Ikon (gaya garis, 24x24) ----------
ICONS = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "table": '<rect x="2" y="6" width="20" height="12" rx="3"/><circle cx="7" cy="10" r="1"/><circle cx="12" cy="14" r="1"/><circle cx="17" cy="10" r="1"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "menu": '<path d="M18 8h1a4 4 0 0 1 0 8h-1"/><path d="M2 8h16v9a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4z"/><path d="M6 1v3M10 1v3M14 1v3"/>',
    "orders": '<path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z"/><path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/>',
    "wallet": '<path d="M20 12V8H6a2 2 0 0 1 0-4h12v4"/><path d="M4 6v12a2 2 0 0 0 2 2h14v-4"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9 7 7M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "users": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    "trend": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "burger": '<path d="M3 12h18M3 6h18M3 18h18"/>',
    "cart": '<circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/>',
    "qr": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3M21 14v3M14 21h7"/>',
    "cash": '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/>',
    "ball": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/>',
    "alert": '<circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/>',
    "eye": '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12z"/><circle cx="12" cy="12" r="3"/>',
}
