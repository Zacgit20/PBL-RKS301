# KM-5 — Threat Intelligence (`10%`)

**Status:** **100% — Terverifikasi Live (4 Active MISP Feeds + Cortex `MISP_2_1` Hit + Hypothesis-Driven Threat Hunt `66` Hits)**  
**Kriteria Keberterimaan:** Minimal 1 sumber TI eksternal terpasang **dan benar-benar dipakai memperkaya `>= 1` alert** (daftar feed aktif, 1 alert diperkaya indikator, penjelasan siklus TI), plus **(RPS P-12)** `1 hypothesis-driven threat hunt` di OpenSearch.

---

## 1. Sumber TI Eksternal — 4 Feed OSINT Aktif MISP `3.0.0` (`10.10.40.3`)

- **Raw JSON:** [`raw/misp_active_feeds.json`](raw/misp_active_feeds.json) · **Screenshot UI (`Sync → Feeds`):** [`screenshots/misp_3_0_active_feeds_4_enabled.png`](screenshots/misp_3_0_active_feeds_4_enabled.png)

| ID | Nama Feed | Provider | Format | Caching | URL |
| :-: | :--- | :--- | :---: | :---: | :--- |
| **#1** | `CIRCL OSINT Feed` | CIRCL | `misp` | `0` | `https://www.circl.lu/doc/misp/feed-osint` |
| **#2** | `The Botvrij.eu Data` | Botvrij.eu | `misp` | `1` | `https://www.botvrij.eu/data/feed-osint` |
| **#3** | `ELLIO: IP Feed (Community version)` | `ellio.tech` | `freetext` | `1` | `https://cdn.ellio.tech/community-feed` |
| **#4** | `blockrules of rules.emergingthreats.net` | `rules.emergingthreats.net` | `csv` | `1` | `https://rules.emergingthreats.net/blockrules/compromised-ips.txt` |

*(MISP Event `#486` `UUID e7c33b1f-af9b-4f7f-a00b-97a021ac6d3a` & hash MD5 EICAR `44d88612fea8a8f36de82e1278abb02f` juga terverifikasi via `virustotal_public`.)*

---

## 2. Enrichment Cortex `MISP_2_1` pada TheHive Case `#2` (`10.10.60.2`)

- **Observable ID:** `~41140256` (`ip`: `10.10.60.2`, `ioc: true`)
- **Hasil Analyzer `MISP_2_1`:** Taxonomy `MISP:Search="1 event(s)"` (`level: "suspicious"` — cocok dengan Event `#486`, *repeat offender* lintas Case `#1`, `#2`, dan `#4`).
- **Raw JSON (observable + sampel 10 job Cortex):** [`raw/cortex_misp_2_1_observable_case2.json`](raw/cortex_misp_2_1_observable_case2.json)
- **Screenshot UI TheHive Case `#2`:** [`screenshots/thehive_case2_cortex_misp_2_1_hit_10_10_60_2.png`](screenshots/thehive_case2_cortex_misp_2_1_hit_10_10_60_2.png)

