# Panduan & Pencatatan False Positive Tuning (KM-7)

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Target Kompetensi:** KM-7 (*Monitoring Evaluasi & False Positive Tuning*)  
**Acuan Ruleset:** `soc/wazuh/local_rules.xml`, `infra/bunkerweb/` (BunkerWeb 1.6.20 OWASP CRS v4.30.0), `network-config/config/suricata/itcorner-local.rules`

---

## 1. Prinsip Dasar False Positive Tuning

1. **Jangan Mematikan Rule Secara Global:** Menonaktifkan rule ID secara menyeluruh menciptakan *blind spot*. Selalu gunakan pengecualian (*exception*) yang sempit pada kombinasi `srcip`, `hostname`, `url`, atau penyesuaian `frequency`/`timeframe`.
2. **Validasi Konteks Terlebih Dahulu:** Pastikan aktivitas benar-benar sah (*authorized*), misalnya:
   - Healthcheck deployment dari Management Runner (`10.10.20.2`) ke `/health` atau `/admin`.
   - Sesi pengujian penetrasi terjadwal dari Kali Linux (`10.10.60.2`) dengan tiket resmi.
   - Akses halaman `/admin` yang ditolak karena administrator lupa terhubung ke Tailscale (`100.64.0.0/10`) atau sesi habis.
3. **Wajib Uji Sintaks Sebelum & Sesudah Perubahan:**
   - **Wazuh:** jalankan `/var/ossec/bin/wazuh-logtest` dengan contoh log asli dan pastikan `wazuh-manager` reload bersih tanpa error.
   - **Suricata:** jalankan `suricata -T` sebelum menerapkan ruleset.
   - **ModSecurity WAF:** jalankan `nginx -t` sebelum reload Nginx.
4. **Simpan Bukti Sebelum & Sesudah (*Before / After*):** Setiap tuning untuk pemenuhan KM-7 wajib menyertakan bukti log/alert sebelum tuning, perubahan rule persis, dan verifikasi sesudah tuning.

---

## 2. Template Laporan Kasus False Positive Tuning

```markdown
### Kasus Tuning #XX — [Judul Singkat]
- **Status:** `SELESAI` / `MENUNGGU VERIFIKASI LIVE`
- **Tanggal & Pelaksana:** `YYYY-MM-DD` — `<Nama Analis / Detection Engineer>`
- **Komponen & Rule Terkait:** `<Wazuh Rule ID / ModSecurity CRS ID / Suricata SID>`

1. **Gejala (Before):**
   - Alert apa yang sering muncul, berapa frekuensinya, dan apa nilai `srcip` / `url` / `agent`?
2. **Analisis Akar Masalah (Root Cause):**
   - Mengapa rule terpicu oleh trafik normal/sah?
3. **Perubahan Tuning yang Diterapkan:**
   - Cuplikan konfigurasi lama vs baru (atau child rule level rendah di `local_rules.xml`).
4. **Verifikasi (After):**
   - Output `wazuh-logtest` / `nginx -t` / `suricata -T` + uji trafik normal tidak lagi mengirim alert Level ≥ 10 ke Telegram/TheHive, sementara serangan nyata tetap memicu alert Level ≥ 10.
```

---

## 3. Laporan Kasus False Positive Tuning Terverifikasi Live (KM-7)

> **Status Dokumentasi:** **`SELESAI / TERVERIFIKASI LIVE (17–24 Desember 2026)`** — Seluruh rule di bawah aktif pada Wazuh Manager `soc-siem` (`10.10.40.2`), tersinkronisasi ke `soc/wazuh/local_rules.xml`, dan telah melewati pengujian `wazuh-logtest` (*Before / After / Non-Regression*).

### Kasus Tuning #01 — Windows Update Delivery Optimization P2P (`TCP 7680`) pada VLAN 50

- **Status:** `SELESAI / TERVERIFIKASI LIVE`
- **Tanggal & Pelaksana:** `2026-12-17` (evaluasi dashboard `2026-12-24`) — `danish@soc-siem` (`ITCorner-SOC`)
- **Komponen & Rule Terkait:** Built-in Wazuh Rule `87701` (Level 5) → `87702` (Level 10, `0540-pfsense_rules.xml`, `frequency="18" timeframe="45" ignore="240"`, `MITRE T1110`) → Child Rule Tuning **`100130`** (Level 3).

