# Infrastruktur, BunkerWeb WAF, Honeypot & Otomasi Deploy (`infra/`)

Direktori ini memuat seluruh artefak infrastruktur non-aplikasi untuk **PBL-RKS301 — Well-Architected SOC 1** (acuan **RPP Rev.4**, 13 VM).  
Kode aplikasi web Flask dipisahkan secara murni di [`../itcorner-id/`](../itcorner-id/).  
Untuk justifikasi pemilihan alat IaC (Terraform vs Ansible vs Docker Compose + GitOps Bash) dan ringkasan penerapan *secure-by-design* (`CLO-5` & `CLO-6`), lihat [`IAC-AND-SECURE-BY-DESIGN.md`](./IAC-AND-SECURE-BY-DESIGN.md).

---

## Struktur Direktori

```text
infra/
├── IAC-AND-SECURE-BY-DESIGN.md                            # Justifikasi IaC (Terraform vs Ansible vs Compose) & Secure-by-Design (CLO-5)
├── bunkerweb/                                             # BunkerWeb 1.6.20 Linux Native (terverifikasi lab, 10.10.10.2)
│   ├── MIGRATION_RUNBOOK.md                               # Runbook migrasi Nginx+ModSecurity -> BunkerWeb Linux Native
│   ├── SECURITY_HEADERS.md                                # Baseline aktual vs target CSP BunkerWeb + prosedur backup/rollback
│   ├── wazuh-ossec-snippet.xml                            # Snippet ossec.conf untuk Wazuh Agent di web-server
│   └── configs/
│       ├── modsec-crs/itcorner-exclusions.conf            # Exclusion CRS 920420 (id:100010) untuk upload foto profil (/profile/photo) & bukti bayar
│       └── server-http/itcorner.id/admin-whitelist.conf   # Allowlist /admin (10.10.20.2 & Tailscale 100.64.0.0/10)
├── honeypot/                                              # VM 13 Hybrid Honeypot Sensor (10.10.10.3)
│   ├── docker-compose.yml                                 # Cowrie + OpenCanary (mem_limit 256 MB/container)
│   ├── cowrie/cowrie.cfg
│   ├── opencanary/opencanary.conf
│   └── ufw-anti-pivoting.sh                               # Isolasi egress default-deny + SSH admin 22222
└── scripts/                                               # Skrip CI/CD self-hosted runner & pengujian WAF
    ├── deploy.sh                                          # Candidate port 5051, --network host, --env-file, lockdir & state
    ├── healthcheck.sh                                     # Retry 10x2s (Host: itcorner.id) + rollback berbasis .deploy_state
    └── test_waf_attacks.sh                                # Pengujian /health, /login, host asing, /admin, SQLi, XSS, --dos
```

---

## Catatan Runner CI/CD (`mgmt-server` / `10.10.20.2`)

Job `deploy-production (DMZ 10.10.10.2)` (dipicu manual via `workflow_dispatch` + approval Environment `production`) pada [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) berjalan dengan `working-directory: ./itcorner-id` dan memanggil skrip di folder ini melalui path relatif:
- `bash ../infra/scripts/deploy.sh`
- `bash ../infra/scripts/healthcheck.sh`

Pengujian manual WAF dari Kali (`10.10.60.2`):
```bash
bash infra/scripts/test_waf_attacks.sh https://10.10.10.2
bash infra/scripts/test_waf_attacks.sh https://10.10.10.2 --dos
```