> **Catatan Kejujuran Job Cortex (SOP #3 RKS301):** Pada sampel `listJob` (`raw/cortex_misp_2_1_observable_case2.json`), beberapa eksekusi awal `MISP_2_1` dan `VirusTotal_GetReport_3_1` berstatus **`Failure`** saat integrasi/rate-limit masih dalam tahap penyetelan, sebelum akhirnya stabil dan menghasilkan **`Success`** berulang pada job `~4137152`, `~4227216`, `~41136136`, `~290880`, dan `~41017552`.

---

## 3. *Hypothesis-Driven Threat Hunt* di OpenSearch (RPS `P-12`)

- **Hipotesis:** *"Aktor/simulasi penyerang `10.10.60.2` (tercatat sebagai IoC pada MISP Event `#486`) melakukan rangkaian serangan multi-tahap lintas zona (DMZ → Data → Deception) dalam 14 hari terakhir mencakup teknik `T1046`, `T1190`/`T1059.007`, serta `T1110.001`/`T1078`/`T1059.004`."*
- **Query DQL (Last 14 days):** `data.src_ip: "10.10.60.2" or data.srcip: "10.10.60.2"`
- **Raw JSON Hasil & Timeline:** [`raw/threat_hunt_10_10_60_2_14d.json`](raw/threat_hunt_10_10_60_2_14d.json)
- **Screenshot Discover (`66 hits`):** [`screenshots/opensearch_threat_hunt_10_10_60_2_66_hits.png`](screenshots/opensearch_threat_hunt_10_10_60_2_66_hits.png)

| Dimensi Agregasi | Hasil (`total_hits = 66`) |
| :--- | :--- |
| **Sensor Terdampak (`by_target_agent`)** | `soc-siem` (`46`), `web-server` (`12`), `honeypot-sensor` (`8`) |
| **Taktik MITRE ATT&CK (`by_mitre_tactic`)** | `Credential Access` (`42`), `Execution` (`8`), `Discovery` (`4`), `Initial Access` (`4`), `Defense Evasion` (`1`), `Persistence` (`1`), `Privilege Escalation` (`1`) |
| **Teknik MITRE (`by_mitre_id`)** | `T1110` (`40`), `T1059.004` (`5`), `T1046` (`4`), `T1059.007` (`3`), `T1190` (`3`), `T1110.001` (`2`), `T1078` (`1`) |
| **Rule Pemicu (`by_rule`)** | `87702` (`40`), `31302` (`8`), `100113` (`5`), `100101` (`2`), `100106` (`2`), `100111` (`2`), `100133` (`2`), `86601` (`2`), `100112` (`1`), `31103` (`1`), `31105` (`1`) |

- **Kesimpulan Threat Hunt:** **Hipotesis TERKONFIRMASI.** Terbukti satu sumber IoC (`10.10.60.2`) melancarkan eksploitasi web (`22 Des 2026`, `Rule 100101`), interaksi *decoy shell* Cowrie (`23 Des 2026`, `Rules 100111–100113`), hingga *reconnaissance* dan upaya akses langsung PostgreSQL (`24–25 Des 2026`, `Rules 100106` & `100133`). Seluruh percobaan berhasil ditahan oleh BunkerWeb WAF (`HTTP 403`), isolasi honeypot `HP04`, dan blokir OPNsense `SOC_BLOCKED_IPS`.

---

## 4. Tahapan Siklus Threat Intelligence yang Dijalankan
1. **Direction / Planning:** Menentukan kebutuhan pemantauan IP penyerang, payload SQLi/XSS, dan hash malware (fokus `TH-01` s.d. `TH-12`).
2. **Collection:** Mengaktifkan 4 feed OSINT di MISP `3.0.0` (`10.10.40.3`) serta integrasi `VirusTotal_GetReport_3_1` pada Cortex `3.1.1-1`.
3. **Processing:** Normalisasi indikator ke atribut MISP Event (`#486`) dan penghapusan duplikasi.
4. **Analysis & Enrichment:** Saat alert masuk ke TheHive 5, analis menjalankan analyzer `MISP_2_1` / `VirusTotal` terhadap observable untuk menentukan status IoC (`Yes`/`No`).
5. **Dissemination:** Menandai kasus sebagai *repeat offender* (Case `#4`), memperbarui blokir OPNsense `SOC_BLOCKED_IPS`, dan mendokumentasikan di PIR.
6. **Feedback:** Menyesuaikan feed dan aturan deteksi berdasarkan hasil triase & threat hunt.

---

## Checklist Bukti Wajib
- [x] Screenshot **daftar feed aktif** di UI MISP (`screenshots/misp_3_0_active_feeds_4_enabled.png`) + raw JSON (`raw/misp_active_feeds.json`).
- [x] Screenshot hasil job **Cortex `MISP_2_1` Hit** pada Case `#2` (`screenshots/thehive_case2_cortex_misp_2_1_hit_10_10_60_2.png`) + ekspor JSON report (`raw/cortex_misp_2_1_observable_case2.json`).
- [x] **(RPS P-12)** 1 skenario **Hypothesis-Driven Threat Hunt** di OpenSearch (`raw/threat_hunt_10_10_60_2_14d.json` + `screenshots/opensearch_threat_hunt_10_10_60_2_66_hits.png`).
