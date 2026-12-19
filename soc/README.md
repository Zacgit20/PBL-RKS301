# Security Operations Center & Incident Response (`soc/`)

Direktori ini memuat seluruh aturan deteksi SIEM, integrasi alert real-time, orkestrasi respons insiden, dokumentasi Threat Matrix, dan folder bukti operasional SOC.

**Penanggung Jawab:** Nur Arsyika Juana (NIM: 4332511023) — Security Analyst, SIEM Admin & Incident Responder  
**Acuan:** RPP Rev.4 (13 VM, 12 skenario Threat Matrix, 18 rule kustom Wazuh)

## Struktur Direktori

```text
soc/
├── wazuh/
│   ├── local_rules.xml                   # 18 aturan kustom Wazuh (100101–100118, termasuk Cowrie & OpenCanary)
│   ├── custom-telegram.py                # Skrip integrasi alert kritis (Level >= 10) ke Telegram Bot API
│   └── ossec_telegram_integration.conf   # Blok konfigurasi <integration> untuk /var/ossec/etc/ossec.conf
├── soc-ir/
│   └── docker-compose.yml                # Stack TheHive, Cortex, MISP untuk soc-ir (10.10.40.3, 8 GB RAM)
├── docs/
│   ├── threat_matrix_soc.md              # Pemetaan log 13 VM + 12 skenario TH-01..TH-12
│   └── ir_runbook.md                     # SOP Incident Response (NIST SP 800-61 Rev.2) & FP tuning
└── evidence/                             # Bukti screenshot alert Wazuh, Telegram, TheHive Case, TTY playlog
```
