# Spesifikasi Case Templates TheHive 5 (`ITCorner-SOC`)

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Lokasi di TheHive 5 (`http://10.10.40.3:9000`):** Login sebagai `analyst@itcorner.id` (`org-admin`) → **Entities Management → Case Templates → `+ Add Case Template`**

---

## Cara Penggunaan Cepat
1. Buat 5 Case Template berikut di **TheHive 5 → Entities Management → Case Templates**.
2. Saat alert baru masuk dari Wazuh (`custom-w2thive`), klik **Create case from alert** → pilih tab **From template** → pilih salah satu template di bawah sesuai kategori skenario (`TH-01` s.d. `TH-10`).
3. Daftar **Tasks** NIST SP 800-61 otomatis terbuat di dalam Case.

---

## Template 1 — `ITCorner-Web-Attack`

- **Skenario Terkait:** `TH-01` (SQLi), `TH-02` (XSS), `TH-04` (Malicious File Upload / Web Shell)
- **Name / Display Name:** `ITCorner-Web-Attack`
- **Title Prefix:** `[WEB-SEC]`
- **Severity Default:** `High` *(naikkan ke `Critical` untuk `TH-04` Web Shell)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `itcorner-web`, `dmz`, `waf`, `owasp`
- **Summary Template:**
  ```markdown
  ### Ringkasan Investigasi Serangan Aplikasi Web
  - **Target:** Web/App Server DMZ (`10.10.10.2`)
  - **Rule Wazuh / ModSecurity:** `<Rule ID / CRS ID>`
  - **Status Blokir WAF (`HTTP 403`):** `<Ya / Tidak>`
  - **Hasil Enrichment Cortex (`MISP_2_1` / `VirusTotal`):** `<Ringkasan>`
  - **Tindakan Containment & Recovery:** `<Blokir IP OPNsense / Karantina Upload / Rollback Docker>`
  ```
- **Tasks (5 Langkah):**
  1. `Detection & Triage` — Periksa log `modsec_audit.log` / `access.log` / FIM `uploads/` di `10.10.10.2` dan pastikan apakah request ditahan (`HTTP 403`) atau lolos.
  2. `Cortex & MISP Enrichment` — Jalankan `MISP_2_1` pada `srcip` (serta `VirusTotal_GetReport_3_1` untuk IP publik atau hash file `TH-04`).
  3. `Containment` — Tambahkan IP penyerang ke alias blocklist OPNsense (atau karantina file berbahaya & nonaktifkan akun pengunggah untuk `TH-04`).
  4. `Eradication & Recovery` — Bersihkan artefak berbahaya, verifikasi *parameterized query* / `html.escape` / validasi *magic bytes*, atau rollback via `itcorner-app:rollback`, lalu cek `https://10.10.10.2/health`.
  5. `Post-Incident & Closure` — Lampirkan bukti log di tab Attachments, ekspor IoC ke MISP, dan tutup Case (`ResolutionStatus` + `ImpactStatus` + `Summary`).

---

## Template 2 — `ITCorner-Auth-BruteForce`

- **Skenario Terkait:** `TH-03` (Web Login Brute-Force), `TH-05` (SSH Brute-Force DMZ), `TH-07` (Unauthorized `/admin`), `TH-08` (Active Directory Brute-Force / Lockout)
- **Name / Display Name:** `ITCorner-Auth-BruteForce`
- **Title Prefix:** `[AUTH-BF]`
- **Severity Default:** `High` *(naikkan ke `Critical` untuk `TH-05` SSH Brute-Force DMZ)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `authentication`, `brute-force`, `access-control`
- **Summary Template:**
  ```markdown
  ### Ringkasan Investigasi Serangan Autentikasi / Akses
  - **Target Host / Endpoint:** `<10.10.10.2 (/login | /admin | :22) atau 10.10.20.3 (AD DS)>`
  - **Akun Target:** `<Username / Email>`
  - **Apakah Ada Login Sukses Pasca-Burst:** `<Tidak / Ya>`
  - **Tindakan Containment:** `<Lockout / Blokir IP OPNsense / Nonaktifkan Akun>`
  ```
