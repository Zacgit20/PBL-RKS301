# Post-Incident Report (PIR) — Template & Contoh Terisi

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Acuan:** [IR-RUNBOOK.md](IR-RUNBOOK.md) & [PLAYBOOKS-TH01-TH12.md](PLAYBOOKS-TH01-TH12.md)

Dokumen ini berisi:
- **Bagian A:** Template kosong baku untuk pelaporan insiden **P1/P2** dan uji simulasi (*IR Drill*).
- **Bagian B:** Contoh laporan terisi dari hasil **Simulasi / Drill End-to-End Case `#1` (14 Desember 2026)**.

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
