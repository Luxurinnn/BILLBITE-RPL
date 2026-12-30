# FJ BILLIARD – Sistem Manajemen Billiard

Aplikasi web (Flask + SQLite) untuk mengelola tempat billiard: **booking meja, sesi bermain & tagihan, menu F&B, pesanan dapur, dan pembayaran**.

## Cara menjalankan

**Windows (paling mudah):** klik dua kali **`jalankan.bat`** lalu buka http://127.0.0.1:5000

**Manual:**
```bash
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python setup_demo.py --reset    # (opsional) reset database + data contoh; otomatis dibuat saat pertama kali jalan
python main.py
```
> Jalankan `python setup_demo.py --reset` sebelum tampil di kelas agar jam booking/sesi contoh kembali segar.

## Akun demo
| Peran | Email | Password |
|---|---|---|
| Member | user@gmail.com | user |
| Member | sinta@gmail.com | sinta123 |
| Kasir (staff) | staff@fjbilliard.com | staff123 |
| Dapur | kitchen@fjbilliard.com | kitchen123 |
| Pelayan | waiter@fjbilliard.com | waiter123 |
| Owner | owner@fjbilliard.com | owner123 |

Di halaman login ada tombol cepat (Member / Kasir / Dapur / Owner). Matikan dengan variabel `DEMO_MODE=0`.

## Alur demo yang disarankan (±7 menit)
1. **Member** → *Booking*: pilih meja, tanggal, jam (klik grafik ketersediaan), ajukan. Coba pilih jam bentrok → ditolak.
2. **Kasir** → *Booking*: **Konfirmasi** booking tadi → **Mulai Sesi** (booking hari ini).
3. **Kasir** → *Meja*: lihat timer berjalan & estimasi tagihan → **Selesai & Bayar** (Tunai/QRIS).
4. **Member** → *Menu*: tambah ke keranjang → pesan (QRIS) → *Pesanan* → **Bayar QRIS** (simulasi).
5. **Kasir** menerima pembayaran pesanan. **Dapur** → *Pesanan*: **Mulai Proses** → **Tandai Siap**. **Pelayan** → **Sudah Disajikan**.
6. **Kasir/Owner** → *Transaksi*: semua pembayaran & ringkasan. **Owner** → *Pengaturan*: ubah tarif, kelola peran pengguna.

## Fitur per peran
| Fitur | Member | Kasir | Dapur | Pelayan | Owner |
|---|:-:|:-:|:-:|:-:|:-:|
| Lihat dashboard & status meja | ✓ | ✓ | ✓ | ✓ | ✓ |
| Booking meja (cek bentrok otomatis) | ✓ | ✓ (untuk member) | – | ✓ (untuk member) | ✓ |
| Konfirmasi booking, mulai & akhiri sesi | – | ✓ | – | – | ✓ |
| Pesan menu F&B, bayar QRIS (simulasi) | ✓ | – | – | ✓ | ✓ |
| Terima pembayaran pesanan | – | ✓ | – | – | ✓ |
| Proses pesanan hingga siap | – | – | ✓ | – | ✓ |
| Sajikan pesanan yang siap | – | – | – | ✓ | ✓ |
| Transaksi / pembayaran | milik sendiri | pesanan saja | – | – | semua |
| Kelola menu, tarif, pengguna, nonaktifkan meja | – | – | – | – | ✓ |

## Aturan bisnis
- Jam operasional 10:00–24:00; durasi booking 1–5 jam; maksimal H+30; maksimal 5 booking aktif per member.
- Booking member berstatus *Menunggu* dan **kedaluwarsa otomatis** bila tidak dikonfirmasi dalam 30 menit.
- Tagihan sesi = tarif/jam, dibulatkan ke atas per **30 menit** (minimal 1 blok).
- Pesanan: Menunggu Bayar → Antrian → Diproses → Siap → Selesai.
- Pembayaran tunai harus dikonfirmasi kasir; QRIS disimulasikan (tanpa payment gateway).

## Foto Anda
Salin foto ke `static/img/` (lihat `static/img/LETAKKAN_FOTO_DI_SINI.txt`), lalu refresh. Tanpa edit kode:
- `logo.png` (logo), `hero.jpg` (latar login & banner dashboard)
- `meja/default.jpg` atau `meja/01.jpg` … `meja/12.jpg`
- `menu/kopi-susu.jpg`, `menu/nasi-goreng.jpg`, dst. (nama menu huruf kecil, spasi → `-`)

Warna tema ada di bagian atas `static/css/style.css` (variabel `--accent` dll).

## Struktur proyek
```
BILLBITE/
├── main.py            # semua route / logika (sudah diberi bagian 1–9)
├── database.py        # skema tabel & koneksi SQLite
├── helpers.py         # format rupiah/tanggal, label status, ikon, pencarian foto
├── setup_demo.py      # membuat database + data contoh (--reset)
├── jalankan.bat       # peluncur satu klik (Windows)
├── requirements.txt
├── templates/         # base.html, auth_base.html, _macros.html + halaman
└── static/
    ├── css/style.css
    ├── js/            # app.js (umum), booking.js, cart.js
    └── img/           # taruh foto di sini
```

## Catatan
- Verifikasi email dilewati (semua akun langsung aktif) karena tidak memakai SMTP.
- Kunci sesi disimpan di `secret.key` (dibuat otomatis) agar login tidak hilang saat server restart.
- Semua form dilindungi token CSRF; password disimpan dalam bentuk hash.
- Pengguna dapat mengubah nickname, memotong/menyesuaikan foto profil (JPG/PNG/WEBP maksimal 2 MB), dan password dari menu profil.
