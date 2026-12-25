# SOC, Wazuh SIEM & Incident Response (`soc/`)

Direktori ini memuat seluruh artefak pemantauan keamanan, deteksi, notifikasi, dan respons insiden pada **VLAN 40 — SOC Zone** (`soc-siem` `10.10.40.2` dan `soc-ir` `10.10.40.3`), mengacu pada **RPP Rev.4** (13 VM, BunkerWeb 1.6.20 WAF, Hybrid Honeypot).

---

## Struktur Direktori

```text
soc/
├── wazuh/                                 # Aturan, decoder & integrasi Wazuh Manager (10.10.40.2)
│   ├── local_decoder.xml                  # Decoder Syslog-JSON Suricata (program_name: suricata -> json)
│   ├── local_rules.xml                    # 26 rule kustom (100101–100118, helper 100120–100123, tuning 100130–100132, DB Suricata 100133)
│   ├── custom-telegram.py                 # Integrasi Telegram Bot API (HTML parse mode, extract_src_ip + sensor hostname/location)
│   ├── ossec_telegram_integration.conf    # Blok ossec.conf Telegram (Level >= 10)
│   ├── custom-w2thive                     # Integrasi otomatis Wazuh -> TheHive 5 REST API (/api/v1/alert)
│   └── ossec_thehive_integration.conf     # Blok ossec.conf TheHive 5 (Level >= 10)
├── soc-ir/                                # Stack terverifikasi VM-09 SOC-IR (10.10.40.3)
│   ├── README.md                          # Panduan lengkap TheHive 5.4, Cortex 3.1.1, MISP 3.0
│   ├── thehive-cortex/                    # docker-compose.yml & template config TheHive/Cortex
│   ├── misp/                              # override docker-compose & .env.example MISP 3.0
│   ├── incident-response/                 # IR-RUNBOOK, PLAYBOOKS-TH01-TH12, FP tuning, template PIR/TheHive
│   └── scripts/                           # tailscale-mss-clamp.sh & systemd service (MTU 1280 / MSS 1240)
├── docs/
│   └── threat_matrix_soc.md               # Pemetaan log 13 VM & 12 skenario ancaman (TH-01..TH-12)
└── evidence/                              # Bukti alert Wazuh, Telegram, TheHive, Cortex, MISP, Honeypot
```

---

## Referensi Cepat

- **Decoder & Aturan Kustom Wazuh (`local_decoder.xml` + `local_rules.xml` 26 rules termasuk `100130–100133`):** [`wazuh/local_decoder.xml`](wazuh/local_decoder.xml) & [`wazuh/local_rules.xml`](wazuh/local_rules.xml) (rule `100101` mengacu `if_sid 31333` dari `/var/log/bunkerweb/error.log`, `100106`/`100133` dari Suricata `86601`).
- **Threat Matrix 12 Skenario:** [`docs/threat_matrix_soc.md`](docs/threat_matrix_soc.md).
- **Runbook & Playbook IR TH-01..TH-12:** [`soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md).
