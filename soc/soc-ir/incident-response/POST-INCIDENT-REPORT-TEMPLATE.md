# Post-Incident Report (PIR) — Template & Contoh Terisi

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Acuan:** [IR-RUNBOOK.md](IR-RUNBOOK.md) & [PLAYBOOKS-TH01-TH12.md](PLAYBOOKS-TH01-TH12.md)

Dokumen ini berisi:
- **Bagian A:** Template kosong baku untuk pelaporan insiden **P1/P2** dan uji simulasi (*IR Drill*).
- **Bagian B:** Contoh laporan terisi dari hasil **Simulasi / Baseline Smoke Test Case `#1` (14 Desember 2026)**.
- **Bagian C:** Rekap & Laporan **Live IR Drills Terverifikasi (Cases `#2`, `#3`, `#4` — 22–24 Desember 2026)**.

---

## Bagian A — Template Kosong Post-Incident Report

```markdown
# POST-INCIDENT REPORT — [CASE-#XX] [Judul Singkat Insiden]

## 1. Ringkasan Eksekutif (Executive Summary)
*(Jelaskan dalam 3–5 kalimat: apa yang terjadi, target aset, apakah serangan berhasil diblokir atau menimbulkan dampak, serta status akhir pemulihan.)*

## 2. Metadata Insiden
| Parameter | Keterangan |
| :--- | :--- |
| **TheHive Case ID** | `#...` (Org: `ITCorner-SOC`) |
| **Wazuh Alert ID / Rule ID** | `...` / Rule `...` (Level `...`) |
| **Skenario Threat Matrix** | `TH-XX` — `...` |
| **MITRE ATT&CK** | `TXXXX` — `...` |
| **Prioritas & Severity** | `P1/P2/P3` (`Critical / High / Medium`) |
| **TLP / PAP** | `TLP:AMBER` / `PAP:AMBER` |
| **Target Aset** | `<Nama VM>` (`<IP Address>`) |
| **Sumber Serangan (`srcip`)** | `<IP Penyerang>` |
| **Incident Responder / Lead** | `<Nama Analis>` / `<SOC Lead>` |
| **Status Akhir** | `TruePositive` / `FalsePositive` · `NoImpact` / `WithImpact` |

## 3. Kronologi Kejadian & Time Metrics (TheHive)
| Waktu (WIB) | Tahap | Aktivitas / Event Teramati |
| :--- | :--- | :--- |
| `YYYY-MM-DD HH:MM:SS` | Deteksi | ... |
| `YYYY-MM-DD HH:MM:SS` | Acknowledge / Triase | ... |
| `YYYY-MM-DD HH:MM:SS` | Enrichment (Cortex/MISP) | ... |
| `YYYY-MM-DD HH:MM:SS` | Containment & Eradication | ... |
| `YYYY-MM-DD HH:MM:SS` | Recovery & Closure | ... |

- **Detection (MTTD):** `...`
- **Acknowledge / Triage (MTTA):** `...`
- **Resolution (MTTR):** `...`

## 4. Analisis Akar Masalah & Vektor Serangan
- **Vektor Masuk:** ...
- **Mekanisme Pertahanan yang Bekerja / Gagal:** ...
- **Potongan Raw Log Terkait:**
  ```text
  <Tempel potongan log dari Wazuh / ModSecurity / Suricata / Auth log>
  ```

## 5. Indikator Kompromi (IoC) & Hasil Enrichment
| Tipe Observable | Nilai | Hasil `MISP_2_1` | Hasil `VirusTotal_GetReport_3_1` | Status IoC |
| :--- | :--- | :--- | :--- | :---: |
| `ip` | `...` | ... | ... | `Yes / No` |
| `uri_path` / `hash` | `...` | ... | ... | `Yes / No` |

## 6. Tindakan Containment, Eradication & Recovery
- **Containment:** ...
- **Eradication:** ...
- **Recovery & Verifikasi:** ...

## 7. Penilaian Dampak (Impact Assessment)
- **Ketersediaan Layanan (`/health`):** ...
- **Integritas & Kerahasiaan Data (PostgreSQL):** ...

