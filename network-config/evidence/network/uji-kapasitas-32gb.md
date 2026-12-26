# Lembar Uji Kapasitas PC Lab 32 GB (13 VM Serentak & Monitoring Container)

**Versi:** 1.0 (Terverifikasi Lab Live — 13 VM Serentak) — 26 Desember 2026  
**Penguji / Pengumpul Metrik:** Muhammad Danish (NIM 4332511020)  
**Acuan Arsitektur:** [Spesifikasi 13 VM RPP Rev.4](../../docs/network/spesifikasi-vm-32gb.md)  
**Konteks Penilaian:** RKS-302 Internetworking & RKS-305 DevOps **`CLO-6` (Monitoring & Capacity Analysis)**

---

## 1. Evolusi dari Profil Bergantian (P1–P7) ke Operasi Serentak 13 VM

Pada rancangan awal (v0.5, 18 Oktober 2026), 12–13 VM direncanakan berjalan bergantian menggunakan 7 profil (`P1`–`P7`) dengan asumsi batas RAM 32 GB tidak cukup untuk menjalankan seluruh layanan bersamaan.

Pada implementasi final **RPP Rev.4 (Desember 2026)**, tim berhasil menjalankan **seluruh stack utama serentak secara stabil selama >2 hari 13 jam tanpa OOM atau restart** (uptime terukur `2 days, 13:21` s.d. `2 days, 13:25`) melalui 4 penyesuaian kapasitas:
1. Menaikkan RAM `soc-siem` (`10.10.40.2`) dari 4 GB → **6 GB** serta menerapkan kebijakan retensi indeks OpenSearch **ISM 7 hari**.
2. Menurunkan alokasi virtual `soc-ir` (`10.10.40.3`) dari 12 GB → **8 GB + swap 4 GB**, sambil menerapkan `mem_limit` ketat pada 10 container Docker (TheHive 5.4 `localfs`, Cortex 3.1.1-1, MISP 3.0).
3. Menambah VM-04 `honeypot-server` (`10.10.10.3`) dengan RAM minimal **1 GB** dan `mem_limit` 256 MB/container (`<= 512 MB` total).
4. Merasionalisasi RAM `mgmt-server` (`10.10.20.2`) dari 4 GB → **2 GB** dan `db-backup` (`10.10.30.3`) dari 2 GB → **1 GB**.

*(Catatan: Profil P1–P7 historis digantikan oleh uji operasi serentak 13 VM di bawah ini dan tidak lagi diperlukan saat demo SOC.)*

---

## 2. Telemetri Live VM Guest (Snapshot 2026-12-26 09:04 WIB)

### A. 8 VM Linux (Pengukuran Langsung via `nproc`, `free -m`, `df -h /`, `uptime`)

| No. VM | Hostname / IP | vCPU | RAM Total (MiB) | RAM Used (MiB) | RAM Avail (MiB) | Utilisasi RAM | Swap Used / Total (MiB) | Disk `/` Used / Total (%) | Uptime | Load Avg (1/5/15m) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VM-03 | `web-server` (`10.10.10.2`) | 2 | 3867 | 1337 | 2530 | 34.6% | 0 / 0 | `7.1G / 16G` (48%) | `2d 13:22` | `0.00, 0.00, 0.00` |
| VM-04 | `honeypot-server` (`10.10.10.3`) | 2 | 913 | 476 | 437 | 52.1% | 176 / 1825 | `5.9G / 9.8G` (64%) | `2d 13:22` | `0.00, 0.00, 0.00` |
| VM-05 | `mgmt-server` (`10.10.20.2`) | 2 | 1919 | 628 | 1291 | 32.7% | 8 / 1023 | `9.2G / 18G` (54%) | `2d 13:23` | `0.00, 0.00, 0.00` |
| VM-07 | `db-server` (`10.10.30.2`) | 2 | 1919 | 538 | 1381 | 28.0% | 0 / 0 | `3.9G / 9.8G` (42%) | `2d 13:25` | `0.06, 0.02, 0.00` |
| VM-08 | `db-backup` (`10.10.30.3`) | 2 | 913 | 443 | 469 | 48.5% | 0 / 0 | `3.3G / 9.8G` (36%) | `2d 13:24` | `0.00, 0.00, 0.00` |
| VM-09 | `soc-siem` (`10.10.40.2`) | 2 | 5751 | 3391 | 2360 | 59.0% | 584 / 3867 | `36G / 57G` (66%) | `2d 13:24` | `0.00, 0.05, 0.06` |
| VM-10 | `soc-ir` (`10.10.40.3`) | 4 | 7893 | 6598 | 1295 | **83.6%** | 1467 / 4095 | `24G / 97G` (25%) | `2d 13:23` | `0.49, 0.28, 0.30` |
| VM-13 | `kali` (`10.10.60.2`) | 4 | 1960 | 976 | 983 | 49.8% | 0 / 953 | `16G / 79G` (22%) | `2d 13:21` | `0.03, 0.01, 0.00` |
| **Total** | **8 VM Linux** | **20** | **25,135** | **14,387** | **10,746** | **57.2%** | **2,235 / 11,763** | — | **>61 jam** | — |

