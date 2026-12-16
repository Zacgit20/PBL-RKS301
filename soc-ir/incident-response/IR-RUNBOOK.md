# Master Incident Response Runbook — ITCorner.id (Well-Architected SOC 1)

**Proyek:** PBL-RKS301 — ITCorner.id: Secure E-Commerce IT Shop  
**Versi Dokumen:** 1.1 (Desember 2026 — Baseline RPP Rev.4 / 13 VM + Ekstensi Honeypot Network Defender)  
**Acuan Standar:** NIST SP 800-61 Rev.2 (*Computer Security Incident Handling Guide*)  
**Target Kompetensi:** KM-6 (*Incident Response Runbook & Recovery*) & KM-7 (*SOC Operations & Tuning*)

---

## 1. Tujuan & Ruang Lingkup

Runbook ini menjadi pedoman operasional baku tim SOC **ITCorner.id** dalam mendeteksi, menganalisis, mengisolasi (*contain*), membasmi (*eradicate*), memulihkan (*recover*), dan mendokumentasikan insiden keamanan siber pada arsitektur **13 Virtual Machine** (*Dual-Plane*, *Defense-in-Depth*, dan *Deception Layer*).

### Klasifikasi Kekritisan Aset (13 VM — RPP Rev.4)

| Tier Kekritisan | VM / Layanan | IP Address & VLAN | Dampak Jika Terganggu |
| :--- | :--- | :--- | :--- |
| **Tier-0 (Infrastruktur & Kontrol Kritis)** | Edge OPNsense (`fw-edge`) | `10.10.1.1` (Transit / WAN) | Putusnya konektivitas publik, NAT, Tailscale, dan proteksi perimeter |
| **Tier-0** | Internal OPNsense (`fw-internal`) | `10.10.1.2` (Transit / VLAN 20–60) | Putusnya isolasi antar-VLAN dan routing internal |
| **Tier-0** | Database Server (PostgreSQL 15) | `10.10.30.2` (VLAN 30) | Hilangnya atau rusaknya integritas data transaksi, user, dan stok |
| **Tier-0** | Backup Server (Restic `--append-only`) | `10.10.30.3` (VLAN 30) | Kegagalan pemulihan bencana (*Disaster Recovery*) |
| **Tier-0** | Windows Server 2025 (AD DS / DNS) | `10.10.20.3` (VLAN 20) | Gangguan autentikasi domain & resolusi DNS internal |
| **Tier-1 (Layanan Publik & Deteksi SOC)** | Web/App Server (Nginx + ModSecurity + Flask) | `10.10.10.2` (VLAN 10 DMZ) | Downtime e-commerce, kebocoran sesi/aplikasi, atau bypass WAF |
| **Tier-1** | Wazuh SIEM (`4.9.2`) | `10.10.40.2` (VLAN 40) | Hilangnya visibilitas log terpusat dan alerting real-time |
| **Tier-1** | SOC-IR Stack (TheHive `5.4.11-1`, Cortex `3.1.1-1`, MISP `3.0.0`) | `10.10.40.3` (VLAN 40) | Terhentinya triage kasus, enrichment IoC, dan pencatatan insiden |
| **Tier-1** | Management + GitHub Runner | `10.10.20.2` (VLAN 20) | Risiko penyalahgunaan akses SSH/deployment ke produksi |
| **Tier-1 (Deception Sensor)** | **VM 13 — Honeypot Sensor** (`honeypot-server`: Cowrie + OpenCanary) | `10.10.10.3` (VLAN 10 DMZ) | Terisolasi *anti-pivoting* (`HP01–HP04`, `iptables OUTPUT/DOCKER-USER DROP`, tanpa DNS keluar); risiko utama hanya jika terjadi percobaan egress/pivoting ke VLAN internal |
| **Tier-2 (Endpoint & Uji Keamanan)** | Windows 11 Enterprise & Ubuntu Client | `10.10.50.10`, `10.10.50.20` (VLAN 50) | Potensi kompromi workstation internal / pergerakan lateral |
| **Tier-2** | Kali Linux (Security Testing) | `10.10.60.2` (VLAN 60) | Sumber simulasi serangan terkontrol (wajib terisolasi rule `B01`) |

---

## 2. Struktur Tim, Peran SOC & Matriks RACI