- **Tasks (5 Langkah):**
  1. `Detection & Triage` — Verifikasi jumlah percobaan gagal, akun target, dan pastikan tidak ada event `LOGIN SUCCESS` / SSH `Accepted` setelah burst gagal.
  2. `Cortex & MISP Enrichment` — Jalankan `MISP_2_1` pada `srcip` dan cek apakah `srcip` berasal dari client internal VLAN 50/60 atau luar.
  3. `Containment` — Blokir `srcip` pada OPNsense jika melampaui rate-limit, nonaktifkan akun terkompromi, atau biarkan GPO Account Lockout menahan serangan AD.
  4. `Eradication & Recovery` — Reset password / rotasi SSH key yang terdampak, verifikasi `PasswordAuthentication no` & RBAC `/admin`, dan unlock akun AD setelah konfirmasi pengguna sah.
  5. `Post-Incident & Closure` — Simpan bukti `auth.log` / Event ID `4625`/`4740`, cek potensi False Positive (`100104`), dan tutup Case.

---

## Template 3 — `ITCorner-Network-Lateral`

- **Skenario Terkait:** `TH-06` (Unauthorized Direct DB Access `5432`), `TH-09` (Port Scan & OPNsense Block Spike)
- **Name / Display Name:** `ITCorner-Network-Lateral`
- **Title Prefix:** `[NET-SOC]`
- **Severity Default:** `High` *(naikkan ke `Critical` untuk `TH-06` Direct DB Access)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `network`, `suricata-ips`, `opnsense`, `lateral-movement`
- **Summary Template:**
  ```markdown
  ### Ringkasan Investigasi Anomali Jaringan / Lateral Movement
  - **Sensor Sumber:** `<Suricata EVE / OPNsense filterlog>`
  - **SID / Rule:** `<sid:1000001 | sid:1000003 | Rule 100109>`
  - **Aksi Firewall / IPS:** `<Inline Drop / Block>`
  - **Status Isolasi Segmen:** `<Terkonfirmasi Terblokir>`
  ```
- **Tasks (5 Langkah):**
  1. `Detection & Triage` — Periksa `eve.json` Suricata dan `filterlog` OPNsense untuk memastikan `srcip`, port tujuan, dan status aksi (`drop` / `block`).
  2. `Cortex & MISP Enrichment` — Jalankan `MISP_2_1` (dan `VirusTotal_GetReport_3_1` untuk IP publik) serta identifikasi pemilik host jika `srcip` internal.
  3. `Containment` — Masukkan IP penyerang ke alias blocklist OPNsense, matikan rule terjadwal `T01` jika dari `10.10.60.2`, atau isolasi host internal yang melakukan akses ilegal ke `10.10.30.2:5432`.
  4. `Eradication & Recovery` — Verifikasi ulang firewall matrix (`B01`, `B02`, `D01`) serta whitelist tunggal `10.10.10.2/32` pada `pg_hba.conf` PostgreSQL.
  5. `Post-Incident & Closure` — Lampirkan cuplikan `eve.json` / `filterlog`, ekspor IoC berbahaya ke MISP, dan tutup Case.

---

## Template 4 — `ITCorner-Backup-Integrity`

- **Skenario Terkait:** `TH-10` (Percobaan Penghapusan / Manipulasi Snapshot Backup Restic)
- **Name / Display Name:** `ITCorner-Backup-Integrity`
- **Title Prefix:** `[BACKUP-CRIT]`
- **Severity Default:** `Critical`
- **TLP / PAP:** `TLP:RED` / `PAP:AMBER`
- **Tags:** `backup`, `restic`, `append-only`, `T1485`
- **Summary Template:**
  ```markdown
  ### Ringkasan Investigasi Integritas Backup Server
  - **Target:** Backup Server (`10.10.30.3:8000`)
  - **Status Penolakan `--append-only`:** `<Ditolak / HTTP 403>`
  - **Hasil Audit Host Sumber (`10.10.30.2`):** `<Temuan>`
  - **Status `restic check`:** `<Utuh / Bersih>`
  ```
