# Spesifikasi 13 VM dan Rencana Pemakaian PC Lab 32 GB

**Versi:** 1.1 (Revisi 4 - Aktual Lab) - Desember 2026  
**Penanggung Jawab:** Muhammad Danish - System Integrator & Network Engineer  
**Status:** Baseline Arsitektur RPP Rev.4 (13 VM) & Hasil Konfigurasi Final Lab.

## 1. Keputusan Kapasitas

Infrastruktur **Well-Architected SOC 1 (ITCorner.id)** terdiri atas **13 Virtual Machine** (12 VM baseline ditambah 1 VM ekstensi **Hybrid Honeypot Sensor** pada zona DMZ `10.10.10.3`). Total alokasi virtual hasil penyesuaian final lab adalah **28 vCPU** dan **36 GB RAM**.

Seluruh 13 VM dijalankan secara **serentak** pada PC Lab berspesifikasi RAM 32 GB menggunakan manajemen memori dinamis hypervisor (VMware Workstation), *tuning* JVM Heap Wazuh Indexer, serta pembatasan memori container (`mem_limit`) pada stack SOC-IR dan Honeypot Sensor. Seluruh virtual disk menggunakan format **Thin Provisioning** agar pemakaian ruang penyimpanan aktual host tetap jauh di bawah kapasitas virtual total.

## 2. Rincian Spesifikasi Aktual 13 Virtual Machine

| No. VM | Nama VM / Hostname | Zona Jaringan | VLAN | IP Utama / Prefix | OS Aktual | vCPU | RAM (GB) | Disk (Terpakai / Total) | Fungsi & Keterangan |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01 | `fw-edge` (OPNsense Edge) | Perimeter / Transit / DMZ | - | `10.10.1.1/30` | OPNsense (FreeBSD) | 2 | 1 | Thin | Router Edge, NAT, Tailscale Subnet Router, Suricata IDS/IPS |
| 02 | `fw-internal` (OPNsense Internal) | Transit / Internal | - | `10.10.1.2/30` | OPNsense (FreeBSD) | 2 | 1 | Thin | Inter-VLAN Routing (VLAN 20–60), Static Return Route, Suricata IDS/IPS |
| 03 | `web-server` (Web/App Server) | DMZ | 10 | `10.10.10.2/29` | Ubuntu 24.04.3 LTS | 2 | 4 | `7.4 / 16 GB` | BunkerWeb 1.6.20 Linux Native WAF (ModSecurity/OWASP CRS), Flask, Gunicorn, Docker |
| 04 | `honeypot-server` (Honeypot Sensor) | DMZ | 10 | `10.10.10.3/29` | Ubuntu 24.04.3 LTS | 2 | 1 | `5.9 / 10 GB` | Hybrid Honeypot (Cowrie SSH/Telnet + OpenCanary); container limit `<= 512 MB`; SSH admin port `22222` |
| 05 | `mgmt-server` (Management + Runner) | DevOps & Management | 20 | `10.10.20.2/29` | Ubuntu 24.04.3 LTS | 2 | 2 | `8.3 / 18 GB` | Jumpbox Admin, GitHub Actions Self-Hosted Runner *(disesuaikan dari 4 GB ke 2 GB)* |
| 06 | `DC01` (Windows Server) | DevOps & Management | 20 | `10.10.20.3/29` | Windows Server 2025 Std Eval | 1 | 2 | `26.4 / 62.3 GB` | Active Directory Domain Services (AD DS) & DNS Internal |
| 07 | `db-server` (Database Server) | Server/Data | 30 | `10.10.30.2/29` | Ubuntu 24.04.3 LTS | 2 | 2 | `3.8 / 10 GB` | PostgreSQL 15 Relational Database Server |
| 08 | `db-backup` (Backup Server) | Server/Data | 30 | `10.10.30.3/29` | Ubuntu 24.04.3 LTS | 2 | 1 | `3.3 / 10 GB` | Restic REST Server mode `--append-only` *(disesuaikan dari 2 GB ke 1 GB)* |
| 09 | `soc-siem` (Wazuh SIEM) | SOC Zone | 40 | `10.10.40.2/29` | Ubuntu 24.04.3 LTS | 2 | 6 | `31 / 57 GB` | Wazuh Manager, OpenSearch Indexer, Wazuh Dashboard *(dinaikkan dari 4 GB ke 6 GB)* |
| 10 | `soc-ir` (SOC-IR Stack) | SOC Zone | 40 | `10.10.40.3/29` | Ubuntu 24.04.3 LTS | 4 | 8 | `22 / 97 GB` | TheHive 5.4 (`localfs`), Cortex 3.1.1-1, MISP 3.0 (10 container Docker; aktual ~6.3 GiB) *(disesuaikan dari 12 GB ke 8 GB)* |
| 11 | `win-client` (Windows 11) | Internal Client | 50 | `10.10.50.10/27` | Windows 11 | 2 | 4 | `40–60 GB` *(target)* | Endpoint Client domain join (AD DS), Sysmon, Wazuh Agent |
| 12 | `ubuntu-client` (Ubuntu Client) | Internal Client | 50 | `10.10.50.20/27` | Ubuntu Desktop/Lite | 1 | 2 | `20–32 GB` *(target)* | Endpoint Linux Client untuk pengujian browsing & autentikasi |
| 13 | `kali` (Kali Linux) | Security Testing | 60 | `10.10.60.2/29` | Kali GNU/Linux Rolling | 4 | 2 | `16 / 79 GB` | Host penetrasi terkontrol (Nmap, Nikto, SQLmap, Hydra) |

