# KM-7 — Notifikasi & Visualisasi (`8%`)

**Status:** **100% — Terverifikasi Live (Dashboard 4 Panel + Export JSON + 3 Screenshot Lengkap + Alasan Metrik)**  
**Kriteria Keberterimaan:** Kanal notifikasi tersaring (tidak semua alert dikirim), **Dashboard memuat minimal 4 metrik operasional SOC**, serta **alasan pemilihan tiap metrik**.

---

## 1. Bukti Notifikasi Tersaring (Telegram Bot API, `Level >= 10`)

- **Skrip Integrasi Telegram (filter `Level >= 10`):** [`../../wazuh/custom-telegram.py`](../../wazuh/custom-telegram.py) & [`../../wazuh/ossec_telegram_integration.conf`](../../wazuh/ossec_telegram_integration.conf)
- **Screenshot Penuh `Rule 100133` Level 12 (`2026-12-25T17:43:37.495+0700` & `17:43:38.497+0700`, `10.10.60.2` → PostgreSQL `10.10.30.2:5432`):** [`screenshots/telegram_alert_rule_100133_level12_full.jpg`](screenshots/telegram_alert_rule_100133_level12_full.jpg)
- **Screenshot Multi-Rule (`Rule 100106`, `100133`, `87702`, sensor `fw-internal.itcorner.id` `10.10.40.1`):** [`screenshots/telegram_alert_rules_100106_100133_87702.jpg`](screenshots/telegram_alert_rules_100106_100133_87702.jpg)

---

## 2. Dashboard Operasional SOC (`Dashboard-Operasional-SOC-Tim` — 4 Panel Live)

- **Definisi Saved Objects (Export JSON `.kibana/_mget` — 1 dashboard + 4 visualisasi):** [`raw/dashboard_operasional_soc_tim.json`](raw/dashboard_operasional_soc_tim.json)
- **Screenshot Live 4 Panel (rentang `Last 7 days`):** [`screenshots/opensearch_dashboard_operasional_soc_tim_4panels.png`](screenshots/opensearch_dashboard_operasional_soc_tim_4panels.png)

| No | Nama Panel / Metrik Visualisasi | Tipe & Sumber Field / Query | Alasan Pemilihan & Keterkaitan KPI SOC |
| :-: | :--- | :--- | :--- |
| 1 | **Panel 1: Alert Severity Distribution Over Time** (`Panel-1-Sebaran-Alert-Severity.`) | Stacked Histogram — `rule.level` over `timestamp` (`wazuh-alerts-*`, Top 5 level) | Memantau lonjakan insiden *real-time*, memisahkan event normal (`Level 3`) dari eskalasi (`>= 10`), sekaligus memvalidasi **penurunan drastis *noise*** pasca-tuning `Rule 100130` (terlihat jelas pada `22–23 Des 2026`). |
| 2 | **Panel 2: Top Failed Login IP** (`Panel-2-Top-IP-Login-Gagal.`) | Data Table — `data.srcip` (`rule.groups: ("authentication_failed" or "authentication_failures" or "invalid_login")`) | Mempercepat triase sumber percobaan *brute-force* atau salah kredensial berulang (menampilkan `10.10.20.2` × `6`) untuk verifikasi apakah trafik berasal dari admin sah atau penyerang. |
| 3 | **Panel 3: Log Event Volume per Agent / Source** (`Panel-3-Volume-Per-Sumber`) | Line Chart — `agent.name` over `timestamp` (`rule.level >= 3`, Top 10 host) | Memastikan seluruh **`9` sumber host/agent** melapor sehat (*zero blind spot*) serta langsung mendeteksi anomali lonjakan volume pada salah satu sensor (`soc-siem`, `win-server`, `web-server`, dll.). |
| 4 | **Panel 4: Web 4xx/5xx Per IP** (`Panel-4-Web-4xx-5xx-Per-IP`) | Data Table — `data.srcip` × `data.id` (`400..504`, `agent.name: "web-server" and rule.groups: "web"`) | Memantau indikasi eksploitasi/scanning HTTP terhadap **ITCorner.id** (`10.10.10.2` `403` × `6` dari drill `/admin`, `10.10.60.2` `403` × `2` dari drill SQLi/XSS WAF) serta potensi gangguan aplikasi (`500`). |

> **Catatan Operasional:** Pada screenshot live terlihat judul tab `(unsaved)` karena jendela waktu diubah ke `Last 7 days` saat pengambilan gambar; definisi persisten keempat panel yang tersimpan di OpenSearch Dashboards (`.kibana_1`) diarsipkan lengkap pada [`raw/dashboard_operasional_soc_tim.json`](raw/dashboard_operasional_soc_tim.json).

---

## Checklist Bukti Wajib
- [x] Screenshot **Dashboard OpenSearch `>= 4` metrik SOC** ([`screenshots/opensearch_dashboard_operasional_soc_tim_4panels.png`](screenshots/opensearch_dashboard_operasional_soc_tim_4panels.png)).
- [x] Screenshot penuh pesan Telegram **`Rule 100133` Level 12** ([`screenshots/telegram_alert_rule_100133_level12_full.jpg`](screenshots/telegram_alert_rule_100133_level12_full.jpg)) + multi-rule (`100106`, `100133`, `87702`).
- [x] Ekspor konfigurasi dashboard & 4 panel visualisasi dalam format JSON ([`raw/dashboard_operasional_soc_tim.json`](raw/dashboard_operasional_soc_tim.json)).