- **Tasks (5 Langkah):**
  1. `Detection & Triage` — Periksa `/var/log/restic/restic.log` dan `/var/log/auth.log` pada `10.10.30.3` untuk mengidentifikasi metode `DELETE` / perintah `forget`/`prune` yang ditolak.
  2. `Host Audit & Enrichment` — Audit host sumber (`10.10.30.2` Database Server) terhadap skrip cron, proses mencurigakan, atau penyalahgunaan kredensial REST/SFTP.
  3. `Containment` — Putus sementara akses koneksi backup di UFW `10.10.30.3` dan pastikan mode `--append-only` serta larangan shell interaktif tetap aktif.
  4. `Eradication & Recovery` — Rotasi kredensial repository Restic & SSH key, kemudian jalankan `restic snapshots` dan `restic check` untuk memastikan keutuhan seluruh snapshot.
  5. `Post-Incident & Closure` — Lampirkan hasil `restic check`, tutup Case, dan susun Post-Incident Report P1.

---

## Template 5 — `ITCorner-Honeypot-Deception`

- **Skenario Terkait:** `TH-11` (Cowrie SSH/Telnet Shell & Malware Download `100111`–`100114`), `TH-12` (OpenCanary Multi-Service Probe & Anti-Pivoting `100115`–`100118`, Suricata `1000005`/`1000006`)
- **Name / Display Name:** `ITCorner-Honeypot-Deception`
- **Title Prefix:** `[HONEYPOT]`
- **Severity Default:** `Critical` *(untuk `100112`–`100114` & `100117`; sesuaikan ke `High` untuk probe awal `100111`, `100115`, `100116`, `100118`)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `honeypot`, `deception`, `cowrie`, `opencanary`, `dmz`
- **Summary Template:**
  ```markdown
  ### Ringkasan Investigasi Deception Sensor (VM 13 Honeypot)
  - **Target Sensor:** VM 13 (`10.10.10.3` — `itcorner_cowrie` / `itcorner_opencanary`)
  - **Rule Wazuh / Suricata:** `<100111..100118 / SID 1000005..1000006>`
  - **Sumber Penyerang (`src_ip` / `src_host`):** `<IP Penyerang>`
  - **Temuan TTY Replay / Payload Download:** `<Ada / Tidak — SHA256>`
  - **Verifikasi Anti-Pivoting (`HP04` & `DOCKER-USER`):** `<Terkonfirmasi Aman / Ada Drop>`
  ```
- **Tasks (5 Langkah):**
  1. `TTY Replay & Log Forensics` — Periksa `cowrie.json` / `opencanary.log` di `10.10.10.3` (via Jump Host `10.10.20.2:22222`), putar ulang sesi TTY dengan `python -m cowrie.scripts.playlog`, dan hitung `sha256sum` file unduhan jika ada.
  2. `Cortex & MISP Enrichment` — Jalankan `MISP_2_1` pada `src_ip`/`src_host` (serta `VirusTotal_GetReport_3_1` untuk IP publik atau hash file tangkapan Rule `100114`).
  3. `Anti-Pivoting Check (HP04 / DOCKER-USER)` — Verifikasi log kernel `[HP-DOCKER-EGRESS-DROP]` dan Suricata `SID 1000006` guna memastikan tidak ada koneksi keluar ilegal dari `10.10.10.3` (termasuk tanpa DNS keluar).
  4. `Containment OPNsense` — Masukkan IP penyerang ke alias `SOC_BLOCKED_IPS` di OPNsense agar tidak menjangkau aset produksi (`10.10.10.2` / internal), atau audit host sumber jika berasal dari segmen internal.
  5. `IoC Sharing & Closure` — Lampirkan bukti JSON/TTY/hash di tab Attachments, publikasikan IoC ke MISP (`ITCorner-SOC`), dan tutup Case.
