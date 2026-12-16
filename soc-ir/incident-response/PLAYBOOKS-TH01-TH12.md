# Playbook Operasional Incident Response (TH-01 s.d. TH-12)

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Arsitektur Acuan:** RPP Rev.4 (13 VM — Termasuk VM 13 Honeypot Sensor)  
**Acuan Ruleset:** `config/wazuh/local_rules.xml` (`100101`–`100118`, `100120`–`100123`) & `network-config/config/suricata/itcorner-local.rules` (`1000001`–`1000006`)  
**Acuan Matrix:** [../../itcorner-id/tests/security/threat_matrix_soc.md](../../itcorner-id/tests/security/threat_matrix_soc.md)

---

## Ringkasan Indeks Playbook

| ID | Skenario Ancaman | Target Aset | Wazuh Rule (Level) | TheHive Severity | MITRE ATT&CK |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **TH-01** | SQL Injection (SQLi) | Web/App (`10.10.10.2`) | `100101` (Lvl 10) | High (3) | `T1190` |
| **TH-02** | Cross-Site Scripting (XSS) | Web/App (`10.10.10.2`) | `100101` (Lvl 10) | High (3) | `T1059.007` |
| **TH-03** | Web Login Brute-Force | Web/App (`10.10.10.2`) | `100102` (Lvl 10) | High (3) | `T1110` |
| **TH-04** | Malicious File Upload / Web Shell | Web/App (`10.10.10.2`) | `100105` (Lvl 12) | Critical (4) | `T1505.003` |
| **TH-05** | SSH Brute-Force DMZ Web Server | Web/App (`10.10.10.2:22`) | `100103` (Lvl 12) | Critical (4) | `T1110.001` |
| **TH-06** | Unauthorized Direct DB Access | Database (`10.10.30.2:5432`) | `100107` (Lvl 12) | Critical (4) | `T1046` |
| **TH-07** | Akses Ilegal Dashboard Admin (`/admin`) | Web/App (`10.10.10.2`) | `100104` (Lvl 10) | High (3) | `T1548` |
| **TH-08** | Brute-Force Active Directory | Windows DC (`10.10.20.3`) | `100108`, `100123` (Lvl 10) | High (3) | `T1078.002`, `T1110` |
| **TH-09** | Port Scanning & Firewall Block Spike | Edge/Internal OPNsense | `100106`, `100109` (Lvl 10) | High (3) | `T1046` |
| **TH-10** | Penghapusan Snapshot Backup Restic | Backup (`10.10.30.3:8000`) | `100110` (Lvl 12) | Critical (4) | `T1485` |
| **TH-11** | Intrusi Shell & Malware Capture (Cowrie) | Honeypot (`10.10.10.3:22/23`) | `100111`–`100114` (Lvl 10–13) | High / Critical (3–4) | `T1110.001`, `T1078`, `T1059.004`, `T1105` |
| **TH-12** | Probe Multi-Layanan & Anti-Pivoting (OpenCanary) | Honeypot (`10.10.10.3`) | `100115`–`100118` (Lvl 10–12) | High / Critical (3–4) | `T1190`, `T1110`, `T1046`, `T1021.001` |

---

