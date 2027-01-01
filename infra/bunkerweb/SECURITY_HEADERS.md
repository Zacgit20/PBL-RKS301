# Konfigurasi CSP BunkerWeb — `itcorner.id`

Dokumen ini mendokumentasikan baseline **aktual** `Content-Security-Policy-Report-Only` (CSP) yang disajikan oleh **BunkerWeb** (`10.10.10.2:443`) untuk layanan **`itcorner.id`**, **target** perubahan minimal allowlist CSP berdasarkan hasil verifikasi read-only & review Danish, serta hal-hal yang **masih menunggu verifikasi**. Header keamanan lain (termasuk HSTS) berada di luar lingkup PR ini.

- **Terakhir diverifikasi:** `2027-01-01` (read-only `curl` + scan statis source code live `itcorner_web`)
- **Pengelola header:** BunkerWeb (aplikasi Flask di `http://127.0.0.1:5000` tidak mengirim header CSP secara langsung)
- **Status perubahan:** **Belum diterapkan ke BunkerWeb UI** (tahap dokumentasi & koordinasi)
- **Catatan TLS:** Verifikasi TLS ketat (`curl` tanpa `-k`) pada `https://itcorner.id/health` menghasilkan `curl: (60) SSL certificate problem: self-signed certificate` karena sertifikat lab masih self-signed. Header di bawah dibaca menggunakan `curl -k` khusus untuk inspeksi header.
- **Keamanan:** Dokumen ini tidak memuat secret, token, password, cookie, maupun isi `.env`.

---

## 1. Perbandingan Konfigurasi CSP Aktual vs Target

| Directive / Variabel | Kondisi Aktual (Live) | Target Konfigurasi (Direncanakan) | Status |
|---|---|---|---|
| **Mode CSP** (`CONTENT_SECURITY_POLICY_REPORT_ONLY`) | **ON** (`Content-Security-Policy-Report-Only`) | **Tetap ON** (Report-Only) | Belum siap Enforce |
| **`script-src`** | `'self' https://cdn.tailwindcss.com https://app.sandbox.midtrans.com https://app.midtrans.com` | `'self' https://app.sandbox.midtrans.com https://app.midtrans.com` | Hapus `cdn.tailwindcss.com` (0 referensi di kode) |
| **`style-src`** | `'self' 'unsafe-inline'` | `'self' 'unsafe-inline'` | Pertahankan sampai popup Midtrans Snap diuji di Console |
| **`img-src`** | `'self' data: blob: https://images.unsplash.com` | `'self' data: blob:` | Pertahankan `blob:` (`script.js:221`), hapus `images.unsplash.com` (0 referensi di kode) |
| **`connect-src`** | `'self' https://app.sandbox.midtrans.com https://api.sandbox.midtrans.com https://app.midtrans.com https://api.midtrans.com` | Tetap sama | Seluruh origin Midtrans dipertahankan |
| **`frame-src`** | `https://app.sandbox.midtrans.com https://app.midtrans.com` | Tetap sama | Seluruh origin Midtrans dipertahankan |
| **`default-src` / `font-src` / `form-action` / `base-uri` / `object-src` / `frame-ancestors`** | `'self'` / `'self'` / `'self'` / `'self'` / `'none'` / `'self'` | Tetap sama | Sesuai kebutuhan aplikasi |

---

## 2. Nilai Header CSP Lengkap

### A. Aktual (Terverifikasi pada `/`, `/login`, `/register`, `/detail/2`, `/health`)

```text
Content-Security-Policy-Report-Only: default-src 'self'; script-src 'self' https://cdn.tailwindcss.com https://app.sandbox.midtrans.com https://app.midtrans.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://images.unsplash.com; font-src 'self'; connect-src 'self' https://app.sandbox.midtrans.com https://api.sandbox.midtrans.com https://app.midtrans.com https://api.midtrans.com; frame-src https://app.sandbox.midtrans.com https://app.midtrans.com; form-action 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'
```

> Catatan: halaman error `HTTP/2 404` bawaan BunkerWeb (untuk route yang tidak ada) menyajikan kebijakan CSP Enforce internal milik BunkerWeb secara terpisah (`default-src 'none'; ... 'nonce-...'`). Hal tersebut normal dan tidak diatur oleh header `itcorner.id`.

### B. Target `CONTENT_SECURITY_POLICY` (Mode Report-Only Tetap ON)

```text
default-src 'self'; script-src 'self' https://app.sandbox.midtrans.com https://app.midtrans.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' https://app.sandbox.midtrans.com https://api.sandbox.midtrans.com https://app.midtrans.com https://api.midtrans.com; frame-src https://app.sandbox.midtrans.com https://app.midtrans.com; form-action 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'
```

**Diff perubahan CSP:**
```diff
- script-src 'self' https://cdn.tailwindcss.com https://app.sandbox.midtrans.com https://app.midtrans.com;
+ script-src 'self' https://app.sandbox.midtrans.com https://app.midtrans.com;
- img-src 'self' data: blob: https://images.unsplash.com;
+ img-src 'self' data: blob:;
```

---

## 3. Lokasi Pengaturan CSP di BunkerWeb UI

Pengaturan aktif disimpan di `/var/lib/bunkerweb/db.sqlite3` dan dikelola melalui **BunkerWeb Web UI** (akses lokal via SSH tunnel `http://localhost:7000`, lihat `MIGRATION_RUNBOOK.md`).

Navigasi: **Services → `itcorner.id` → Headers**

| Pengaturan | Fungsi | Nilai / Posisi Saat Diterapkan Nanti |
|---|---|---|
| `CONTENT_SECURITY_POLICY` | Kolom teks berisi string directive CSP | Isi nilai **Target** pada Bagian 2B |
| `CONTENT_SECURITY_POLICY_REPORT_ONLY` | Toggle mode pengiriman header | **Tetap ON** *(ON = `Content-Security-Policy-Report-Only`; OFF = Enforce)* |