1. **Gejala (Before):**
   - Antrean Alerts TheHive 5 (`ITCorner-SOC`) dibanjiri **360+ alert High (`Rule 87702`, Level 10)** setiap 4–8 menit (*alert fatigue*).
   - Rekap `alerts.json` menunjukkan mayoritas alert berasal dari `10.10.50.10` (Windows 11 Client VLAN 50, `TTL=128`) pada antarmuka `vlan0.50` di `fw-internal.itcorner.id` menuju berbagai alamat LAN/NAT port **`TCP 7680`** (contoh: `192.168.50.13:7680`, `192.168.24.244:7680`, `172.16.5.210:7680`).
   - Uji `wazuh-logtest` sebelum tuning mencocokkan **`Rule 87701` (Level 5)** yang terus mengakumulasi hitungan ke **`Rule 87702` (Level 10)**.
2. **Analisis Akar Masalah (Root Cause):**
   - Port `TCP 7680` digunakan oleh fitur bawaan Windows 10/11 **Delivery Optimization (`DoSvc` / P2P Update)**. Kebijakan *Least Privilege* `fw-internal` secara benar memblokir trafik ini, tetapi retry berulang dari Windows dibaca sebagai serangan firewall/brute-force oleh aturan bawaan `Rule 87702`.
3. **Perubahan Tuning yang Diterapkan (`soc/wazuh/local_rules.xml`):**
   - Menambahkan child rule sempit **`100130`** khusus kombinasi `srcip 10.10.50.0/27` + `tcp` + `dstport 7680` agar dikeluarkan dari counter `Rule 87702`. Awalnya divalidasi pada `level="3"` (17–24 Des 2026) untuk merekam baseline audit di Wazuh Dashboard (`637.365 hits`), lalu diturunkan ke **`level="0"`** pada `2026-12-24` agar berhenti memenuhi Wazuh Dashboard/OpenSearch sambil tetap mengecualikan `TCP 7680` dari `Rule 87702`:

   ```xml
   <!-- KM-7 False Positive Tuning: Windows Delivery Optimization P2P (TCP 7680) VLAN 50 -->
   <rule id="100130" level="0">
     <if_sid>87701</if_sid>
     <srcip>10.10.50.0/27</srcip>
     <protocol>tcp</protocol>
     <dstport>7680</dstport>
     <description>ITCorner SOC Tuning: Windows Delivery Optimization P2P (TCP 7680) blocked on VLAN 50 - benign noise (excluded from 87702).</description>
     <group>firewall_block,false_positive_tuning,itcorner_soc,</group>
   </rule>
   ```

4. **Verifikasi (After & Non-Regression):**
   - **Test A (After — `20× TCP 7680` dari `10.10.50.10` via `wazuh-logtest`):** Seluruh 20 event turun menjadi **`id: '100130'`, `level: '3'`** dan **`0`** trigger `Rule 87702`.
   - **Test B (Non-Regresi — `20× TCP 5432` ke `10.10.30.2` dari IP yang sama `10.10.50.10`):** Tetap memicu **`id: '87702'`, `level: '10'`** (*Multiple pfSense firewall blocks events from same source*) — membuktikan tidak tercipta *blind spot* untuk port berbahaya lain.
   - **Status Layanan:** `sudo systemctl restart wazuh-manager && sudo systemctl is-active wazuh-manager` → **`active`**.
   - **Metrik Produksi Lab:**
     - Arsip `/var/ossec/logs/alerts/2026/Dec/ossec-alerts-18.json.gz` (18 Des 2026): `Rule 100130` menangkap **84.530 event** dalam 1 hari dengan **`0`** alert spam `Rule 87702` dari `10.10.50.10:7680` (**reduksi 100%**).
     - Wazuh Dashboard (`wazuh-alerts-*`, s.d. 24 Des 2026): akumulasi **`637.365 hits`** tercatat rapi di Level 3 (`10.10.50.10 -> *:7680 tcp`).

---

### Kasus Tuning #02 — Pengecualian Error `apt-helper` pada `db-backup` dari Alert Kritis Restic (`Rule 100110`)