**Total Alokasi Final (13 VM):** **28 vCPU, 36 GB RAM**.  
*Catatan: Nilai pemakaian aktual di VMware host berada di bawah 32 GB karena penggunaan RAM guest bersifat dinamis dan beberapa container/service dibatasi memorinya.*

---

## 3. Strategi Optimasi Memori Eksekusi Serentak (13 VM)

Sesuai **Tabel 9 RPP Rev.4**, seluruh 13 VM dapat dijalankan secara serentak pada PC Lab 32 GB tanpa pertukaran profil manual melalui pengaturan berikut:

| Komponen / Layer | Konfigurasi Optimasi Memori | Target Dampak |
| --- | --- | --- |
| **Wazuh SIEM (`10.10.40.2`)** | Alokasi RAM 6 GB, *tuning* JVM Heap OpenSearch Indexer terkontrol, dan kebijakan retensi indeks ISM 7 hari | Mencegah tekanan memori (sebelumnya `3.0 / 3.8 GiB` / ~79%) dan lonjakan watermark disk saat seluruh agent aktif serentak |
| **SOC-IR Stack (`10.10.40.3`)** | Alokasi RAM 8 GB + Swap; **TheHive 5.4** (`localfs`, Cassandra 4.1, Elasticsearch 7.17 shared), **Cortex 3.1.1-1**, dan **MISP 3.0** (10 container Docker) dengan `mem_limit` pada `soc/soc-ir/thehive-cortex/docker-compose.yml` & `soc/soc-ir/misp/docker-compose.override.yml` | Konsumsi aktual seluruh stack terverifikasi stabil di **~6.3 GiB** (`6.9 GiB` peak pengujian awal) |
| **Honeypot Sensor (`10.10.10.3`)** | Ubuntu 24.04.3 LTS minimal (1 GB RAM) dengan `mem_limit` 256 MB untuk Cowrie dan 256 MB untuk OpenCanary | Total penggunaan container `<= 512 MB` (`460 MiB` terukur pada pengujian awal) |
| **Management & Backup (`10.10.20.2`, `10.10.30.3`)** | Penyesuaian alokasi RAM sesuai kebutuhan aktual (`mgmt-server` 2 GB, `db-backup` 1 GB) | Membebaskan 3 GB RAM dari beban berlebih untuk dialokasikan ke `soc-siem` (+2 GB) dan cadangan host |
| **VMware Host & Guest (13 VM)** | Disk *thin provisioning*, alokasi memori dinamis hypervisor terkendali, serta server Linux CLI tanpa GUI | Seluruh 13 VM beroperasi serentak stabil pada PC Lab 32 GB tanpa memicu OOM |

---

## 4. Pedoman Manajemen Penyimpanan Disk

1. Gunakan format **Thin Provisioning** pada seluruh virtual disk VMware Workstation agar ruang host hanya terpakai sebesar data nyata.
2. Terapkan kebijakan **Index State Management (ISM)** pada Wazuh Indexer dengan masa retensi 7 hari guna mencegah *flood-stage watermark* 95% (`soc-siem` saat ini terpakai `31 / 57 GB`).
3. Bersihkan log container Docker dan cache build (`docker system prune -f`) secara berkala pada `soc-ir` dan `web-server`.
4. Catat kondisi aktual `win-client` (`10.10.50.10`) dan `ubuntu-client` (`10.10.50.20`) setelah keduanya dinyalakan di lab untuk memperbarui kolom disk terpakai.