## TH-01 — SQL Injection (SQLi) pada Aplikasi Web

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2` — VLAN 10 DMZ) |
| **MITRE ATT&CK** | `T1190` (*Exploit Public-Facing Application*) |
| **Deteksi & Level** | Wazuh Rule **`100101`** (Level 10 — ModSecurity `942xxx`) & Suricata `sid:1000004` (plaintext HTTP) |
| **Log Sumber** | `/var/log/nginx/modsec_audit.log` (WAF JSON), `/var/log/nginx/access.log` |
| **Penanggung Jawab** | Utama: **Nur Arsyika** (Responder) · Pendukung: **Afry Zacky** (WAF), **Laila** (AppSec), **Alan** (DBA) |

1. **Deteksi & Triase Awal:**
   - Cek Alert di TheHive (`[Wazuh Lvl 10] Rule 100101`), verifikasi `transaction.messages.details.ruleId` (`942xxx`) dan `srcip` / `uri_path`.
   - Pada `10.10.10.2`, pastikan WAF memblokir dengan status `403`:
     ```bash
     sudo tail -n 50 /var/log/nginx/modsec_audit.log | grep -E "942|\"http_code\":403"
     ```
2. **Analisis & Enrichment (Cortex & MISP):**
   - Promosikan alert menjadi Case memakai template **`ITCorner-Web-Attack`**.
   - Jalankan **`MISP_2_1`** pada observable `srcip`. Jika `srcip` adalah IP publik (bukan RFC 1918 `10.10.x.x`), jalankan juga **`VirusTotal_GetReport_3_1`** dan **`Abuse_Finder_3_0`**.
3. **Containment:**
   - Jika request diblokir (`HTTP 403`) dan berasal dari serangan berulang: blokir `srcip` pada **Edge OPNsense (`10.10.1.1`)** di alias `SOC_BLOCKED_IPS` (atau nonaktifkan rule `T01` jika dari `10.10.60.2` pasca-uji).
   - Jika WAF sempat ter-bypass (`HTTP 200`/`500`): blokir IP segera dan hentikan sementara akses eksternal atau aktifkan mode maintenance Nginx.
4. **Eradication & Recovery:**
   - Verifikasi *parameterized query* `%s` pada fungsi database yang ditarget (`itcorner-id/app/models/db.py`).
   - Cek anomali query atau perubahan record tidak sah di PostgreSQL (`10.10.30.2`). Jika terjadi kebocoran/kerusakan data, lakukan restore snapshot Restic oleh DBA.
   - Pastikan `curl -k -i https://10.10.10.2/health` mengembalikan `HTTP 200 OK`.
5. **Penutupan & Evidence:**
   - Simpan cuplikan `modsec_audit.log` di tab **Attachments** Case TheHive.
   - Tutup Case (`TruePositive`, `NoImpact` jika tertahan WAF 403) dan ekspor `srcip` berbahaya ke MISP.

---

## TH-02 — Cross-Site Scripting (XSS) pada Ulasan & Profil

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2` — VLAN 10 DMZ) |
| **MITRE ATT&CK** | `T1059.007` (*Command and Scripting Interpreter: JavaScript*) |
| **Deteksi & Level** | Wazuh Rule **`100101`** (Level 10 — ModSecurity `941xxx`) |
| **Log Sumber** | `/var/log/nginx/modsec_audit.log`, log aplikasi Flask |
| **Penanggung Jawab** | Utama: **Nur Arsyika** (Responder) · Pendukung: **Laila** (AppSec), **Afry Zacky** (WAF) |

1. **Deteksi & Triase Awal:**
   - Periksa alert Rule `100101` dengan `ruleId` berawalan `941` (XSS).
   - Identifikasi endpoint target (mis. `/products` search, ulasan produk, atau profil) dan `http_code` respons WAF.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Web-Attack`**), jalankan `MISP_2_1` (dan `VirusTotal_GetReport_3_1` untuk IP publik) pada `srcip` serta cek payload script pada observable `uri_path`.
3. **Containment:**
   - Blokir `srcip` di OPNsense (`10.10.1.1`) jika terjadi pengulangan.
   - Jika payload Stored XSS terlanjur masuk ke basis data PostgreSQL, nonaktifkan sementara akun pengirim via `/admin/users`.
4. **Eradication & Recovery:**
   - Bersihkan record ulasan/profil yang mengandung payload mentah di PostgreSQL (`10.10.30.2`) oleh DBA.
   - Verifikasi `html.escape()` dan auto-escaping Jinja2 pada template terkait, serta header CSP/cookie `HttpOnly`.
5. **Penutupan & Evidence:**
   - Lampirkan bukti blokir WAF / sanitasi database, tutup Case di TheHive (`TruePositive`), dan catat di MISP.

---

