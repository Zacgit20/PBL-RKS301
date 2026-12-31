# SOC, Wazuh SIEM & Incident Response (`soc/`)

Direktori ini memuat seluruh artefak pemantauan keamanan, deteksi, notifikasi, dan respons insiden pada **VLAN 40 — SOC Zone** (`soc-siem` `10.10.40.2` dan `soc-ir` `10.10.40.3`), mengacu pada **RPP Rev.4** (13 VM, BunkerWeb 1.6.20 WAF, Hybrid Honeypot).

---

## Struktur Direktori

```text
soc/
├── wazuh/                                 # Aturan, decoder & integrasi Wazuh Manager (10.10.40.2)
│   ├── local_decoder.xml                  # Decoder Syslog-JSON Suricata (program_name: suricata -> json)
│   ├── local_rules.xml                    # 30 rule kustom (100101–100118, helper 100120–100123, tuning 100130–100132, DB Suricata 100133, host iptables VLAN 30 100134–100137)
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
├── chatops/                               # Bot Telegram SOC interaktif read-only (systemd + stdlib)
│   ├── itcorner_soc_bot.py                # Long-Polling bot (/help, /status, /agents, /alerts, /topip, /cases)
│   ├── itcorner-soc-bot.service           # Unit systemd hardened (DynamicUser=yes)
│   ├── itcorner-soc-bot.env.example       # Template env untuk /etc/default/itcorner-soc-bot (chmod 600)
│   ├── test_itcorner_soc_bot.py           # Unit test (unittest standar)
│   └── README.md                          # Panduan arsitektur coexistence & deploy di soc-siem
├── km/                                    # Paket bukti & tracker Kriteria Minimum RKS301 (KM-1 s.d. KM-8)
│   ├── README.md                          # Master tracker, 4 SOP pelaporan wajib, & deklarasi versi alat
│   ├── KM-1-segmentasi-dan-sumber-log/
│   ├── KM-2-pengumpulan-log-terpusat/
│   ├── KM-3-deteksi-insiden/              # Berisi raw JSON & screenshot live Suricata (100106, 100133)
│   ├── KM-4-triase-tiket-dan-fp-tuning/
│   ├── KM-5-threat-intelligence/
│   ├── KM-6-respons-insiden/
│   ├── KM-7-notifikasi-dan-visualisasi/   # Berisi screenshot live Telegram (100106, 100133, 87702)
│   └── KM-8-rbac-platform-soc/
├── docs/
│   └── threat_matrix_soc.md               # Pemetaan log 13 VM & 12 skenario ancaman (TH-01..TH-12)
└── evidence/                              # Bukti alert Wazuh, Telegram, TheHive, Cortex, MISP, Honeypot
```

---

## Referensi Cepat

- **Decoder & Aturan Kustom Wazuh (`local_decoder.xml` + `local_rules.xml` 30 rules termasuk `100130–100137`):** [`wazuh/local_decoder.xml`](wazuh/local_decoder.xml) & [`wazuh/local_rules.xml`](wazuh/local_rules.xml) (rule `100101` mengacu `if_sid 31333` dari `/var/log/bunkerweb/error.log`, `100106`/`100133` dari Suricata `86601`).
- **Threat Matrix 12 Skenario:** [`docs/threat_matrix_soc.md`](docs/threat_matrix_soc.md).
- **Tracker & Bukti `KM-1` s.d. `KM-8` (RKS301):** [`km/README.md`](km/README.md).
- **Runbook & Playbook IR TH-01..TH-12:** [`soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md).
- **Bot Telegram SOC Interaktif (Read-Only ChatOps):** [`chatops/README.md`](chatops/README.md) & [`chatops/itcorner_soc_bot.py`](chatops/itcorner_soc_bot.py).
