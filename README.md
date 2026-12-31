# Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id

[![CI/CD DevSecOps Pipeline](https://img.shields.io/badge/CI%2FCD-GitHub%20Actions-blue?logo=github-actions)](.github/workflows/ci-cd.yml)
[![Architecture](https://img.shields.io/badge/Architecture-Dual--Plane%20%7C%20Defense--in--Depth-blue)](#arsitektur-sistem--topologi-jaringan)
[![Security](https://img.shields.io/badge/Security-BunkerWeb%201.6.20%20%7C%20Suricata%20%7C%20Wazuh%20%7C%20Honeypot-red)](#kontrol-keamanan--devsecops)
[![RPP Baseline](https://img.shields.io/badge/Baseline-RPP%20Rev.4%20(13%20VM)-orange)](#pemetaan-infrastruktur-13-vm--vlsm-rpp-rev4)

Repositori resmi proyek **PBL-RKS301: Well-Architected SOC 1 — Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id** pada Program Studi **Rekayasa Keamanan Siber, Politeknik Negeri Batam**.

Repositori ini diatur dengan pemisahan direktori per domain (*monorepo* bersih): **`itcorner-id/` murni berisi kode aplikasi web Flask**, sementara konfigurasi BunkerWeb 1.6.20 WAF/Honeypot/deploy (`infra/`), SIEM/SOC-IR (`soc/`), database/backup (`database/`), jaringan/OPNsense/Suricata (`network-config/`), dan dokumen resmi (`docs/`) dipisahkan secara rapi.

---

## Identitas & Susunan Tim

| Parameter | Keterangan |
| :--- | :--- |
| **Kode & Judul Proyek** | **PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id** |
| **Program Studi / Institusi** | Rekayasa Keamanan Siber (RKS), Politeknik Negeri Batam |
| **Pengusul / Klien** | **Maidel Fani, S.Pd., M.Kom.** |
| **Manajer Proyek (Manpro)** | **Antoni Haikal, S.ST., M.T.** |
| **Infrastruktur Lab Host** | Lab Gedung TA 10.4 Polibatam (Intel Core i9-10900K, RAM 32 GB) |
| **Target Penyelesaian** | 1 Semester / 14 Minggu (21 Desember 2026) |

| No | NIM | Nama Anggota | Peran Utama | Direktori Utama |
| :-: | :---: | :--- | :--- | :--- |
| 1 | **4332511020** | **Muhammad Danish** | Ketua Tim (PM), Network Engineer & SOC Lead | `network-config/`, `docs/` |
| 2 | **4332511019** | **Afry Zacky Ardiansyahri** | DevSecOps, Security Engineer & Detection Engineer | `infra/`, `.github/` |
| 3 | **4332511023** | **Nur Arsyika Juana** | Security Analyst, SIEM Admin & Incident Responder | `soc/` |
| 4 | **4332501011** | **Alan Fabrian** | Database Administrator (DBA) & Data Security | `database/` |
| 5 | **4332511025** | **Laila Rezky** | Web Developer (Full-Stack) & AppSec Auditor | `itcorner-id/` |

---

## Arsitektur Sistem & Topologi Jaringan

<p align="center">
  <img src="network-config/docs/network/topologi-soc-1.png" alt="Topologi Jaringan Well-Architected SOC 1 (BunkerWeb WAF)" width="850"/>
</p>

Pertahanan berlapis (**Defense-in-Depth**) & arsitektur **Dual-Plane**:
1. **Perimeter & Routing:** Dual firewall OPNsense (`fw-edge` `10.10.1.1` & `fw-internal` `10.10.1.2`), Tailscale Subnet Router (`100.64.0.0/10` + TCP MSS Clamping `1240`), serta Suricata IDS/IPS (`SID 1000001–1000006`).
2. **DMZ WAF & Deception:** **BunkerWeb 1.6.20 Linux Native WAF** (ModSecurity & OWASP CRS, allowlist `/admin`, exclusion upload) pada `web-server` (`10.10.10.2`), serta **Hybrid Honeypot Sensor** (**Cowrie** + **OpenCanary**) pada `honeypot-server` (`10.10.10.3`) dengan isolasi *anti-pivoting* (`HP01–HP04` + UFW `default-deny outgoing`).
3. **Application Layer:** Aplikasi Flask + Gunicorn (`itcorner-id/`), *parameterized query*, sanitasi XSS, validasi upload Pillow/magic bytes.
4. **Database & Backup:** PostgreSQL 15 (`db-server` `10.10.30.2`) dengan `pg_hba.conf` whitelist khusus `10.10.10.2/32`, dan backup terenkripsi AES-256 via Restic REST Server `--append-only` (`db-backup` `10.10.30.3:8000`).
5. **SOC & Incident Response:** Wazuh SIEM (`soc-siem` `10.10.40.2`, 30 rule kustom `100101–100118`, helper `100120–100123`, serta tuning/Suricata/iptables `100130–100137`), integrasi real-time Telegram (`custom-telegram.py`) & TheHive 5 (`custom-w2thive`) untuk `Level >= 10`, serta stack terverifikasi **SOC-IR** (`soc-ir` `10.10.40.3`: TheHive 5.4, Cortex 3.1.1-1, MISP 3.0) lengkap dengan Playbook `TH-01..TH-12`.

---

## Pemetaan Infrastruktur 13 VM & VLSM (RPP Rev.4 — Aktual Lab)

Total alokasi final **13 VM** adalah **28 vCPU & 36 GB RAM**, dijalankan serentak pada PC Lab 32 GB dengan optimasi memori dinamis VMware, tuning JVM Heap Wazuh Indexer, dan batas memori container (`mem_limit`).

| Zona / VLAN | Subnet / CIDR | Hostname & IP | OS Aktual | vCPU / RAM | Peran Utama |
| :--- | :--- | :--- | :--- | :-: | :--- |
| **Transit** | `10.10.1.0/30` | `fw-edge` (`10.10.1.1`)<br>`fw-internal` (`10.10.1.2`) | OPNsense (FreeBSD) | `2 / 1 GB`<br>`2 / 1 GB` | NAT, Firewall Dual-Tier, Tailscale, Suricata IDS/IPS |
| **VLAN 10 — DMZ** | `10.10.10.0/29` | `web-server` (`10.10.10.2`)<br>`honeypot-server` (`10.10.10.3`) | Ubuntu 24.04.3 LTS | `2 / 4 GB`<br>`2 / 1 GB` | BunkerWeb 1.6.20 WAF + Flask/Gunicorn<br>Hybrid Honeypot (Cowrie + OpenCanary, SSH `22222`) |
| **VLAN 20 — DevOps & Mgmt** | `10.10.20.0/29` | `mgmt-server` (`10.10.20.2`)<br>`DC01` (`10.10.20.3`) | Ubuntu 24.04.3 LTS<br>Win Server 2025 Std Eval | `2 / 2 GB`<br>`1 / 2 GB` | Jumpbox Admin & GitHub Runner<br>Active Directory (AD DS) & DNS Internal |
| **VLAN 30 — Server/Data** | `10.10.30.0/29` | `db-server` (`10.10.30.2`)<br>`db-backup` (`10.10.30.3`) | Ubuntu 24.04.3 LTS | `2 / 2 GB`<br>`2 / 1 GB` | PostgreSQL 15 (`5432`)<br>Restic REST Server `--append-only` (`8000`) |
| **VLAN 40 — SOC Zone** | `10.10.40.0/29` | `soc-siem` (`10.10.40.2`)<br>`soc-ir` (`10.10.40.3`) | Ubuntu 24.04.3 LTS | `2 / 6 GB`<br>`4 / 8 GB` | Wazuh Manager, Indexer, Dashboard<br>TheHive 5.4, Cortex 3.1.1, MISP 3.0 (Docker) |
| **VLAN 50 — Internal Client** | `10.10.50.0/27` | `win-client` (`10.10.50.10`)<br>`ubuntu-client` (`10.10.50.20`) | Windows 11<br>Ubuntu Desktop/Lite | `2 / 4 GB`<br>`1 / 2 GB` | Domain Member Workstation + Sysmon/Wazuh<br>Endpoint Linux Client |
| **VLAN 60 — Security Testing** | `10.10.60.0/29` | `kali` (`10.10.60.2`) | Kali GNU/Linux Rolling | `4 / 2 GB` | Simulasi serangan & pentest terkontrol |
| **Tailscale VPN** | `100.64.0.0/10` | Subnet Router (`fw-edge`) | — | — | Akses admin jarak jauh (tanpa port inbound WAN) |

---

## Struktur Direktori Repositori

```text
PBL-RKS301/
├── .github/workflows/ci-cd.yml        # Pipeline CI/CD resmi (Gitleaks, Bandit, pip-audit, Pytest, Trivy, self-hosted deploy)
├── itcorner-id/                       # MURNI aplikasi web Flask (app/, migrations/, scripts/create_admin.py, tests/unit/)
├── database/                          # DBA: erd/, init.sql, init_app_legacy.sql, hardening/pg_hba.conf, backup/backup_restic.sh
├── infra/                             # DevSecOps: bunkerweb/ (1.6.20 Native), honeypot/, scripts/ (deploy, healthcheck, test_waf)
├── soc/                               # SOC: wazuh/ (decoder + 30 rule + Telegram + TheHive), soc-ir/, km/ (KM-1..KM-8), docs/, evidence/
├── network-config/                    # Network: OPNsense, VLSM 13 VM, Firewall E01–HP04, Suricata 6 SID, fixtures, evidence, MANIFEST.md
├── docs/                              # Dokumen resmi: rpp/, laporan/, manual-book/, presentasi/
├── .gitignore
├── PBL-RKS301.code-workspace          # Multi-folder workspace VS Code
└── README.md
```

---

## Kontrol Keamanan & DevSecOps

- **CI/CD Pipeline** (`.github/workflows/ci-cd.yml`):
  - Job `security-and-testing` (`ubuntu-latest`): Gitleaks secret scan, Bandit SAST, `pip-audit` SCA (fail-closed), dan Pytest unit testing (`117+` test).
  - Job `build-and-scan` (`ubuntu-latest`): build Docker image non-root (`--pull`), Trivy image scan (`HIGH,CRITICAL`, `ignore-unfixed: true`, fail-closed), dan verifikasi Environment `production`.
  - Job `deploy-production` (`self-hosted` di `mgmt-server` `10.10.20.2`, manual `workflow_dispatch` + approval): deploy candidate port `5051` via `../infra/scripts/deploy.sh` dan verifikasi/rollback via `../infra/scripts/healthcheck.sh`.
- **Suricata IDS/IPS (`network-config/config/suricata/itcorner-local.rules`):** `SID 1000001–1000006` (SYN scan DMZ, SSH brute-force, direct DB drop, SQLi URI, probe Honeypot, & egress/pivoting Honeypot).
- **Wazuh SIEM (`soc/wazuh/local_rules.xml`):** 30 rule kustom (`100101–100118`, helper `100120–100123`, tuning/Suricata `100130–100133`, dan host iptables VLAN 30 `100134–100137`: BunkerWeb `sid 31333`, brute-force `/login`, SSH, `/admin` 403, FIM uploads, Suricata, AD `DC01`, OPNsense block, Restic violation, Cowrie `100111–100114`, OpenCanary/pivoting `100115–100118`, serta drop east-west VLAN 30).
- **Threat Matrix & Playbooks:** 12 skenario ancaman (`TH-01` s.d. `TH-12`) pada [`soc/docs/threat_matrix_soc.md`](soc/docs/threat_matrix_soc.md) dan [`soc/soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](soc/soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md).

---

## Panduan Cepat per Domain

- **Aplikasi Web (`itcorner-id/`):** lihat [`itcorner-id/README.md`](itcorner-id/README.md)
- **BunkerWeb 1.6.20 WAF, Honeypot & Deploy (`infra/`):** lihat [`infra/README.md`](infra/README.md)
- **Wazuh SIEM, SOC-IR & Playbooks (`soc/`):** lihat [`soc/README.md`](soc/README.md)
- **PostgreSQL & Backup Restic (`database/`):** lihat [`database/README.md`](database/README.md)
- **OPNsense, VLSM & Suricata (`network-config/`):** lihat [`network-config/README.md`](network-config/README.md)