## TH-03 — Web Login Brute-Force (`/login`)

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2` — endpoint `/login`) |
| **MITRE ATT&CK** | `T1110` (*Brute Force*) |
| **Deteksi & Level** | Wazuh Rule **`100102`** (Level 10 — korelasi `5x` dalam `60s` dari helper Rule `100120`: `LOGIN FAILED:`) |
| **Log Sumber** | Log aplikasi Flask (`/var/log/itcorner/` / `docker logs itcorner_web`), `/var/log/nginx/access.log` |
| **Penanggung Jawab** | Utama: **Laila** (Tier-1 / AppSec) · Pendukung: **Nur Arsyika** (Responder), **Muhammad Danish** (OPNsense) |

1. **Deteksi & Triase Awal:**
   - Cek daftar percobaan `LOGIN FAILED:` pada Wazuh Dashboard untuk melihat akun target dan apakah sudah memicu lockout 15 menit (`HTTP 429`).
   - Pastikan tidak ada login sukses (`LOGIN SUCCESS` / `HTTP 302`) tepat setelah burst gagal dari IP yang sama.
2. **Analisis & Enrichment:**
   - Promosikan alert ke Case (**`ITCorner-Auth-BruteForce`**), jalankan `MISP_2_1` pada `srcip` (tambah `VirusTotal_GetReport_3_1` untuk IP publik).
3. **Containment:**
   - Jika serangan berlanjut menembus rate-limit Nginx atau menarget banyak akun (*password spraying*), blokir `srcip` pada **Edge OPNsense (`10.10.1.1`)**.
   - Jika ada akun yang berhasil ditembus, segera nonaktifkan akun tersebut dan invalidasi sesi aktif.
4. **Eradication & Recovery:**
   - Reset kata sandi akun korban yang terdampak, audit riwayat pesanan/profil akun tersebut.
   - Pastikan mekanisme account lockout 15 menit (5x gagal) dan rate limit Nginx tetap aktif.
5. **Penutupan & Evidence:**
   - Lampirkan timeline log gagal/lockout, tutup Case di TheHive, dan publikasikan IP penyerang ke MISP jika berasal dari luar lab.

---

## TH-04 — Malicious File Upload / Indikasi Web Shell (`uploads/`)

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2` — direktori `uploads/`) |
| **MITRE ATT&CK** | `T1505.003` (*Server Software Component: Web Shell*) |
| **Deteksi & Level** | Wazuh Rule **`100105`** (**Level 12 Critical** — Wazuh FIM `syscheck` `if_sid 554` ekstensi `.php|.phtml|.sh|.py|.jsp|.exe|.pl`) |
| **Log Sumber** | Wazuh FIM `syscheck` pada `10.10.10.2`, Nginx `access.log`, log aplikasi Flask |
| **Penanggung Jawab** | Utama: **Afry Zacky** (DevSecOps) & **Nur Arsyika** (Responder) · Pendukung: **Laila** (AppSec) |

1. **Deteksi & Triase Awal (SLA Acknowledge ≤ 5 menit):**
   - Ambil path file persis dari alert `100105` di TheHive / Telegram.
   - Hitung hash file di `10.10.10.2` tanpa mengeksekusinya:
     ```bash
     sha256sum /path/ke/uploads/<nama_file_mencurigakan>
     ```
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Web-Attack`**), tambahkan hash `sha256` sebagai observable `hash` di TheHive, lalu jalankan **`VirusTotal_GetReport_3_1`** dan **`MISP_2_1`**.
   - Periksa `access.log` Nginx apakah file tersebut pernah dipanggil melalui HTTP (`GET /static/uploads/...`).
3. **Containment (SLA ≤ 15 menit):**
   - Pindahkan/karantina file dari direktori web ke folder karantina non-executable (`chmod 000`).
   - Blokir `srcip` pengunggah pada OPNsense (`10.10.1.1`) dan nonaktifkan akun pengunggah di ITCorner.id.
   - Jika terindikasi eksekusi perintah/RCE pada container `itcorner_web`, hentikan container segera (`docker stop itcorner_web`).
4. **Eradication & Recovery:**
   - Audit fungsi validasi upload (ekstensi whitelist, MIME type, ukuran ≤ 2 MB, dan verifikasi *magic bytes*) di `itcorner-id/app/utils/`.
   - Deploy ulang container bersih dari image terverifikasi atau rollback ke `itcorner-app:rollback` dan pastikan `uploads/` ter-mount aman (`noexec` bila memungkinkan).
5. **Penutupan & Evidence:**
   - Unggah hash SHA-256 & hasil scan VirusTotal ke MISP dan TheHive Attachments, lalu tutup Case.

---

## TH-05 — SSH Brute-Force pada Web/App Server DMZ

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2:22`) |
| **MITRE ATT&CK** | `T1110.001` (*Brute Force: Password Guessing*) |
| **Deteksi & Level** | Wazuh Rule **`100103`** (**Level 12 Critical** — `if_matched_sid 5716`, `5x` dalam `60s`, `same_source_ip`) & Suricata `sid:1000002` |
| **Log Sumber** | `/var/log/auth.log` pada `10.10.10.2`, Suricata `eve.json` |
| **Penanggung Jawab** | Utama: **Muhammad Danish** (Network) · Pendukung: **Afry Zacky** (DMZ Server), **Nur Arsyika** (Responder) |

