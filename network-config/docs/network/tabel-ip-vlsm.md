# Tabel IP dan VLSM — Well-Architected SOC 1 (ITCorner.id)

**Versi:** 1.1 (Revisi 4 - Aktual Lab) - Desember 2026  
**Status:** Baseline Arsitektur RPP Rev.4 (**13 VM**, **BunkerWeb WAF**, **Hybrid Honeypot `10.10.10.3`**).

## 1. Pembagian Zona, VLAN, dan Gateway

| Nama Zona | Fungsi Zona | VLAN | Subnet / Prefix | Gateway / Router |
| --- | --- | --- | --- | --- |
| Transit Antar-Firewall | Penghubung Edge dan Internal Firewall. | - | `10.10.1.0/30` | Edge `10.10.1.1`; Internal `10.10.1.2` |
| DMZ (Web/App & Honeypot) | Layanan publik Web/App (BunkerWeb WAF, Flask) & Honeypot Sensor. | 10 | `10.10.10.0/29` | `10.10.10.1` (`fw-edge`) |
| DevOps & Management | Administrasi, GitHub Actions runner, serta AD DS/DNS (`DC01`). | 20 | `10.10.20.0/29` | `10.10.20.1` (`fw-internal`) |
| Server/Data | Database PostgreSQL dan Backup Restic REST (`--append-only`). | 30 | `10.10.30.0/29` | `10.10.30.1` (`fw-internal`) |
| SOC Zone | Pemantauan keamanan (Wazuh SIEM) dan IR (TheHive, Cortex, MISP). | 40 | `10.10.40.0/29` | `10.10.40.1` (`fw-internal`) |
| Internal Client | Endpoint Windows 11 dan Ubuntu Client. | 50 | `10.10.50.0/27` | `10.10.50.1` (`fw-internal`) |
| Security Testing | Kali Linux untuk simulasi serangan terkontrol. | 60 | `10.10.60.0/29` | `10.10.60.1` (`fw-internal`) |
| Tailscale VPN (Tailnet) | Remote administration VPN; Subnet Router pada `fw-edge`. | - | `100.64.0.0/10` | Pool otomatis CGNAT Tailscale |

## 2. Perhitungan VLSM

| Nama Zona | Subnet / Prefix | Netmask | Rentang Host Usable | Broadcast | Kapasitas | Alokasi Baseline | Sisa |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Transit Antar-Firewall | `10.10.1.0/30` | `255.255.255.252` | `10.10.1.1 - 10.10.1.2` | `10.10.1.3` | 2 | 2 | 0 |
| DMZ | `10.10.10.0/29` | `255.255.255.248` | `10.10.10.1 - 10.10.10.6` | `10.10.10.7` | 6 | 3 | 3 |
| DevOps & Management | `10.10.20.0/29` | `255.255.255.248` | `10.10.20.1 - 10.10.20.6` | `10.10.20.7` | 6 | 3 | 3 |
| Server/Data | `10.10.30.0/29` | `255.255.255.248` | `10.10.30.1 - 10.10.30.6` | `10.10.30.7` | 6 | 3 | 3 |
| SOC Zone | `10.10.40.0/29` | `255.255.255.248` | `10.10.40.1 - 10.10.40.6` | `10.10.40.7` | 6 | 3 | 3 |
| Internal Client | `10.10.50.0/27` | `255.255.255.224` | `10.10.50.1 - 10.10.50.30` | `10.10.50.31` | 30 | 3 | 27 |
| Security Testing | `10.10.60.0/29` | `255.255.255.248` | `10.10.60.1 - 10.10.60.6` | `10.10.60.7` | 6 | 2 | 4 |
| Tailscale VPN (Tailnet) | `100.64.0.0/10` | `255.192.0.0` | Pool dinamis Tailscale | - | - | Node admin | Cadangan |

## 3. Daftar IP 13 VM (Final Aktual Lab — RPP Rev.4)

| No | Hostname / Nama VM | Zona | VLAN | IP / Prefix | Gateway | OS Aktual | vCPU | RAM (GB) | Fungsi Utama |
| :-: | :--- | :--- | :-: | :--- | :--- | :--- | :-: | :-: | :--- |
| 01 | `fw-edge` (OPNsense Edge) | Transit / DMZ | - | `10.10.1.1/30` | DHCP Lab | OPNsense (FreeBSD) | 2 | 1 | NAT, Firewall Perimeter, Tailscale Subnet Router, Suricata |
| 02 | `fw-internal` (OPNsense Internal) | Transit / Internal | - | `10.10.1.2/30` | `10.10.1.1` | OPNsense (FreeBSD) | 2 | 1 | Inter-VLAN Routing (VLAN 20–60), Static Return Route, Suricata |
| 03 | `web-server` | DMZ | 10 | `10.10.10.2/29` | `10.10.10.1` | Ubuntu 24.04.3 LTS | 2 | 4 | BunkerWeb WAF (Nginx TLS & ModSecurity/CRS), Flask, Gunicorn, Docker |
| 04 | `honeypot-server` | DMZ | 10 | `10.10.10.3/29` | `10.10.10.1` | Ubuntu 24.04.3 LTS | 2 | 1 | Hybrid Honeypot (Cowrie + OpenCanary); SSH admin TCP `22222` |
| 05 | `mgmt-server` | DevOps & Mgmt | 20 | `10.10.20.2/29` | `10.10.20.1` | Ubuntu 24.04.3 LTS | 2 | 2 | Jumpbox Admin, GitHub Actions Self-Hosted Runner |
| 06 | `DC01` (Windows Server) | DevOps & Mgmt | 20 | `10.10.20.3/29` | `10.10.20.1` | Windows Server 2025 Std Eval | 1 | 2 | Active Directory Domain Services (AD DS) & DNS Internal |
| 07 | `db-server` | Server/Data | 30 | `10.10.30.2/29` | `10.10.30.1` | Ubuntu 24.04.3 LTS | 2 | 2 | PostgreSQL 15 Relational Database |
| 08 | `db-backup` | Server/Data | 30 | `10.10.30.3/29` | `10.10.30.1` | Ubuntu 24.04.3 LTS | 2 | 1 | Restic REST Server mode `--append-only` (TCP `8000`) |
| 09 | `soc-siem` (Wazuh) | SOC Zone | 40 | `10.10.40.2/29` | `10.10.40.1` | Ubuntu 24.04.3 LTS | 2 | 6 | Wazuh Manager, OpenSearch Indexer, Dashboard |
| 10 | `soc-ir` (SOC-IR Stack) | SOC Zone | 40 | `10.10.40.3/29` | `10.10.40.1` | Ubuntu 24.04.3 LTS | 4 | 8 | TheHive, Cortex, MISP (Docker) |
| 11 | `win-client` | Internal Client | 50 | `10.10.50.10/27` | `10.10.50.1` | Windows 11 | 2 | 4 | Client Domain Join (AD DS), Sysmon, Wazuh Agent |
| 12 | `ubuntu-client` | Internal Client | 50 | `10.10.50.20/27` | `10.10.50.1` | Ubuntu Desktop/Lite | 1 | 2 | Endpoint Linux Client |
| 13 | `kali` | Security Testing | 60 | `10.10.60.2/29` | `10.10.60.1` | Kali GNU/Linux Rolling | 4 | 2 | Pengujian penetrasi terkontrol (Nmap, Hydra, uji WAF/Honeypot) |

**Total Alokasi Final (13 VM):** **28 vCPU, 36 GB RAM**. Lihat rincian strategi optimasi memori serentak di [spesifikasi-vm-32gb.md](spesifikasi-vm-32gb.md).