| Anggota Tim (NIM) | Peran Utama SOC | Tanggung Jawab dalam Siklus Incident Response |
| :--- | :--- | :--- |
| **Muhammad Danish** (`4332511020`) | **SOC Lead & Network Engineer** | Pengendali keputusan eskalasi, pemblokiran IP/segmen pada OPNsense (`10.10.1.1`/`10.10.1.2`), koordinasi Tailscale & Windows AD DS (`10.10.20.3`). |
| **Afry Zacky Ardiansyahri** (`4332511019`) | **Detection Engineer & DevSecOps** | Investigasi log Nginx/ModSecurity WAF & Suricata IPS, tuning ruleset, dan eksekusi rollback container Docker Web DMZ via `itcorner-id/scripts/deploy.sh`. |
| **Nur Arsyika Juana** (`4332511023`) | **SIEM Admin & Incident Responder** | Pemantauan alert Wazuh SIEM (`10.10.40.2`) & Telegram, triage di TheHive (`10.10.40.3`), enrichment Cortex & MISP, penyusunan Post-Incident Report. |
| **Alan Fabrian** (`4332501011`) | **Data Security & Recovery Specialist (DBA)** | Investigasi log PostgreSQL (`10.10.30.2`), audit integritas tabel, pengamanan `pg_hba.conf`, serta eksekusi *restore* snapshot Restic dari Backup Server (`10.10.30.3`). |
| **Laila Rezky** (`4332511025`) | **AppSec Auditor & Tier-1 Triage** | Triase awal alert aplikasi Flask (`10.10.10.2`), audit input/upload/RBAC, perbaikan celah kode aplikasi, dan verifikasi fungsional pasca-pemulihan. |

### Matriks RACI per Fase NIST SP 800-61

| Aktivitas IR | SOC Lead (Danish) | Detection / DevSecOps (Zacky) | Incident Responder (Arsyika) | DBA (Alan) | AppSec / Tier-1 (Laila) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Kesiapan Sensor, Wazuh, TheHive/Cortex/MISP | A | C | R | C | I |
| Triase Alert (Telegram / Wazuh / TheHive) | I | C | R | I | R |
| Enrichment IoC (Cortex & MISP) & Buat Case | I | I | A / R | I | C |
| Containment Jaringan (Blokir IP OPNsense) | A / R | C | C | I | I |
| Containment Aplikasi / Rollback Container | C | A / R | I | I | R |
| Audit DB & Restore Snapshot Restic | A | I | C | R | I |
| Penutupan Case, Tuning & Post-Incident Report | A | C | R | C | C |

*Keterangan: **R** = Responsible (Pelaksana), **A** = Accountable (Penanggung jawab akhir), **C** = Consulted, **I** = Informed.*

### Jalur Eskalasi Insiden
1. **Tier-1 / Automated Alerting:** Wazuh Manager (`10.10.40.2`) mendeteksi event **Level ≥ 10** → mengirim notifikasi real-time ke **Grup Telegram SOC** (`custom-telegram.py`) dan membuat Alert di **TheHive 5** (`custom-w2thive`).
2. **Tier-2 Analysis (Incident Responder):** Analis (`analyst@itcorner.id`) melakukan klaim alert di TheHive, mengecek raw log di Wazuh Dashboard, dan menjalankan analyzer Cortex (`MISP_2_1`, `VirusTotal_GetReport_3_1`).
3. **Eskalasi Kritis (`P1` / Multi-Host / Indikasi Kompromi Aktif):** Analis langsung mengeskalasi ke **SOC Lead** (Danish) dan pemilik aset terkait (Zacky untuk Web/WAF/Suricata, Alan untuk PostgreSQL/Restic, Laila untuk Flask/AppSec) agar tindakan containment dieksekusi dalam batas SLA.

---

## 3. Klasifikasi Severity & Target SLA

Pemetaan tingkat keparahan diselaraskan langsung dengan konfigurasi `custom-w2thive` pada Wazuh Manager (`10.10.40.2`):