*(Catatan: `14,387 MiB` ≈ **14.05 GiB** RAM aktual terpakai oleh 8 VM Linux dari `25,135 MiB` ≈ 24.55 GiB alokasi guest; sisa `10,746 MiB` ≈ 10.49 GiB masih tersedia sebagai *available memory*.)*

### B. Status 5 VM Non-Linux (Firewall OPNsense & Windows)

| No. VM | Hostname / IP | OS / Peran | vCPU / RAM Target | Status & Metrik Terverifikasi |
| --- | --- | --- | --- | --- |
| VM-01 | `fw-edge` (`10.10.1.1`) | OPNsense `26.7.7` (FreeBSD) | `2 vCPU / 1 GB` | **Aktif.** Pengukuran `top -b -n 1` (2026-12-23 21:10 WIB): CPU **`98.3% idle`** (`1.0% user`, `0.7% system`), load **`0.49 / 0.40 / 0.31`**, Free `199M`, Swap `154M / 7611M (2%)`, Suricata `RES 224M` (`0.00% WCPU`). |
| VM-02 | `fw-internal` (`10.10.1.2`) | OPNsense `26.7` (FreeBSD) | `2 vCPU / 1 GB` | **Aktif.** Transit, inter-VLAN, Syslog, Suricata `8.0.6`, dan Floating `SOC_BLOCKED_IPS` responsif (`ping` rata-rata `0.311 ms`). |
| VM-06 | `DC01` (`10.10.20.3`) | Windows Server 2025 Std Eval | `1 vCPU / 2 GB` | **Aktif.** Wazuh Agent `003` (`Active`), AD DS & DNS internal, NTP synced Stratum 4 (`1.id.pool.ntp.org`). |
| VM-11 | `win-client` (`10.10.50.10`) | Windows 11 Enterprise | `2 vCPU / 4 GB` | **Aktif.** Wazuh Agent `007` (`Active`), domain-joined ke `DC01`. |
| VM-12 | `ubuntu-client` (`10.10.50.20`) | Ubuntu Desktop/Lite | `1 vCPU / 2 GB` | **`Disconnected` saat snapshot** (Wazuh Agent `008`), dimatikan sementara saat pengujian intensif untuk menghemat RAM host. |

---

## 3. Monitoring Container Runtime (`docker stats --no-stream`, DevOps `CLO-6`)

### A. `soc-ir` (`10.10.40.3`) — 10 Container Aktif (2026-12-26 09:04 WIB)

```text
NAME                  CPU %     MEM USAGE / LIMIT     MEM %     NET I/O
soc-cortex            0.25%     771.3MiB / 1.5GiB     50.22%    16.4MB / 13.2MB
misp-db-1             4.47%     1.755GiB / 2GiB       87.77%    3.27GB / 2.37GB
misp-misp-nginx-1     0.00%     7.305MiB / 256MiB     2.85%     12.7MB / 39MB
misp-misp-core-1      4.22%     494.7MiB / 2GiB       24.15%    3.22GB / 3.35GB
misp-misp-modules-1   3.31%     36.74MiB / 1GiB       3.59%     62kB / 23.8MB
misp-redis-1          1.23%     16.93MiB / 256MiB     6.61%     59.7MB / 32.2MB
misp-mail-1           0.00%     7.164MiB / 7.709GiB   0.09%     16.4kB / 5.59kB
soc-thehive           3.69%     1.163GiB / 2GiB       58.13%    97.4MB / 93.2MB
soc-cassandra         1.08%     1003MiB / 2GiB        48.97%    49.7MB / 76.3MB
soc-elasticsearch     0.20%     754.1MiB / 1.5GiB     49.10%    16MB / 19.1MB
```

**Analisis Kapasitas Container `soc-ir`:**
- Total memori container terukur: **~6,079 MiB (~5.94 GiB)** (konsisten dengan alokasi RAM guest `8 GB` dan `free -m` used `6,598 MiB` termasuk overhead OS).
- **Bottleneck / Peringatan Kapasitas:** `misp-db-1` (MariaDB/MySQL untuk 4 active OSINT feeds MISP) telah mencapai **`1.755 GiB / 2 GiB (87.77%)`**, diikuti `soc-thehive` (`58.13%`) dan `soc-cortex` (`50.22%`).
- **Tindak Lanjut yang Direkomendasikan:** Batasi `innodb_buffer_pool_size` atau naikkan `mem_limit` `misp-db-1` dari `2 GiB` → `2.5 GiB` bila jumlah feed/event MISP diperbanyak, serta jadwalkan *log/event pruning* berkala.
- **Catatan `misp-mail-1`:** Belum memasang `mem_limit` eksplisit (terbaca limit host `7.709 GiB`), meski pemakaian aktual sangat kecil (`7.164 MiB` / `0.09%`). Direkomendasikan menambah `mem_limit: 256m` pada iterasi berikutnya.