1. **Deteksi & Triase Awal (SLA ≤ 5 menit):**
   - Cek `srcip` penyerang pada alert `100103`. Sesuai firewall matrix (`M01`), port `22` ke `10.10.10.2` hanya boleh diakses dari Management Runner (`10.10.20.2`).
   - Verifikasi di `10.10.10.2` apakah ada sesi SSH sukses (`Accepted`) atau user aktif (`who`, `last -n 10`).
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Auth-BruteForce`**), jalankan `MISP_2_1` pada `srcip`, dan periksa `filterlog` OPNsense mengapa trafik SSH bisa mencapai `10.10.10.2`.
3. **Containment (SLA ≤ 15 menit):**
   - Blokir `srcip` di Edge/Internal OPNsense dan putus sesi SSH mencurigakan (`pkill -KILL -t pts/X`).
   - Pastikan `PasswordAuthentication no` aktif pada `/etc/ssh/sshd_config` di `10.10.10.2` dan port `22` tidak terekspos ke WAN/DMZ lain.
4. **Eradication & Recovery:**
   - Audit `~/.ssh/authorized_keys` dan `/etc/passwd` pada `10.10.10.2`; rotasi SSH deploy key di Management Runner (`10.10.20.2`) bila terindikasi kompromi.
5. **Penutupan & Evidence:**
   - Lampirkan bukti log `/var/log/auth.log` & aturan firewall OPNsense, lalu tutup Case.

---

## TH-06 — Unauthorized Direct Database Access (Port 5432)

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Database Server PostgreSQL (`10.10.30.2:5432` — VLAN 30) |
| **MITRE ATT&CK** | `T1046` (*Network Service Discovery*) / Lateral Movement |
| **Deteksi & Level** | Wazuh Rule **`100107`** (**Level 12 Critical** — Suricata `sid:1000003` *Inline Drop*) |
| **Log Sumber** | Suricata `eve.json` pada OPNsense, `/var/log/postgresql/*.log` pada `10.10.30.2` |
| **Penanggung Jawab** | Utama: **Alan Fabrian** (DBA) & **Muhammad Danish** (Network) · Pendukung: **Nur Arsyika** (Responder) |

1. **Deteksi & Triase Awal (SLA ≤ 5 menit):**
   - Identifikasi `srcip` yang mencoba mengakses `10.10.30.2:5432` selain `10.10.10.2` (Web/App Server).
   - Verifikasi di log Suricata bahwa aksi yang tercatat adalah **`drop`** (*Inline Drop*).
   - Cek log PostgreSQL di `10.10.30.2` untuk memastikan tidak ada koneksi autentikasi yang lolos.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Network-Lateral`**), jalankan `MISP_2_1` pada `srcip`, dan investigasi host internal pemilik `srcip` tersebut (indikasi host VLAN 50/20/60 terkompromi atau salah rute).
3. **Containment (SLA ≤ 15 menit):**
   - Pastikan rule firewall `B01`/`B02` dan `D01` pada **Internal OPNsense (`10.10.1.2`)** hanya mengizinkan `10.10.10.2` → `10.10.30.2:5432`.
   - Isolasi host sumber (`srcip`) dari jaringan VLAN sementara untuk inspeksi malware/skrip.
4. **Eradication & Recovery:**
   - Verifikasi ulang `/etc/postgresql/15/main/pg_hba.conf` di `10.10.30.2` agar tetap whitelist tunggal `10.10.10.2/32` dengan autentikasi `scram-sha-256`.
   - Jika host internal terkompromi, bersihkan proses berbahaya dan rotasi kredensial DB bila diperlukan.
5. **Penutupan & Evidence:**
   - Lampirkan bukti `eve.json` action `drop` dan `pg_hba.conf`, lalu tutup Case.

---

## TH-07 — Percobaan Akses Ilegal Dashboard Administrator (`/admin`)

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Web/App Server (`10.10.10.2` — endpoint `/admin/*`) |
| **MITRE ATT&CK** | `T1548` (*Abuse Elevation Control Mechanism*) |
| **Deteksi & Level** | Wazuh Rule **`100104`** (Level 10 — korelasi `4x` dalam `60s` dari helper Rule `100121`: `UNAUTHORIZED ACCESS`) |
| **Log Sumber** | Log aplikasi Flask, `/var/log/nginx/access.log` |
| **Penanggung Jawab** | Utama: **Laila** (AppSec) · Pendukung: **Nur Arsyika** (Responder), **Muhammad Danish** (Network) |

1. **Deteksi & Triase Awal:**
   - Cek siapa pengakses `/admin` pada log Flask & Nginx (`srcip`, user ID jika sudah login sebagai customer biasa, User-Agent).
   - Ingat kebijakan firewall & Nginx (`E03`): akses `/admin` hanya diizinkan dari subnet admin Tailnet (`100.64.0.0/10`) + wajib RBAC `role == 'admin'`.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Auth-BruteForce`**), periksa apakah `srcip` berasal dari client internal VLAN 50 atau IP publik yang mencoba *forced browsing* / *privilege escalation*.
3. **Containment:**
   - Jika berasal dari akun customer terautentikasi yang mencoba eskalasi hak akses: nonaktifkan akun user tersebut melalui `/admin/users`.
   - Jika berasal dari IP eksternal yang mem-bypass allowlist Nginx: perketat `allow`/`deny` pada `itcorner-id/config/nginx/itcorner.conf` dan blokir `srcip` di Edge OPNsense.
4. **Eradication & Recovery:**
   - Verifikasi decorator RBAC admin pada `itcorner-id/app/routes/` serta jalankan uji negatif RBAC (`pytest tests/unit/test_app.py`).
5. **Penutupan & Evidence:**
   - Lampirkan bukti HTTP `403` dan log `UNAUTHORIZED ACCESS`, lalu tutup Case.

---

## TH-08 — Brute-Force / Account Lockout Windows Active Directory

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Windows Server 2025 AD DS (`10.10.20.3` — VLAN 20) |
| **MITRE ATT&CK** | `T1078.002` (*Valid Accounts: Domain Accounts*) & `T1110` |
| **Deteksi & Level** | Wazuh Rule **`100108`** (Level 10 — Event ID `4740` Account Locked) & **`100123`** (Level 10 — Event ID `4625` `>=5x/60s`) |
| **Log Sumber** | Windows Security EventChannel pada `10.10.20.3` & endpoint `10.10.50.10` |
| **Penanggung Jawab** | Utama: **Muhammad Danish** (AD Admin) · Pendukung: **Nur Arsyika** (Responder) |

1. **Deteksi & Triase Awal:**
   - Buka detail alert `100108`/`100123` di TheHive / Wazuh Dashboard, catat **`TargetUserName`**, **`Caller Computer Name`**, dan **`IpAddress`** sumber dari Event `4625`/`4740`.
   - Pastikan akun yang terkunci bukan akun layanan (*service account*) atau Administrator domain.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Auth-BruteForce`**). Konfirmasi ke pemilik akun (atau cek endpoint `10.10.50.10`) apakah lockout dipicu kesalahan ketik pengguna atau skrip brute-force.
3. **Containment:**
   - Biarkan GPO Account Lockout tetap menahan percobaan login.
   - Jika berasal dari workstation (`10.10.50.10` / `10.10.50.20`) yang menjalankan brute-force otomatis, isolasi workstation tersebut dari VLAN 50 sementara.
4. **Eradication & Recovery:**
   - Setelah konfirmasi pengguna sah dan sumber serangan berhenti, buka kunci akun (*Unlock Account*) di Active Directory Users and Computers dan wajibkan penggantian password jika perlu.
5. **Penutupan & Evidence:**
   - Catat `Event ID 4625/4740`, workstation sumber, dan status konfirmasi user, lalu tutup Case.

---

## TH-09 — Port Scanning & Lonjakan Blokir Firewall OPNsense

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Edge OPNsense (`10.10.1.1`) / Internal OPNsense (`10.10.1.2`) / DMZ (`10.10.10.2`) |
| **MITRE ATT&CK** | `T1046` (*Network Service Discovery*) |
| **Deteksi & Level** | Wazuh Rule **`100106`** (Level 10 — Suricata `sid:1000001` SYN Scan) & **`100109`** (Level 10 — `10x` block `filterlog` dalam `60s`) |
| **Log Sumber** | Suricata `eve.json` & OPNsense `filterlog` syslog (`UDP 514`) |
| **Penanggung Jawab** | Utama: **Muhammad Danish** (Network) · Pendukung: **Afry Zacky** (Suricata), **Nur Arsyika** (Responder) |

1. **Deteksi & Triase Awal:**
   - Cek `srcip`, `dest_ip`, dan rentang port tujuan pada alert `100106`/`100109`.
   - Verifikasi apakah sumbernya Kali Linux (`10.10.60.2`) dalam jadwal pengujian resmi atau IP luar/internal tak dikenal.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Network-Lateral`**), jalankan `MISP_2_1` (dan `VirusTotal_GetReport_3_1` untuk IP eksternal).
3. **Containment:**
   - Jika tidak terjadwal / berasal dari luar: masukkan `srcip` ke alias blocklist OPNsense (`SOC_BLOCKED_IPS`).
   - Jika berasal dari Kali Linux (`10.10.60.2`) di luar izin: pastikan rule `T01` dimatikan dan rule isolasi `B01` aktif memblokir akses ke VLAN 20–50.
4. **Eradication & Recovery:**
   - Verifikasi tidak ada port non-standar terbuka pada DMZ (`10.10.10.2` hanya port `443` publik) atau kebocoran NAT port forward.
5. **Penutupan & Evidence:**
   - Lampirkan bukti `eve.json` (`sid:1000001`) atau `filterlog`, publikasikan IoC bila eksternal, dan tutup Case.

---

## TH-10 — Percobaan Penghapusan / Manipulasi Backup Restic (`--append-only`)

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | Backup Server (`10.10.30.3:8000` — VLAN 30) |
| **MITRE ATT&CK** | `T1485` (*Data Destruction*) / Impact |
| **Deteksi & Level** | Wazuh Rule **`100110`** (**Level 12 Critical** — log `append-only|DELETE` pada host `10.10.30.3`) |
| **Log Sumber** | `/var/log/restic/restic.log` & `/var/log/auth.log` pada `10.10.30.3` |
| **Penanggung Jawab** | Utama: **Alan Fabrian** (DBA) · Pendukung: **Muhammad Danish** (Network), **Nur Arsyika** (Responder) |

1. **Deteksi & Triase Awal (SLA ≤ 5 menit — Prioritas Tertinggi):**
   - Periksa alert `100110`: cek `srcip`, metode HTTP (`DELETE`), atau perintah `restic forget` / `prune` yang ditolak mode `--append-only`.
   - Verifikasi layanan `restic-rest-server` di `10.10.30.3` masih berjalan dengan flag `--append-only` aktif.
2. **Analisis & Enrichment:**
   - Promosikan ke Case (**`ITCorner-Backup-Integrity`**). Karena akses ke Backup Server seharusnya hanya dari `10.10.30.2` (`H01`), kemunculan permintaan `DELETE` mengindikasikan antara **kesalahan skrip** atau **kompromi kredensial pada Database Server (`10.10.30.2`)**.
3. **Containment (SLA ≤ 15 menit):**
   - Putus sementara akses SFTP/REST dari `10.10.30.2` ke `10.10.30.3` di host firewall (`UFW`) sambil mengaudit `10.10.30.2` (`/var/log/auth.log`, cron job, bash history).
   - Pastikan akun backup pada `10.10.30.3` tidak memiliki shell interaktif atau izin menghapus file langsung di repositori Restic.
4. **Eradication & Recovery:**
   - Rotasi password/repository key & kredensial REST Server Restic (dan SSH key bila memakai SFTP).
   - Jalankan `restic snapshots` dan `restic check` di `10.10.30.3` untuk memverifikasi keutuhan seluruh snapshot cadangan sebelum membuka kembali jadwal backup otomatis.
5. **Penutupan & Evidence:**
   - Lampirkan output `restic check` dan audit log `10.10.30.2`/`10.10.30.3` pada Case TheHive, tutup Case, dan susun Post-Incident Report wajib (`P1`).

---

## TH-11 — Intrusi Shell, Eksekusi Perintah & Unduhan Malware pada Honeypot Cowrie

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | VM 13 Honeypot Sensor (`10.10.10.3:22` SSH & `:23` Telnet — VLAN 10 DMZ, container `itcorner_cowrie`) |
| **MITRE ATT&CK** | `T1110.001` (Brute Force), `T1078` (Valid Accounts Decoy), `T1059.004` (Unix Shell), `T1105` (Ingress Tool Transfer) |
| **Deteksi & Level** | Wazuh Rule **`100111`** (Lvl 10 — `cowrie.login.failed`), **`100112`** (Lvl 12 — `cowrie.login.success`), **`100113`** (Lvl 12 — `cowrie.command.input`), **`100114`** (**Lvl 13** — `cowrie.session.file_download`) |
| **Log Sumber** | `/opt/itcorner-honeypot/logs/cowrie/cowrie.json` & rekaman TTY `/cowrie/cowrie-git/var/lib/cowrie/tty/` (Agent `honeypot-sensor`) |
| **Penanggung Jawab** | Utama: **Nur Arsyika** (Responder) · Pendukung: **Muhammad Danish** (Network/Honeypot), **Afry Zacky** (Docker/Suricata) |

1. **Deteksi & Triase Awal (SLA ≤ 5 menit untuk Rule `100112`–`100114`):**
   - Ambil `src_ip`, `session`, username/password umpan, dan daftar perintah (`input`) dari alert Wazuh / TheHive.
   - Akses VM Honeypot melalui Jump Host Management (`10.10.20.2` → SSH port `22222`) untuk memeriksa sesi TTY Cowrie:
     ```bash
     sudo docker exec -it itcorner_cowrie /cowrie/cowrie-env/bin/python -c \
       "import os; print('\n'.join(sorted(os.listdir('/cowrie/cowrie-git/var/lib/cowrie/tty'))))"
     sudo docker exec -it itcorner_cowrie /cowrie/cowrie-env/bin/python -m cowrie.scripts.playlog \
       /cowrie/cowrie-git/var/lib/cowrie/tty/<NAMA_FILE_TTY>
     ```
2. **Analisis & Enrichment (Cortex & MISP):**
   - Promosikan alert ke Case menggunakan template **`ITCorner-Honeypot-Deception`**.
   - Jalankan **`MISP_2_1`** pada observable `src_ip` (plus **`VirusTotal_GetReport_3_1`** jika IP publik).
   - Jika terpicu Rule **`100114`** (`cowrie.session.file_download`), ambil hash SHA-256 file tangkapan di direktori unduhan Cowrie (tanpa mengeksekusinya!) lalu scan di **`VirusTotal_GetReport_3_1`** dan **`MISP_2_1`**.
   - Periksa apakah `src_ip` berasal dari internal/DMZ (mis. `10.10.10.2`) yang menandakan indikasi *lateral movement*.
3. **Containment & Verifikasi Anti-Pivoting:**
   - Pastikan isolasi *anti-pivoting* bertahan penuh (tidak ada trafik keluar selain Wazuh `10.10.40.2:1514-1515` & NTP `123/udp`, dan tidak ada DNS keluar):
     ```bash
     sudo journalctl -k --since "30 minutes ago" | grep -E "HP-DOCKER-EGRESS-DROP|HP-OUTPUT-DROP"
     ```
   - Periksa Suricata **`SID 1000006`** untuk memastikan tidak ada packet egress anomali dari `10.10.10.3`.
   - Blokir `src_ip` penyerang pada **Edge/Internal OPNsense** (`SOC_BLOCKED_IPS`) agar tidak dapat bergerak menuju aset produksi (`10.10.10.2` / internal).
4. **Eradication & Recovery:**
   - Jika `src_ip` adalah host internal/DMZ (bukan Kali `10.10.60.2` dalam jadwal uji `HP01`), segera jalankan investigasi kompromi pada host sumber tersebut.
   - Restart container `itcorner_cowrie` dari image bersih bila diperlukan setelah bukti TTY dan payload diamankan (`docker compose -f /opt/itcorner-honeypot/docker-compose.yml restart cowrie`).
5. **Penutupan & Evidence:**
   - Simpan potongan `cowrie.json`, output `playlog`, dan hash SHA-256 malware di tab Attachments Case TheHive, publikasikan IoC ke MISP (`ITCorner-SOC`), dan tutup Case.

---

## TH-12 — Probe Multi-Layanan OpenCanary & Deteksi Upaya Pivoting Honeypot

| Field | Nilai |
| :--- | :--- |
| **Target Aset & IP** | VM 13 Honeypot Sensor (`10.10.10.3` — port decoy `21, 80, 3306, 3389, 5432, 8080`, container `itcorner_opencanary`) |
| **MITRE ATT&CK** | `T1190` (HTTP), `T1110` (FTP), `T1046` (MySQL/PostgreSQL Discovery & Port Scan), `T1021.001` (RDP/Proxy) |
| **Deteksi & Level** | Wazuh Rule **`100115`** (Lvl 10 HTTP), **`100116`** (Lvl 10 FTP), **`100117`** (Lvl 12 DB Probe), **`100118`** (Lvl 10 RDP/Proxy) & Suricata **`SID 1000005`** / **`1000006`** |
| **Log Sumber** | `/opt/itcorner-honeypot/logs/opencanary/opencanary.log`, Suricata `eve.json`, log kernel `iptables` (`[HP-DOCKER-EGRESS-DROP]`) |
| **Penanggung Jawab** | Utama: **Nur Arsyika** (Responder) · Pendukung: **Muhammad Danish** (Network), **Afry Zacky** (Suricata/Docker) |

1. **Deteksi & Triase Awal:**
   - Cek detail alert `100115`–`100118` untuk mengidentifikasi layanan umpan yang disentuh (`logtype` `3000/3001` HTTP, `2000/2001` FTP, `8001/9003/18001/18002` MySQL/PostgreSQL, `14001/7001` RDP/Proxy) dan alamat **`src_host`** penyerang.
   - Verifikasi raw log JSON pada `10.10.10.3`:
     ```bash
     sudo tail -n 30 /opt/itcorner-honeypot/logs/opencanary/opencanary.log
     ```
2. **Analisis & Enrichment:**
   - Promosikan alert ke Case (**`ITCorner-Honeypot-Deception`**).
   - Jalankan **`MISP_2_1`** pada observable `src_host` (dan **`VirusTotal_GetReport_3_1`** jika IP eksternal).
   - Nilai konteks sumber: karena OpenCanary memiliki *false positive* mendekati nol (tidak ada trafik produksi yang sah menuju `10.10.10.3`), setiap koneksi dari luar jadwal uji `HP01` Kali (`10.10.60.2`) dianggap sinyal recon/lateral movement prioritas tinggi.
3. **Containment:**
   - Blokir `src_host` pada OPNsense (`SOC_BLOCKED_IPS`) agar penyerang yang baru saja memindai honeypot tidak sempat menyentuh Web Server produksi (`10.10.10.2`).
   - Jika terpicu Suricata **`SID 1000006`** (egress tidak sah dari `10.10.10.3`) atau log `[HP-DOCKER-EGRESS-DROP]`, segera matikan container honeypot sementara (`docker compose -f /opt/itcorner-honeypot/docker-compose.yml stop`) dan audit aturan `HP04` + `itcorner-honeypot-iptables.service`.
4. **Eradication & Recovery:**
   - Jika `src_host` berasal dari VM internal (VLAN 10/20/30/50), audit VM pengirim untuk memastikan tidak ada skrip scanner/malware.
   - Pastikan SSH manajemen host (`22222`) tetap hanya dapat diakses dari `10.10.20.2` (`HP02`).
5. **Penutupan & Evidence:**
   - Lampirkan cuplikan `opencanary.log`, Suricata `SID 1000005/1000006`, dan hasil `MISP_2_1` ke Case TheHive, publikasikan IoC ke MISP, lalu tutup Case.