## 8. Lessons Learned & Tindak Lanjut (Action Items)
| No | Perbaikan / Rekomendasi | Penanggung Jawab | Target Selesai | Status |
| :---: | :--- | :--- | :---: | :---: |
| 1 | ... | ... | `YYYY-MM-DD` | Open / Done |

## 9. Lampiran Bukti (Evidence)
- Screenshot Alert / Case TheHive & Time Metrics
- Screenshot Report Cortex (`MISP_2_1` / `VirusTotal`)
- Cuplikan raw log / backup snapshot / firewall block rule
- Rekaman sesi TTY Cowrie (`playlog`), log `cowrie.json` / `opencanary.log`, & hasil cek anti-pivoting (untuk skenario `TH-11`/`TH-12`)
```

---

## Bagian B — Contoh Terisi: Case `#1` Simulasi SQL Injection (`TH-01` — Lab Drill)

> **Catatan Status:** Data pada contoh di bawah merupakan **hasil aktual uji simulasi / drill terverifikasi di lab (`test-soc-ir-001`)** pada 14 Desember 2026 untuk menguji pipeline `Wazuh 4.9.2 → TheHive 5.4.11-1 → Cortex 3.1.1-1 → MISP 3.0.0`, bukan serangan eksternal sungguhan.

### 1. Ringkasan Eksekutif
Pada 14 Desember 2026 pukul 16:10 WIB, sistem SOC melakukan simulasi serangan SQL Injection (`TH-01`) dari IP zona pengujian (`10.10.60.2`) menuju Web/App Server DMZ (`10.10.10.2`) pada endpoint `/products`. Deteksi terpicu pada Wazuh Rule `100101` (Level 10) dan otomatis meneruskan alert beserta 3 observable ke TheHive 5 dalam waktu kurang dari 1 detik. Setelah dipromosikan menjadi Case `#1` dan diperkaya melalui Cortex Analyzer `MISP_2_1`, observable `10.10.60.2` terkonfirmasi cocok dengan IoC pada MISP Event `#486`. Karena payload ditahan ModSecurity WAF (`HTTP 403`), tidak ada dampak pada aplikasi maupun basis data, dan Case `#1` resmi ditutup sebagai `TruePositive` dengan `Impact: No`.

### 2. Metadata Insiden
| Parameter | Keterangan |
| :--- | :--- |
| **TheHive Case ID** | `#1` (Org: `ITCorner-SOC`, internal id `~4231176`) |
| **Wazuh Alert ID / Rule ID** | `test-soc-ir-001` (Alert `#~7979032`) / Rule `100101` (Level `10`) |
| **Skenario Threat Matrix** | `TH-01` — SQL Injection (`SQLi`) |
| **MITRE ATT&CK** | `T1190` (*Exploit Public-Facing Application*) |
| **Prioritas & Severity** | `P2 — High` (TheHive Severity `HIGH`) |
| **TLP / PAP** | `TLP:AMBER` / `PAP:AMBER` |
| **Target Aset** | Web/App Server `itcorner-web` (`10.10.10.2` — VLAN 10 DMZ) |
| **Sumber Serangan (`srcip`)** | `10.10.60.2` (Kali Linux — VLAN 60 Security Testing) |
| **Incident Responder / Assignee** | `analyst@itcorner.id` (Created by `wazuh-api@itcorner.id`) |
| **Status Akhir** | `True Positive` · `Impact: No` |

### 3. Kronologi Kejadian & Time Metrics (TheHive)
| Waktu (WIB) | Tahap | Aktivitas / Event Teramati |
| :--- | :--- | :--- |
| `2026-12-14 16:10` | Deteksi & Alerting | Simulasi alert Rule `100101` dikirim via `custom-w2thive` (`Exit code: 0`) dan masuk ke antrean Alerts TheHive (`< 1 second`). |
| `2026-12-14 16:24` | Triage & Case Creation | Analis mempromosikan Alert menjadi Case `#1` lengkap dengan 3 observables (`10.10.60.2`, `10.10.10.2`, `/products?q=1' UNION SELECT 1,2,3--`). |
| `2026-12-14 16:28` | Enrichment Awal | Cortex menjalankan `MISP_2_1` (`Success`, `0 events` sebelum IoC didaftarkan) dan `Abuse_Finder_3_0` (`Failure` karena `10.10.60.2` adalah IP privat RFC 1918). |
| `2026-12-14 16:44` | Threat Intel Correlation | Event MISP `#486` (`ITCorner.id Lab - Kali Linux Attacker Simulation (10.10.60.2)`) ditambahkan, kemudian `MISP_2_1` dijalankan ulang dan menghasilkan **`MISP:Search="1 event(s)"`**. |
| `2026-12-14 16:50` | Penutupan Case | Case `#1` ditutup dengan status `True Positive`, `Impact: No`, disertai ringkasan hasil analisis. |