**Peringatan:** Jangan mengedit `/var/lib/bunkerweb/db.sqlite3` secara langsung. Selalu backup terlebih dahulu sebelum menyimpan perubahan di UI.

---

## 4. Bukti Kesesuaian Source Code (`itcorner_web`)

- **Tailwind CSS:** `base.html` dan `login.html` sudah memakai `/static/css/tailwind.css` (`'self'`). `0` referensi `cdn.tailwindcss.com`.
- **Hero banner:** `index.html:27` sudah memakai `/static/images/hero-laptop.jpg` (`'self'`). `0` referensi `images.unsplash.com`.
- **Preview upload Admin:** `static/script.js:221` memakai `URL.createObjectURL(file)` → memerlukan **`blob:`** pada `img-src` (sudah aktif di header live).
- **Midtrans Snap Sandbox:** `order_detail.html:516` memuat `https://app.sandbox.midtrans.com/snap/snap.js`; polling status berjalan same-origin (`fetch` → `/orders/<id>/midtrans/status`), lalu Flask memanggil `https://api.sandbox.midtrans.com/v2/{order_id}/status` secara server-to-server (`midtrans_service.py:25-32`).
- **Inline script/style/handler:** `0` ditemukan di 28 template HTML; `0` `eval()` / `new Function()` / `WebSocket` / `<iframe>` / external `<form action>`.

---

## 5. Hal yang Masih Menunggu Verifikasi

1. **Uji Console browser manual pada popup Midtrans Snap Sandbox** (buka popup pembayaran di `/orders/<id>`, lalu tutup tanpa membayar jika hanya cek CSP) untuk memastikan `snap.js` tidak memicu pelanggaran `[Report Only]` tambahan (terutama pada `style-src`, `img-src`, dan `connect-src`).
2. **Keputusan evaluasi `'unsafe-inline'` pada `style-src`:** hanya boleh dihapus setelah popup Snap Sandbox terbukti bersih tanpa `'unsafe-inline'`.
3. **Penambahan `report-uri` / `report-to` (opsional):** header live saat ini belum memiliki endpoint pelaporan CSP sehingga pelanggaran hanya tampak di DevTools Console browser.
4. **Kesiapan CSP Enforce:** **Belum direkomendasikan (`NOT READY`)** sampai poin 1 selesai tanpa pelanggaran `[Report Only]`.

---

## 6. Prosedur Backup, Verifikasi, dan Rollback

### Backup Sebelum Perubahan (di `web-server` `10.10.10.2`)

> **Catatan SQLite WAL:** Jangan mengandalkan penyalinan `db.sqlite3` saja ketika mode **WAL** aktif, karena transaksi terbaru dapat masih berada di `db.sqlite3-wal` (dengan metadata di `db.sqlite3-shm`) dan menghasilkan backup yang tidak konsisten. Gunakan mekanisme **SQLite online backup** (`sqlite3 .backup`) atau buat snapshot konsisten yang mencakup `db.sqlite3`, `db.sqlite3-wal`, dan `db.sqlite3-shm` sesuai prosedur yang tepat. *(Jangan menjalankan backup produksi kecuali saat benar-benar akan menerapkan perubahan yang sudah disetujui.)*

```bash
BACKUP_DIR="/root/backup-bunkerweb-headers-$(date +%Y%m%d-%H%M%S)"
sudo install -d -m 700 "$BACKUP_DIR"

# Opsi 1 (direkomendasikan saat layanan aktif): SQLite online backup
sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 ".backup '$BACKUP_DIR/db.sqlite3'"

# Opsi 2 (alternatif jika sqlite3 CLI tidak tersedia):
# Ambil snapshot konsisten ketiga file database + WAL + SHM secara bersamaan
# (mis. dengan layanan penulis dihentikan sementara agar state konsisten):
# sudo cp -a /var/lib/bunkerweb/db.sqlite3 \
#   /var/lib/bunkerweb/db.sqlite3-wal \
#   /var/lib/bunkerweb/db.sqlite3-shm "$BACKUP_DIR/"

sudo cp -a /etc/bunkerweb/variables.env "$BACKUP_DIR/"
sudo ls -lh "$BACKUP_DIR"
```

### Verifikasi Pasca-Perubahan (`curl`)
```bash
for p in / /login /register /detail/2 /health; do
  echo "=== $p ==="
  curl -k -sS -D - -o /dev/null --resolve itcorner.id:443:10.10.10.2 "https://itcorner.id${p}" \
    | grep -iE "^(HTTP/|content-security-policy)"
done
```
*(Gunakan `-k` hanya untuk membaca header selama sertifikat lab masih self-signed; validasi TLS tetap dicatat terpisah.)*

### Rollback CSP
1. Kembalikan nilai `CONTENT_SECURITY_POLICY` ke directive CSP aktual pada Bagian 2A (tanpa prefiks `Content-Security-Policy-Report-Only:`) melalui **BunkerWeb UI → Services → `itcorner.id` → Headers**, pastikan `CONTENT_SECURITY_POLICY_REPORT_ONLY` tetap **ON**, lalu simpan.
2. Fallback penuh (bila UI bermasalah): pulihkan snapshot konsisten `db.sqlite3` (dan pasangan `-wal`/`-shm` bila memakai Opsi 2; jangan mencampur `db.sqlite3` hasil backup dengan `-wal`/`-shm` lama yang berbeda) serta `variables.env` dari `$BACKUP_DIR`, lalu `sudo systemctl restart bunkerweb bunkerweb-scheduler bunkerweb-ui` setelah koordinasi dengan Zacky/PIC Infra.
