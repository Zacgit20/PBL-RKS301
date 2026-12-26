# ChatOps SOC Bot Interaktif (`soc/chatops/`)

Bot Telegram **read-only** berbasis Python 3.12 standard library (tanpa `pip install` / library eksternal) yang dijalankan di `soc-siem` (`10.10.40.2`) sebagai service `systemd` terpisah, **berdampingan** dengan skrip alert real-time `/var/ossec/integrations/custom-telegram`.

---

## Arsitektur Coexistence (Tanpa Bentrok Bot Token)

Bot ini **aman** memakai Bot Token yang sama dengan `custom-telegram`:

- **`/var/ossec/integrations/custom-telegram`** (dipanggil Wazuh Manager) hanya melakukan outbound **`POST /sendMessage`** saat ada alert `Level >= 10`.
- **`/opt/itcorner-soc-bot/itcorner_soc_bot.py`** (`itcorner-soc-bot.service`) menjadi **satu-satunya consumer** Long-Polling **`getUpdates`** (`timeout=25s`, `allowed_updates=["message"]`).

> Pastikan tidak ada webhook aktif atau instance bot kedua yang juga memanggil `getUpdates` dengan token yang sama (jika terjadi, Telegram akan mengembalikan `HTTP 409 Conflict` yang langsung dicatat ke `journalctl`).

---

## Daftar Perintah

Menu perintah otomatis didaftarkan ke Telegram via `setMyCommands` saat service mulai berjalan.

| Perintah | Argumen Opsional | Deskripsi |
| :--- | :--- | :--- |
| `/help` | — | Tampilkan daftar perintah & informasi mode read-only |
| `/status` | — | Status layanan lokal loopback (`wazuh-manager:55000`, `wazuh-indexer:9200`, `wazuh-dashboard:443`), CPU/Load Avg, RAM, Disk (`/`), cluster health Indexer (fallback ramah untuk RBAC read-only), ringkasan alert 24 jam, ringkasan Wazuh agents, dan status TheHive 5 |
| `/agents` | — | Jumlah `Active` / `Disconnected` / `Pending` / `Never connected` beserta daftar agent, OS, dan `lastKeepAlive` WIB |
| `/alerts` | `[jumlah] [min_level]` | Alert terbaru dari `wazuh-alerts-*` (default `5 10`, maks `15`), menampilkan Rule ID, Level, sensor, IP sumber (termasuk Suricata & FIM), dan deskripsi |
| `/topip` | `[jam]` | Top 10 IP sumber/penyerang dalam `jam` terakhir (default `24`, maks `168`, `rule.level >= TOPIP_MIN_LEVEL`), mencakup `data.srcip`, `data.src_ip`, dan `data.client_ip` |
| `/cases` | `[jumlah]` | Ringkasan `Open/InProgress` vs `Closed` dan daftar case TheHive 5 terbaru (default `5`, maks `15`) |

---

## Kontrol Keamanan

- **Fail-closed:** Bot menolak start (`exit 1`) bila `TELEGRAM_BOT_TOKEN` atau `TELEGRAM_ALLOWED_CHAT_IDS` kosong.
- **Strict allowlist:** Pesan dari `chat_id` di luar `TELEGRAM_ALLOWED_CHAT_IDS` (atau `user_id` di luar `TELEGRAM_ALLOWED_USER_IDS` bila diisi) diabaikan diam-diam tanpa balasan dan dicatat ke log.
- **Pemisahan kredensial:** Semua token/password hanya dibaca dari `/etc/default/itcorner-soc-bot` (`chown root:root`, `chmod 600`) oleh `systemd` sebelum menurunkan proses ke `DynamicUser=yes`.
- **Read-only:** Hanya melakukan operasi baca (`GET` / `_search` / `listCase`); tidak mengubah firewall, Wazuh, atau TheHive.
- **Anti-injection & anti-leak:** Seluruh output dinamis di-escape dengan `html.escape()` (aman dari payload XSS `<script>`) dan semua secret disamarkan pada pesan error/log (`redact_secret()`).
- **Rate limit:** Cooldown per `chat_id` (`BOT_COOLDOWN_SECONDS=2`) mencegah flood ke API lokal.
- **BotFather Privacy Mode:** Disarankan tetap **ON** di grup SOC agar bot hanya menerima pesan perintah (`/command`).
- **Rekomendasi least privilege:** Gunakan akun **read-only** untuk Wazuh Indexer, Wazuh Manager API, dan TheHive 5 API key.

---

## Panduan Deploy di `soc-siem` (`10.10.40.2`)

### 1. Salin file dari workstation ke `/tmp` di `soc-siem`

```powershell
scp soc/chatops/itcorner_soc_bot.py soc/chatops/itcorner-soc-bot.service soc/chatops/itcorner-soc-bot.env.example wazuh:/tmp/
```

### 2. Instalasi & hardening izin di `soc-siem`

```bash
ssh wazuh

sudo install -d -m 755 /opt/itcorner-soc-bot
sudo install -m 755 -o root -g root /tmp/itcorner_soc_bot.py /opt/itcorner-soc-bot/itcorner_soc_bot.py
sudo install -m 644 -o root -g root /tmp/itcorner-soc-bot.service /etc/systemd/system/itcorner-soc-bot.service
sudo install -m 600 -o root -g root /tmp/itcorner-soc-bot.env.example /etc/default/itcorner-soc-bot

# Hapus salinan sementara di /tmp
rm -f /tmp/itcorner_soc_bot.py /tmp/itcorner-soc-bot.service /tmp/itcorner-soc-bot.env.example

# Isi kredensial asli langsung di server (JANGAN commit ke Git!)
sudo nano /etc/default/itcorner-soc-bot

# Pastikan izin tetap 600 milik root
sudo chmod 600 /etc/default/itcorner-soc-bot
sudo chown root:root /etc/default/itcorner-soc-bot
```

### 3. Aktifkan & verifikasi service

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now itcorner-soc-bot.service
sudo systemctl status itcorner-soc-bot.service --no-pager
sudo journalctl -u itcorner-soc-bot.service -n 30 --no-pager
```

### 4. Uji perintah di Telegram

Kirim secara berurutan di grup SOC yang ada di `TELEGRAM_ALLOWED_CHAT_IDS`:
- `/help`
- `/status`
- `/agents`
- `/alerts 5 10`
- `/topip 24`
- `/cases 5`

Pastikan juga uji negatif: kirim `/status` dari akun/chat lain di luar allowlist dan pastikan bot **tidak membalas**, serta tercatat `Akses ditolak (di luar allowlist)` di `journalctl`.

---

## Menjalankan Unit Test (Lokal)

```bash
python3 -m py_compile soc/chatops/itcorner_soc_bot.py soc/chatops/test_itcorner_soc_bot.py
python3 -m unittest discover -s soc/chatops -v
```

---

## File dalam Direktori Ini

- `itcorner_soc_bot.py` — Skrip utama bot Long-Polling (Python standard library)
- `itcorner-soc-bot.service` — Unit file `systemd` dengan hardening `DynamicUser=yes`
- `itcorner-soc-bot.env.example` — Template konfigurasi kredensial untuk `/etc/default/itcorner-soc-bot`
- `test_itcorner_soc_bot.py` — Unit test (`unittest` standar)
- `README.md` — Dokumentasi arsitektur, keamanan, dan panduan deployment