| Prioritas | Wazuh Rule Level | TheHive Severity | Contoh Skenario (`TH-01` s.d. `TH-10`) | Target Acknowledge (MTTA) | Target Containment | Target Resolution (MTTR) |
| :--- | :---: | :---: | :--- | :---: | :---: | :---: |
| **P1 — Critical** | **Level ≥ 12** | **4 (`Critical`)** | `TH-04` Web Shell Upload (`100105`), `TH-05` SSH Brute-Force DMZ (`100103`), `TH-06` Direct DB Access (`100107`), `TH-10` Restic Delete/Append-Only (`100110`), `TH-11` Cowrie Login Success/Command/Download (`100112`, `100113`, `100114` Lvl 12–13), `TH-12` OpenCanary DB Probe (`100117` Lvl 12) | **≤ 5 menit** | **≤ 15 menit** | **≤ 2 jam** |
| **P2 — High** | **Level 10 – 11** | **3 (`High`)** | `TH-01`/`TH-02` SQLi & XSS WAF (`100101`), `TH-03` Web Login Brute-Force (`100102`), `TH-07` Admin Unauthorized (`100104`), `TH-08` AD Lockout/Brute-Force (`100108`, `100123`), `TH-09` Port Scan / OPNsense Block Spike (`100106`, `100109`), `TH-11` Cowrie Failed Login (`100111`), `TH-12` OpenCanary HTTP/FTP/RDP-Proxy (`100115`, `100116`, `100118`) | **≤ 15 menit** | **≤ 30 menit** | **≤ 4 jam** |
| **P3 — Medium** | **Level 7 – 9** | **2 (`Medium`)** | Anomali sistem tunggal, peringatan integritas non-kritis | **≤ 1 jam** | **≤ 4 jam** | **≤ 1 hari kerja** |
| **P4 — Low** | **Level < 7** | **1 (`Low`)** | Helper rules (`100120`–`100122`), event informasional / baseline | **Review harian** | — | **Sesuai jadwal tuning** |

---

## 4. Prosedur Operasional 4 Fase (NIST SP 800-61)

### Fase 1: Preparation (Kesiapan Sistem & Tim)
Pastikan seluruh komponen berikut aktif sebelum operasional maupun pengujian simulasi:
1. **Wazuh SIEM (`10.10.40.2`):**
   - Service `wazuh-manager`, `wazuh-indexer`, dan `wazuh-dashboard` status `active (running)`.
   - Ruleset kustom `/var/ossec/etc/rules/local_rules.xml` (`100101`–`100118`, `100120`–`100123`) dan Suricata (`1000001`–`1000006`) tervalidasi tanpa error.
   - Integrator `/var/ossec/integrations/custom-telegram` dan `/var/ossec/integrations/custom-w2thive` aktif untuk **Level ≥ 10**.
   - Sinkronisasi waktu NTP di seluruh 13 VM terverifikasi (`offset < 0.03s`).
2. **SOC-IR Stack (`10.10.40.3`) & Honeypot Sensor (`10.10.10.3`):**
   - Seluruh 10 container Docker SOC-IR (`thehive`, `cortex`, `cassandra`, `elasticsearch`, `misp-core`, `misp-modules`, `misp-nginx`, `db`, `redis`, `mail`) berstatus `Up (healthy)`.
   - Konektor TheHive ↔ Cortex (`http://cortex:9001`) dan TheHive ↔ MISP (`https://misp-nginx:8443`) berstatus hijau pada organisasi **`ITCorner-SOC`**.
   - Analyzer Cortex aktif: **`MISP_2_1`**, **`VirusTotal_GetReport_3_1`**, dan **`Abuse_Finder_3_0`**.
   - Wazuh Agent `soc-ir` (`10.10.40.3`) dan `honeypot-sensor` (`10.10.10.3`) aktif melapor ke `10.10.40.2:1514`.
   - Pada VM 13 Honeypot Sensor (`10.10.10.3`), container `itcorner_cowrie` (`22/23`) dan `itcorner_opencanary` (`21/80/3306/3389/5432/8080`) berstatus `Up`, SSH manajemen host di `22222/tcp` (`ssh.socket` di-mask), serta unit `itcorner-honeypot-iptables.service` aktif menjaga kebijakan *anti-pivoting*.
3. **Mekanisme Pemulihan Siap Pakai:**
   - Image rollback `itcorner-app:rollback` tersedia di Web/App Server DMZ (`10.10.10.2`) melalui `itcorner-id/scripts/deploy.sh`.
   - Snapshot terenkripsi Restic terbaru tersedia di Backup Server (`10.10.30.3`) dalam mode `--append-only`.

---

### Fase 2: Detection & Analysis (Deteksi, Triase & Enrichment)
1. **Penerimaan Alert:**
   - Analis menerima notifikasi di **Telegram SOC** atau memantau antrean **Alerts** di **TheHive 5 (`http://10.10.40.3:9000`)**.
   - Buka **Wazuh Dashboard (`https://10.10.40.2`)** untuk melihat konteks historis sebelum/sesudah event (`agent.name`, `rule.id`, `data.srcip`, `full_log`).