- **Detection:** `< 1 second` *(tercatat di panel Time metrics TheHive)*
- **Acknowledge / Qualification / Triage:** `14 minutes, 9s`
- **Resolution:** `25 minutes, 58s`

### 4. Analisis Akar Masalah & Vektor Serangan
- **Vektor Masuk:** Payload injeksi SQL (`UNION SELECT 1,2,3--`) pada parameter query `q` di endpoint `/products`.
- **Kontrol Pertahanan:** Lapisan ModSecurity WAF (OWASP CRS rule `942100`) menghentikan permintaan dengan `HTTP 403 Forbidden`, sementara lapisan aplikasi tetap dilindungi *parameterized queries* (`%s`).
- **Raw Log Simulasi:**
  ```text
  ModSecurity: Access denied with code 403 - SQL Injection Attack Detected (ruleId 942100) from 10.10.60.2
  ```

### 5. Indikator Kompromi (IoC) & Hasil Enrichment
| Tipe Observable | Nilai | Hasil Cortex Analyzer | Status IoC |
| :--- | :--- | :--- | :---: |
| `ip` | `10.10.60.2` | `MISP_2_1`: **Hit Event `#486`** (`ITCorner-SOC`, UUID `e7c33b1f-af9b-4f7f-a00b-97a021ac6d3a`) · `Abuse_Finder_3_0`: Gagal (IP privat tidak punya WHOIS publik) | `Yes` |
| `ip` | `10.10.10.2` | Target aset internal (`itcorner-web`) | `No` |
| `uri_path` | `/products?q=1' UNION SELECT 1,2,3--` | Pola payload SQLi (`T1190`) | `No` |

### 6. Tindakan Containment, Eradication & Recovery
- **Containment:** Permintaan sudah ditolak di level WAF (`HTTP 403`). Karena merupakan simulasi lab terjadwal dari VLAN 60, tidak dilakukan pemblokiran permanen; pada kondisi nyata eksternal, IP ditambahkan ke alias `SOC_BLOCKED_IPS` di Edge OPNsense.
- **Eradication & Recovery:** Tidak diperlukan rollback container maupun restore PostgreSQL karena tidak ada eksekusi query berbahaya yang menembus WAF.

### 7. Lessons Learned & Tindak Lanjut
1. **Validasi Perilaku Analyzer pada IP Privat:** `Abuse_Finder_3_0` gagal untuk IP privat `10.10.x.x` dan `VirusTotal` hanya relevan untuk IP/hash/domain publik; oleh karena itu untuk simulasi antar-VLAN lab, korelasi utama menggunakan **`MISP_2_1`**, sedangkan **`VirusTotal_GetReport_3_1`** / **`virustotal_public`** diuji menggunakan IoC publik (terverifikasi pada Event `#486` dengan hash MD5 EICAR `44d88612fea8a8f36de82e1278abb02f` menghasilkan 42 object / 67 attribute).
2. **Standarisasi Case Template:** Menambahkan Case Templates bawaan di TheHive 5 ([THEHIVE-CASE-TEMPLATES.md](THEHIVE-CASE-TEMPLATES.md)) agar proses triage berikutnya otomatis memuat daftar *Tasks* per fase NIST.

---

## Bagian C — Rekap & Laporan Live IR Drills Terverifikasi (Cases `#2`, `#3`, `#4`)

> **Catatan Status:** Seluruh metrik dan bukti di bawah merupakan **hasil aktual pengujian live end-to-end** di lab **ITCorner.id** menggunakan **TheHive 5.4.11-1 (`ITCorner-SOC`)**, **Cortex 3.1.1-1**, **MISP 3.0.0**, **Wazuh 4.9.2**, **BunkerWeb 1.6.20 WAF (OWASP CRS v4.30.0)**, **OPNsense `fw-internal`**, dan **VM 13 Honeypot Sensor (`itcorner_cowrie`)**.

