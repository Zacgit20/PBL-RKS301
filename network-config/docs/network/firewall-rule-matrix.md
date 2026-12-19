# Matriks Aturan Firewall — Well-Architected SOC 1 (ITCorner.id)

**Versi:** 1.1 (Revisi 4) - Desember 2026  
**Penanggung Jawab:** Muhammad Danish — System Integrator & Network Engineer  
**Status:** Baseline Arsitektur RPP Rev.4 (**13 VM**, **BunkerWeb WAF**, **Isolasi Anti-Pivoting Honeypot `HP01–HP04`**).

## Cara Membaca Matriks

Aturan dievaluasi pada antarmuka masuk (*ingress interface*) dengan prinsip *Default Deny* & *Least Privilege*. Trafik lintas satu VLAN yang sama (misalnya `mgmt-server` → `DC01` di VLAN 20, atau `db-server` → `db-backup` di VLAN 30) dibatasi menggunakan firewall host (Windows Firewall / UFW).

| ID | Kontrol / Antarmuka Masuk | Sumber (Source) | Tujuan (Destination) | Protokol & Port | Aksi | Deskripsi & Kebutuhan Operasional |
| --- | --- | --- | --- | --- | --- | --- |
| E01 | Edge / WAN | Internet Publik | WAN IP → `web-server` (`10.10.10.2`) | TCP / 443 | DNAT + PASS | Akses e-commerce publik via HTTPS BunkerWeb WAF (80 → 443). |
| E02 | Edge / WAN | Edge Local (Tailscale) | Koordinasi & Relay Tailscale | UDP / 41641, TCP / 443 | PASS (Outbound) | Control plane Tailscale tanpa port inbound di WAN. |
| E03 | Edge / Tailscale (`tailscale0`) | Admin Terotentikasi (`100.64.0.0/10`) | `web-server` (`10.10.10.2`) | TCP / 443 | PASS | Akses dashboard `/admin` melalui allowlist BunkerWeb WAF. |
| E04 | Edge + Internal | Admin Terotentikasi (`100.64.0.0/10`) | `mgmt-server` (`10.10.20.2`) | TCP / 22 | PASS | Administrasi SSH jarak jauh via Tailscale Subnet Router. |
| D01 | Edge + Internal | `web-server` (`10.10.10.2`) | `db-server` (`10.10.30.2`) | TCP / 5432 | PASS | Koneksi aplikasi Flask/SQLAlchemy ke PostgreSQL. |
| D02 | Edge + Internal | `web-server` (`10.10.10.2`) | `soc-siem` (`10.10.40.2`) | TCP / 1514 | PASS | Pengiriman log BunkerWeb WAF, aplikasi, & event Wazuh. |
| D03 | Edge + Internal | Host belum terdaftar | `soc-siem` (`10.10.40.2`) | TCP / 1515 | PASS | Enrollment Wazuh Agent baru. |
| C01 | Internal + Edge | Client LAN (`10.10.50.0/27`) | `web-server` (`10.10.10.2`) | TCP / 443 | PASS | Akses pengguna internal ke ITCorner.id. |
| M01 | Internal + Edge | `mgmt-server` (`10.10.20.2`) | `web-server` (`10.10.10.2`) | TCP / 22, 443 | PASS | Deployment CI/CD Runner dan health check `/health`. |
| M02 | Host Firewall / VLAN 20 | `mgmt-server` (`10.10.20.2`) | `DC01` (`10.10.20.3`) | TCP / 3389, 5986 | PASS (Host) | Remote administrasi RDP/WinRM hanya dari `mgmt-server`. |
| M03 | Internal / VLAN 20 | `mgmt-server` (`10.10.20.2`) | GUI Firewall (`10.10.1.1`, `10.10.1.2`) | TCP / 443 | PASS | Akses Web GUI OPNsense Edge & Internal. |
| M04 | Internal + Edge | Runner (`10.10.20.2`) | GitHub API / GHCR / PyPI | TCP / 443 | PASS | Egress CI/CD Runner untuk pull/push artefak & image. |
| A01 | Internal / VLAN 50 | `win-client`, `ubuntu-client` | `DC01` (`10.10.20.3`) | TCP / 53, 88, 135, 389, 445, 464, 49152-65535 | PASS | Active Directory: Kerberos, RPC, LDAP, SMB. |
| A02 | Internal / VLAN 50 | `win-client`, `ubuntu-client` | `DC01` (`10.10.20.3`) | UDP / 53, 88, 123, 389, 464 | PASS | DNS internal, Kerberos auth, NTP domain. |
| L01 | Internal / VLAN 20, 30, 50, 60 | Seluruh Wazuh Agent | `soc-siem` (`10.10.40.2`) | TCP / 1514 | PASS | Telemetri log keamanan ke Wazuh Manager. |
| L02 | Internal / VLAN 20, 30, 50, 60 | Agent baru | `soc-siem` (`10.10.40.2`) | TCP / 1515 | PASS | Registrasi Wazuh Agent (`authd`). |
| L03 | Edge + Internal | OPNsense Edge & Internal | `soc-siem` (`10.10.40.2`) | UDP / 514 | PASS | Forwarding syslog filterlog OPNsense ke SIEM. |
| L04 | Internal + Edge | `soc-siem` (`10.10.40.2`) | Telegram Bot API (`api.telegram.org`) | TCP / 443 | PASS | Notifikasi real-time alert Wazuh Level >= 10. |
| N01 | Internal + Edge | Seluruh Host & Firewall | Upstream NTP / Gateway | UDP / 123 | PASS | Sinkronisasi waktu untuk korelasi forensik. |
| T01 | Internal + Edge | `kali` (`10.10.60.2`) | `web-server` (`10.10.10.2`) | TCP / 80, 443 | PASS (Jadwal) | Simulasi serangan web & port scan terkontrol. |
| B01 | Internal / VLAN 60 | `kali` (`10.10.60.2`) | VLAN 20, 30, 40, 50 | Any / Any | BLOCK + LOG | Isolasi host penguji dari zona internal lain. |
| B02 | Internal / VLAN 50 | Client LAN (`10.10.50.0/27`) | DB, Backup, SOC Zone | Any / Any | BLOCK + LOG | Client dilarang langsung mengakses DB/Backup/SOC. |
| B03 | Edge / WAN | Internet Publik | Seluruh Segmen Internal & Mgmt | Any / Any | BLOCK + LOG | *Default Deny* koneksi inbound tak diizinkan. |
| H01 | Host Firewall / VLAN 30 | `db-server` (`10.10.30.2`) | `db-backup` (`10.10.30.3`) | TCP / 8000 | PASS (Host) | Replikasi backup terenkripsi Restic REST Server (`--append-only`). |
| **HP01** | Internal + Edge | `kali` (`10.10.60.2`) | `honeypot-server` (`10.10.10.3`) | TCP / 21, 22, 23, 80, 3306, 3389, 5432, 8080 | PASS (Jadwal) | Simulasi serangan & uji port umpan Cowrie/OpenCanary. |
| **HP02** | Edge + Internal | `mgmt-server` (`10.10.20.2`), Tailnet (`100.64.0.0/10`) | `honeypot-server` (`10.10.10.3`) | TCP / 22222 | PASS | Akses administrasi SSH asli host Honeypot (port 22 milik Cowrie). |
| **HP03** | Edge + Internal | `honeypot-server` (`10.10.10.3`) | `soc-siem` (`10.10.40.2`) | TCP / 1514, 1515 | PASS | Pengiriman log JSON `cowrie.json` & `opencanary.log` ke Wazuh. |
| **HP04** | Edge / DMZ + Host UFW | `honeypot-server` (`10.10.10.3`) | VLAN 20/30/40 (non-Wazuh)/50/60 & WAN | Any / Any | **BLOCK + LOG** | Isolasi ketat *anti-pivoting* & pencegahan egress/serangan balik. |

## Integrasi dengan Suricata IDS/IPS (`SID 1000001–1000006`)

- **SID `1000001`:** Nmap SYN scan menuju `web-server` (`10.10.10.2`).
- **SID `1000002`:** Percobaan brute-force SSH menuju `web-server` (`10.10.10.2:22`).
- **SID `1000003`:** Akses ilegal langsung ke PostgreSQL `10.10.30.2:5432` selain dari `10.10.10.2` (**Inline Drop**).
- **SID `1000004`:** Percobaan SQL Injection (`UNION SELECT`) pada URI HTTP.
- **SID `1000005`:** SYN scan / probe menuju `honeypot-server` (`10.10.10.3`).
- **SID `1000006`:** Upaya egress / pivoting ilegal dari `honeypot-server` (`10.10.10.3`) ke tujuan selain `soc-siem` (`10.10.40.2`).
