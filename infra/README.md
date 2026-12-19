# Infrastruktur DMZ, BunkerWeb WAF, & Hybrid Honeypot (`infra/`)

Direktori ini menyimpan seluruh artefak **DevSecOps, perimeter aplikasi web (BunkerWeb WAF), dan sensor deception (Hybrid Honeypot)** yang terpisah dari kode sumber aplikasi Flask (`itcorner-id/`).

**Penanggung Jawab:** Afry Zacky Ardiansyahri (NIM: 4332511019) — DevSecOps, Security Engineer & Detection Engineer  
**Acuan:** RPP Rev.4 (13 VM) — Well-Architected SOC 1

## Struktur Direktori

```text
infra/
├── bunkerweb/
│   ├── docker-compose.yml                # Stack BunkerWeb WAF (TLS proxy, CRS, JSON audit log, UI)
│   └── custom-confs/
│       └── modsec-exclusions.conf        # Tuning false positive upload gambar multipart
├── honeypot/
│   ├── docker-compose.yml                # VM 13 (10.10.10.3): Cowrie + OpenCanary (<= 512 MB)
│   ├── cowrie/cowrie.cfg                 # SSH/Telnet medium-interaction + JSON & TTY playlog
│   ├── opencanary/opencanary.conf        # Multi-service decoy (FTP/HTTP/Proxy/MySQL/RDP)
│   └── ufw-anti-pivoting.sh              # Containment UFW host (SSH admin port 22222, default-deny egress)
└── scripts/
    ├── deploy.sh                         # Deployment Docker via SSH + snapshot rollback
    ├── healthcheck.sh                    # Verifikasi /health + auto-rollback
    └── test_waf_attacks.sh               # Uji normal, SQLi, & XSS terhadap BunkerWeb WAF
```

## Catatan Keamanan
- Seluruh rahasia (`BW_UI_ADMIN_USER`, `BW_UI_ADMIN_PASS`, `FLASK_SECRET_KEY`, kredensial DB) wajib disimpan di file `.env` pada server target dan tidak boleh di-commit ke repositori.
- Pada `honeypot-server` (`10.10.10.3`), pastikan SSH administrasi host sudah dipindahkan ke port **TCP `22222`** sebelum menjalankan `ufw-anti-pivoting.sh`.
- Aturan jaringan pendukung (`HP01–HP04`) dan Suricata (`SID 1000001–1000006`) dikelola di `network-config/`.