2. **Validasi Awal (True Positive vs False Positive):**
   - Periksa apakah sumber IP adalah host uji resmi terjadwal (`10.10.60.2` Kali Linux dengan tiket uji), host internal sah (`10.10.20.2` Runner), atau trafik anomali eksternal/tidak sah.
   - Jika **False Positive**, catat bukti dan lakukan prosedur tuning sesuai [FALSE-POSITIVE-TUNING.md](FALSE-POSITIVE-TUNING.md), lalu tutup alert sebagai `FalsePositive`.
3. **Promosi ke Case & Enrichment:**
   - Klik **Create case from alert** pada alert terkait di TheHive (gunakan Case Template yang sesuai pada [THEHIVE-CASE-TEMPLATES.md](THEHIVE-CASE-TEMPLATES.md)).
   - Tetapkan *Assignee* dan *Severity* sesuai tabel SLA di atas.
   - Pada tab **Observables**, pilih IP/URL/Hash yang diekstrak lalu klik **Run Analyzers**:
     - **`MISP_2_1`:** mengecek apakah observable sudah ada di database IoC lokal & OSINT feed MISP (`https://10.10.40.3`).
     - **`VirusTotal_GetReport_3_1`:** mengecek reputasi IP publik, domain, URL, atau hash file *(catatan: IP privat RFC 1918 seperti `10.10.x.x` tidak memiliki reputasi publik pada VirusTotal / `Abuse_Finder_3_0`)*.
   - Dokumentasikan hasil analisis pada tab **Comments** / **Tasks** di TheHive.

---

### Fase 3: Containment, Eradication & Recovery

> **Prinsip Utama:** Jangan langsung menghapus file/kontainer atau me-restart VM sebelum bukti log dan metadata forensik diamankan.

#### A. Preservasi Bukti (Sebelum Modifikasi)
- Ekspor JSON alert atau salin potongan raw log dari:
  - Wazuh Manager (`10.10.40.2`): `/var/ossec/logs/alerts/alerts.json`
  - Web/App DMZ (`10.10.10.2`): `/var/log/nginx/access.log`, `/var/log/nginx/error.log`, `/var/log/nginx/modsec_audit.log`
  - OPNsense (`10.10.1.1` / `10.10.1.2`): `/var/log/suricata/eve.json` & firewall filterlog
  - Honeypot Sensor (`10.10.10.3`): `/opt/itcorner-honeypot/logs/cowrie/cowrie.json`, `/opt/itcorner-honeypot/logs/opencanary/opencanary.log`, file sesi TTY Cowrie (`/cowrie/cowrie-git/var/lib/cowrie/tty/`), dan sampel file unduhan penyerang (jika ada)
- Unggah salinan bukti log/screenshot ke tab **Attachments** pada Case di TheHive (disimpan di `localfs` `/opt/thp/thehive/files`).

#### B. Containment (Pembendungan)
Pilih tindakan sesuai playbook skenario ([PLAYBOOKS-TH01-TH12.md](PLAYBOOKS-TH01-TH12.md)):
1. **Isolasi Jaringan di OPNsense (`10.10.1.1` / `10.10.1.2`):**
   - Tambahkan IP penyerang ke alias blocklist firewall (mis. `SOC_BLOCKED_IPS`) pada posisi rule teratas interface ingress (`WAN` / `DMZ` / `VLAN 60`) dengan opsi **Log** aktif, lalu klik **Apply**.
   - Untuk skenario pengujian `TH-09`/`TH-06` dari Kali Linux (`10.10.60.2`), nonaktifkan rule terjadwal `T01` sehingga kembali tertahan rule isolasi `B01`.
2. **Containment Aplikasi & Akun:**
   - Nonaktifkan akun pengguna/admin yang dicurigai melalui dashboard admin ITCorner.id (`/admin/users`) atau langsung di database jika darurat.
   - Untuk serangan akun AD (`10.10.20.3`), verifikasi status lockout (`Event ID 4740`) dan paksa reset kata sandi jika terindikasi kompromi.
3. **Containment Web Shell / File Berbahaya (`10.10.10.2`):**
   - Hentikan sementara container `itcorner_web` (`docker stop itcorner_web`) atau aktifkan mode maintenance Nginx sambil mengisolasi berkas berbahaya di folder `uploads/` untuk di-hash (`sha256sum`) dan diperiksa ke MISP/VirusTotal.

