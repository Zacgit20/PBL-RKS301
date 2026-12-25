# KM-7 — Notifikasi & Visualisasi (`8%`)

**Status:** **~75% (Notifikasi Telegram tersaring `Level >= 10` sudah lengkap, tinggal screenshot Dashboard OpenSearch `>= 4` metrik + alasan metrik)**  
**Kriteria Keberterimaan:** Kanal notifikasi tersaring (tidak semua alert dikirim), **Dashboard memuat minimal 4 metrik operasional SOC**, serta **alasan pemilihan tiap metrik**.

## Bukti Tersedia
- **Skrip Integrasi Telegram (filter `Level >= 10`):** [`../../wazuh/custom-telegram.py`](../../wazuh/custom-telegram.py) & [`../../wazuh/ossec_telegram_integration.conf`](../../wazuh/ossec_telegram_integration.conf)
- **Screenshot Notifikasi Telegram Masuk (`Rule 100106`, `100133`, `87702` dengan IP `10.10.60.2` & sensor `fw-internal`):** [`screenshots/telegram_alert_rules_100106_100133_87702.jpg`](screenshots/telegram_alert_rules_100106_100133_87702.jpg)

## Daftar Metrik Dashboard Operasional SOC (Minimal 4 — Lengkapi dengan Screenshot)

| No | Nama Metrik Visualisasi | Field / Sumber Query | Alasan Pemilihan & Keterkaitan KPI SOC |
| :-: | :--- | :--- | :--- |
| 1 | **Alert Tren Berdasarkan Waktu & Severity** | `rule.level` over `@timestamp` | Memantau lonjakan insiden *real-time* dan memisahkan trafik normal (Level 3) dari insiden yang butuh eskalasi (`>= 10`). |
| 2 | **Top 10 Rule ID Pemicu Alert** | `rule.id` & `rule.description` | Mengukur efektivitas deteksi dan mengidentifikasi sumber *noise* / *false positive* (mis. keberhasilan tuning `100130`). |
| 3 | **Top IP Penyerang (`src_ip` / `srcip`)** | `data.src_ip`, `data.srcip` | Mempercepat triase sumber ancaman berulang (*repeat offender*, mis. `10.10.60.2`) untuk keputusan blokir OPNsense. |
| 4 | **Distribusi Alert per Sensor / Zona** | `agent.name`, `predecoder.hostname` | Memastikan seluruh zona/VM melapor sehat (*zero blind spot*) serta memetakan aset paling sering diserang. |
| 5 *(Opsional)* | **Pemetaan Taktik MITRE ATT&CK** | `rule.mitre.tactic` | Membantu analis memahami fase *kill chain* dominan (Discovery, Initial Access, Credential Access). |

## Sisa Bukti yang Perlu Dilampirkan
- [ ] Screenshot **Dashboard OpenSearch `>= 4` metrik SOC** (simpan di `screenshots/`).
- [ ] Screenshot penuh pesan Telegram **`Rule 100133` Level 12** (tidak terpotong).
- [ ] Ekspor konfigurasi dashboard (`.ndjson`) atau ringkasan metrik ke `raw/`.