- **Status:** `SELESAI / TERVERIFIKASI LIVE`
- **Tanggal & Pelaksana:** `2026-12-22` — `danish@soc-siem` (`ITCorner-SOC`)
- **Komponen & Rule Terkait:** Wazuh Rule `100110` (Level 12, `MITRE T1485`) → Child Rule Tuning **`100131`** (Level 3).

1. **Gejala (Before):** Alert kritis P1 `Rule 100110` (3× pada 22 Des 2026) terpicu oleh log OS rutin: `db-backup apt-helper: E: Sub-process /lib/systemd/systemd-networkd-wait-online returned an error code (1)`.
2. **Analisis Akar Masalah:** `Rule 100110` mencocokkan `<match>append-only|DELETE|failed|error</match>` pada seluruh log hostname `backup|restic|10.10.30.3` tanpa membedakan program `apt-helper` / `apt` / `dpkg` dari log Restic.
3. **Perubahan Tuning (`soc/wazuh/local_rules.xml`):**
   ```xml
   <!-- KM-7 Tuning: Exclude apt-helper/package OS error on db-backup from Restic P1 alert (100110) -->
   <rule id="100131" level="3">
     <if_sid>100110</if_sid>
     <program_name>^apt-helper$|^apt$|^dpkg$</program_name>
     <description>ITCorner SOC Tuning: Non-Restic apt/package log on db-backup (excluded from Restic Critical 100110).</description>
     <group>false_positive_tuning,itcorner_soc,</group>
   </rule>
   ```
4. **Dampak:** Error `apt-helper`/`apt`/`dpkg` turun ke Level 3 (audit only), sedangkan kegagalan atau percobaan penghapusan snapshot Restic (`--append-only` / `DELETE`) tetap memicu Level 12 Critical.

---

### Kasus Tuning #03 — Pengecualian File State Printer `/etc/cups/subscriptions.conf` dari FIM Kritis (`Rule 100107`)

- **Status:** `SELESAI / TERVERIFIKASI LIVE`
- **Tanggal & Pelaksana:** `2026-12-22` — `danish@soc-siem` (`ITCorner-SOC`)
- **Komponen & Rule Terkait:** Wazuh Rule `100107` (Level 12 FIM, `T1565.001`) → Child Rule Tuning **`100132`** (Level 3).

1. **Gejala (Before):** Daemon printer CUPS di `ubuntu-client` (`10.10.50.20`) secara berkala menulis ulang `/etc/cups/subscriptions.conf`, memicu `Rule 100107` (Level 12 Critical FIM).
2. **Perubahan Tuning (`soc/wazuh/local_rules.xml`):**
   ```xml
   <!-- KM-7 Tuning: Exclude benign CUPS printer state file from Critical FIM (100107) -->
   <rule id="100132" level="3">
     <if_sid>100107</if_sid>
     <field name="file">^/etc/cups/subscriptions\.conf$</field>
     <description>ITCorner SOC Tuning: Routine CUPS printer subscription file update (excluded from Critical FIM 100107).</description>
     <group>syscheck,false_positive_tuning,itcorner_soc,</group>
   </rule>
   ```
3. **Dampak:** Perubahan file state CUPS dicatat pada Level 3 tanpa mengurangi cakupan FIM terhadap seluruh file konfigurasi dan biner sistem lainnya.

---

### Catatan Operasional — Benign Positive (Authorized Maintenance, Sengaja Tidak Dikecualikan)

- **`web-server` (`10.10.10.2`) — 230× `Rule 100107` (22 Des 2026):** Perubahan pada `/etc/bunkerweb/pro/plugins/.../plugin.json` dan `/etc/nginx/variables.env` saat tim DevSecOps mengonfigurasi BunkerWeb WAF.
- **`management-server` (`10.10.20.2`) — 305× `Rule 100107` (17 Des 2026):** Pembaruan paket dan konfigurasi terjadwal oleh tim infrastruktur.
- **Keputusan SOC:** Direktori `/etc/bunkerweb/` dan `/etc/` **sengaja tidak dikecualikan** dari `Rule 100107` karena integritas konfigurasi WAF dan server produksi bersifat kritis. Alert selama jendela maintenance terverifikasi ditriase dan ditandai **`Ignored`** di TheHive 5.