#### C. Eradication & Recovery
1. **Rollback Kontainer Aplikasi Web DMZ (`10.10.10.2`):**
   Jika terindikasi modifikasi kode, image, atau konfigurasi container pada Web/App Server DMZ:
   - Jalankan pemulihan ke snapshot image stabil `itcorner-app:rollback` mengacu pada prosedur di `itcorner-id/scripts/healthcheck.sh` / `itcorner-id/scripts/deploy.sh`:
     ```bash
     docker stop itcorner_web || true
     docker rm itcorner_web || true
     docker run -d --name itcorner_web \
       --restart always \
       -p 127.0.0.1:5000:5000 \
       -e FLASK_ENV=production \
       -e DB_HOST=10.10.30.2 \
       -e DB_PORT=5432 \
       -e DB_NAME=itcorner_db \
       -e DB_USER=postgres \
       -e DB_PASSWORD=<DB_PASSWORD> \
       itcorner-app:rollback
     ```
   - Verifikasi endpoint kesehatan aplikasi mengembalikan `HTTP 200 OK`:
     ```bash
     curl -k -i https://10.10.10.2/health
     ```
2. **Pemulihan Database PostgreSQL dari Restic (`10.10.30.2` ← `10.10.30.3`):**
   Jika integritas data PostgreSQL terganggu (dieksekusi oleh DBA):
   - Hentikan sementara akses tulis dari aplikasi ke PostgreSQL.
   - Daftar snapshot terenkripsi pada Restic REST Server (`http://10.10.30.3:8000` / SFTP), pilih snapshot terakhir sebelum waktu insiden, lakukan restore ke direktori staging, lalu pulihkan dump database ke PostgreSQL `itcorner_db`.
   - Verifikasi konsistensi `CHECK` constraints dan uji fungsional login/katalog/checkout oleh AppSec (`Laila`).
3. **Rotasi Kredensial:**
   - Ganti secret/API key/password yang berpotensi terekspos sebelum mengaktifkan kembali akses penuh.

---

### Fase 4: Post-Incident Activity (Penutupan, IoC Sharing & Evaluasi)
1. **Ekspor IoC ke MISP:**
   - Pada TheHive Case, publikasikan observable terkonfirmasi berbahaya ke MISP (`MISP-Local` connector) atau tambahkan Event IoC baru di MISP (`Data points → Add Event`) lengkap dengan tag `tlp:amber` / MITRE ATT&CK agar berkorelasi otomatis untuk insiden berikutnya.
2. **Penutupan Case di TheHive:**
   - Pastikan seluruh task pada Case berstatus **Completed**.
   - Klik **Close case**, isi:
     - **Resolution Status:** `TruePositive` / `FalsePositive` / `Indeterminate`
     - **Impact Status:** `NoImpact` / `WithImpact`
     - **Summary:** ringkasan insiden, hasil enrichment, tindakan containment, dan status pemulihan.
   - Catat **Time metrics** otomatis TheHive (*Detection*, *Acknowledge*, *Triage*, *Resolution*).
3. **Penyusunan Post-Incident Report (PIR):**
   - Untuk setiap insiden **P1/P2** (dan seluruh skenario uji/drill resmi), buat laporan akhir menggunakan template [POST-INCIDENT-REPORT-TEMPLATE.md](POST-INCIDENT-REPORT-TEMPLATE.md).
4. **Lessons Learned & Rule Tuning:**
   - Evaluasi apakah perlu penyesuaian aturan di ModSecurity WAF, Suricata (`itcorner-local.rules`), atau Wazuh (`local_rules.xml`), dan dokumentasikan di [FALSE-POSITIVE-TUNING.md](FALSE-POSITIVE-TUNING.md) bila terkait pengurangan noise.

---

## 5. Referensi Terkait

- Playbook detail per skenario: [PLAYBOOKS-TH01-TH12.md](PLAYBOOKS-TH01-TH12.md)
- Template & contoh laporan insiden: [POST-INCIDENT-REPORT-TEMPLATE.md](POST-INCIDENT-REPORT-TEMPLATE.md)
- Dokumentasi False Positive Tuning (KM-7): [FALSE-POSITIVE-TUNING.md](FALSE-POSITIVE-TUNING.md)
- Spesifikasi Case Templates TheHive 5: [THEHIVE-CASE-TEMPLATES.md](THEHIVE-CASE-TEMPLATES.md)
- Threat Matrix & pemetaan log 12 VM: [../../itcorner-id/tests/security/threat_matrix_soc.md](../../itcorner-id/tests/security/threat_matrix_soc.md)
- Matriks aturan firewall OPNsense: [../../network-config/docs/network/firewall-rule-matrix.md](../../network-config/docs/network/firewall-rule-matrix.md)