### Ringkasan Portofolio Cases TheHive 5 (`#1`–`#4`)

| Case | Severity | Skenario | Template | Linked Alerts | Tasks | MTTD / MTTA / MTTR | Status Akhir |
| :---: | :---: | :--- | :--- | :---: | :---: | :--- | :--- |
| **`#1`** | High | Baseline Smoke Test (`TH-01`, `test-soc-ir-001`) | *(Baseline)* | `0` | `0` | `< 1s` / `14m 9s` / `25m 58s` | `True Positive` (`Impact: No`) |
| **`#2`** | High | **Drill 1 — Outsider Web Attack (`TH-01`/`TH-02`)** | `ITCorner-Web-Attack` | **`2`** | **`5/5`** | `< 1s` / `9m 58s` / `33m 43s` | `True Positive` (`Impact: No`) |
| **`#3`** | High | **Drill 2 — Insider / Local Host `/admin` (`TH-07`)** | `ITCorner-Auth-BruteForce` | **`1`** | **`5/5`** | `< 1s` / `2m 29s` / `6m 15s` | `True Positive` (`Impact: No`) |
| **`#4`** | **Critical** | **Drill 3 — VM 13 Cowrie Honeypot (`TH-11`)** | `ITCorner-Honeypot-Deception` | **`8`** | **`5/5`** | `< 1s` / `13m 8s` / `22m` | `True Positive` (`Impact: No`) |

---

### C.1 — Case `#2`: Outsider Web Attack — SQLi & XSS (`TH-01`/`TH-02`)

| Parameter | Keterangan |
| :--- | :--- |
| **TheHive Case ID / Internal ID** | `#2` (`~41136160`), Template: `ITCorner-Web-Attack` (`[WEB-SEC]`) |
| **Tanggal / Linked Alerts** | `2026-12-22 23:57` – `2026-12-23 00:41 WIB` · **2 Linked Alerts** (`~229528` SQLi `23:57:43` + `~237720` XSS `23:58:18`) |
| **Wazuh / WAF Rule & MITRE** | `Rule 100101` (Level 10, `T1190`, `T1059.007`) · BunkerWeb OWASP CRS v4.30.0 `949110` (`ANOMALY_SCORE: 20`) |
| **Target & Sumber** | `web-server` (`10.10.10.2`) ← `10.10.60.2` (Kali Linux VLAN 60) |
| **Time Metrics** | Detection **`< 1s`** · Triage/Ack/Qualify **`9m 58s`** · Resolution **`33m 43s`** |
| **Status & Tasks** | `True Positive` · `Impact: No` · **5/5 Tasks Completed** |

- **Deteksi & Enrichment:** Kedua payload (`UNION SELECT username,password FROM users--` dan `<script>alert(1)</script>`) ditahan inline oleh BunkerWeb WAF dengan **`HTTP/2 403 Forbidden`** dan dikorelasikan ke dalam 1 Case (`#2`). Cortex `MISP_2_1` pada `10.10.60.2` cocok dengan **MISP Event `#486`** (`UUID e7c33b1f-af9b-4f7f-a00b-97a021ac6d3a`).
- **Containment Terverifikasi:** IP penyerang `10.10.60.2` ditambahkan ke alias **`SOC_BLOCKED_IPS`** pada `fw-internal.itcorner.id` dengan Floating Rule **`SOC Containment - Block SOC_BLOCKED_IPS`** (`Quick` + `Log`). Uji ulang `curl -sk --max-time 5 https://10.10.10.2` dari Kali menghasilkan **timeout total**.
- **Catatan Pasca-Drill:** Setelah bukti containment direkam, `10.10.60.2` dihapus kembali dari `SOC_BLOCKED_IPS` agar VM Kali dapat digunakan untuk Drill 3 (Honeypot).

---

### C.2 — Case `#3`: Insider / Local Host Unauthorized `/admin` (`TH-07`)