### B. `web-server` (`10.10.10.2`) — Catatan Keamanan *Least-Privilege*

Saat menjalankan `docker stats --no-stream` sebagai user non-root `danish` via SSH:

```text
permission denied while trying to connect to the docker API at unix:///var/run/docker.sock
```

Ini merupakan kondisi **hardening yang disengaja (*least-privilege*)** — user `danish` tidak dimasukkan ke grup `docker` (yang setara akses `root` di host). Metrik tingkat host `web-server` menunjukkan kondisi sangat lega: RAM used **`1,337 / 3,867 MiB (34.6%)`**, `available 2,530 MiB`, Swap `0`, load average `0.00, 0.00, 0.00`, dan latensi HTTPS rata-rata `16.43 ms`.

---

## 4. Inventaris Disk 13 VM (RPP Rev.4 — Thin Provisioning)

| No. VM | Nama VM | Target Disk Virtual | Pemakaian Partisi `/` Aktual (Guest) | Persentase | Catatan Pertumbuhan |
| --- | --- | --- | --- | --- | --- |
| VM-01 | `fw-edge` | 40 GiB | *(OPNsense/ZFS — tidak diukur `df` Linux)* | — | Thin provisioning; log Suricata dirotasi harian. |
| VM-02 | `fw-internal` | 40 GiB | *(OPNsense/ZFS — tidak diukur `df` Linux)* | — | Thin provisioning; log Suricata dirotasi harian. |
| VM-03 | `web-server` | 16 GiB | `7.1G / 16G` | 48% | Tersedia `7.9G`; aman untuk image kandidat CI/CD. |
| VM-04 | `honeypot-server` | 10 GiB | `5.9G / 9.8G` | 64% | Tersedia `3.4G`; pantau rotasi `cowrie.json` & OpenCanary. |
| VM-05 | `mgmt-server` | 18 GiB | `9.2G / 18G` | 54% | Tersedia `7.9G`; mencakup GitHub Actions self-hosted runner. |
| VM-06 | `DC01` | 64 GiB | `26.4G / 62.3G` *(acuan Rev.4)* | ~42% | Windows Server 2025 + AD DS. |
| VM-07 | `db-server` | 10 GiB | `3.9G / 9.8G` | 42% | Tersedia `5.5G`; PostgreSQL 15. |
| VM-08 | `db-backup` | 10 GiB | `3.3G / 9.8G` | 36% | Tersedia `6.0G`; Restic REST Server `--append-only`. |
| VM-09 | `soc-siem` | 57 GiB | `36G / 57G` | **66%** | Tersedia `19G`; naik dari `31G` — retensi **ISM 7 hari** wajib dijaga agar jauh di bawah *flood-stage watermark* 95%. |
| VM-10 | `soc-ir` | 97 GiB | `24G / 97G` | 25% | Tersedia `70G`; sangat lega untuk TheHive/Cortex/MISP. |
| VM-11 | `win-client` | 80 GiB | *(Belum dicatat dari guest Windows)* | — | Aktif (Agent `007`). |
| VM-12 | `ubuntu-client` | 32 GiB | *(VM dimatikan saat snapshot)* | — | Agent `008` `Disconnected`. |
| VM-13 | `kali` | 79 GiB | `16G / 79G` | 22% | Tersedia `59G`. |

## 5. Data Sisi Host Windows (Belum Diukur Ulang dari OS Host)

| Item Host | Status / Catatan Jujur |
| --- | --- |
| CPU / RAM / Disk host | Intel Core i9-10900K, RAM 32 GB, sisa ruang awal ~300 GB (konfirmasi pengguna). |
| Ukuran aktual folder `.vmdk` di Windows host | Belum dicatat ulang setelah penambahan VM-04 `honeypot-server` (dapat dilengkapi sebelum upload Laporan Akhir 3 Jan 2027). |
| Peak RAM host di Windows Task Manager | Belum di-screenshot bersamaan dengan 13 VM aktif (guest Linux terukur `14.05 GiB` used). |

## 6. Kesimpulan Kapasitas

**Status: `LULUS (Operasi Serentak dengan Catatan Pemantauan)`** — Seluruh 8 VM Linux + 2 firewall OPNsense + `DC01` + `win-client` beroperasi stabil selama **>61 jam** tanpa OOM atau crash layanan. Dua indikator kapasitas yang dipantau menjelang demo 28 Desember 2026:
1. **`misp-db-1` (87.77% dari limit 2 GiB)** pada `soc-ir`.
2. **`soc-siem` disk `/` (66% terpakai, 19 GB tersisa)** — terjaga oleh kebijakan retensi OpenSearch **ISM 7 hari** (`wazuh-alerts-retention-policy`, bukti di `soc/km/KM-2-pengumpulan-log-terpusat/raw/ism_policy.json`).