| Parameter | Keterangan |
| :--- | :--- |
| **TheHive Case ID / Internal ID** | `#3` (`~41025600`), Template: `ITCorner-Auth-BruteForce` (`[AUTH-BF]`) |
| **Tanggal / Alert ID** | `2026-12-23 23:02` – `23:11 WIB` · Alert `1798041768.25667869` (1 Linked Alert) |
| **Wazuh Rule & MITRE** | `Rule 100104` (Level 10, `MITRE T1548` — 6× `GET /admin` `HTTP/2 403` dalam 60 detik) |
| **Target & Sumber** | `web-server` (`10.10.10.2`, endpoint `/admin`) ← `10.10.10.2` (simulasi local insider via `curl/8.5.0`) |
| **Time Metrics** | Detection **`< 1s`** · Triage/Ack/Qualify **`2m 29s`** · Resolution **`6m 15s`** |
| **Status & Tasks** | `True Positive` · `Impact: No` · **5/5 Tasks Completed** |

- **Deteksi & Enrichment:** Allowlist IP & RBAC `/admin` pada BunkerWeb/Nginx memblokir seluruh 6 percobaan dengan `HTTP 403`. Observables otomatis terisi `10.10.10.2` (`ip`) dan `/admin` (`uri_path`). Cortex `MISP_2_1` pada `10.10.10.2` mengembalikan **`0 events`** — mengonfirmasi sumber adalah host internal produksi DMZ, bukan aktor eksternal.
- **Keputusan Containment (Anti Self-DoS):** IP produksi `10.10.10.2` **sengaja tidak dimasukkan ke `SOC_BLOCKED_IPS`** guna mencegah pemutusan layanan e-commerce. Tindakan diarahkan ke audit sesi lokal (`who`/`last`) dan verifikasi kontrol allowlist `/admin`.

---

### C.3 — Case `#4`: VM 13 Cowrie Honeypot Deception (`TH-11`)

| Parameter | Keterangan |
| :--- | :--- |
| **TheHive Case ID / Internal ID** | `#4` (`~41328848`), Template: `ITCorner-Honeypot-Deception` (`[HONEYPOT]`) |
| **Tanggal / Linked Alerts** | `2026-12-23 23:42` – `2026-12-24 00:18 WIB` · **8 Linked Alerts** (`2× 100111`, `1× 100112`, `5× 100113`) |
| **Wazuh Rules & MITRE** | `100111` (Lvl 10, `T1110.001`), `100112` (Lvl 12, `T1078`), `100113` (Lvl 12, `T1059.004`) |
| **Target & Sumber** | VM 13 `honeypot-sensor` (`10.10.10.3` — `itcorner_cowrie` decoy `itcorner-dmz-02`) ← `10.10.60.2` (Kali Linux) |
| **Session ID / Kredensial Umpan** | Cowrie session `3fc3c893f382` (`root` / `admin123`) |
| **Time Metrics** | Detection **`< 1s`** · Triage/Ack/Qualify **`13m 8s`** · Resolution **`22m`** |
| **Status & Tasks** | `True Positive` · `Impact: No` · **5/5 Tasks Completed** |

- **Deteksi & Korelasi Kill Chain:** Seluruh 8 alert terekam real-time dengan 2 observables per alert (`10.10.60.2` + `10.10.10.3`, terverifikasi hasil sinkronisasi `src_ip`/`src_host` pada `soc/wazuh/custom-w2thive`). Setelah 2 percobaan gagal (`100111`), penyerang masuk ke decoy shell (`100112`) dan menjalankan 5 perintah rekognisi (`whoami`, `id`, `uname -a`, `cat /etc/passwd | head -n 5`, `exit`) yang seluruhnya terdeteksi sebagai **`Rule 100113` (Critical Level 12)**.
- **Enrichment & Anti-Pivoting:** Cortex `MISP_2_1` pada `10.10.60.2` kembali cocok dengan **MISP Event `#486`** (*repeat offender* pasca Case `#2`), sedangkan `10.10.10.3` menghasilkan `0 events`. Verifikasi kebijakan `HP04` & `DOCKER-USER` memastikan nol egress/pivoting ilegal dan nol DNS keluar dari `10.10.10.3`; aset produksi tetap terisolasi penuh.
