# Justifikasi IaC & Penerapan *Secure-by-Design* (`infra/`)

**Proyek:** PBL-RKS301 — Well-Architected SOC 1 (ITCorner.id)  
**Konteks Penilaian:** RKS-305 DevOps — **`CLO-5` (IaC Selection & Secure-by-Design)** & **`CLO-6` (Monitoring & Capacity)**  
**Acuan Arsitektur:** RPP Rev.4 (13 VM, On-Premise VMware Workstation Pro, PC Lab 32 GB)

---

## 1. Justifikasi Pemilihan Alat IaC & Manajemen Konfigurasi (`CLO-5`)

Tim mengevaluasi tiga pendekatan otomasi infrastruktur untuk lingkungan lab *on-premise* **13 VM di atas VMware Workstation Pro (tanpa ESXi/vCenter dan tanpa cloud API)**:

| Kriteria Evaluasi | Terraform | Ansible | **Declarative Docker Compose + GitOps Bash (Dipilih)** |
| --- | --- | --- | --- |
| Dukungan VMware Workstation Pro lokal | Sangat terbatas (provider komunitas, tidak stabil untuk snapshot/NIC VLAN virtual lokal) | Tidak membuat VM secara native; cocok untuk konfigurasi *guest OS* pasca-provisioning | Native untuk orkestrasi layanan container (`web-server`, `soc-ir`, `honeypot-server`) & deploy aplikasi |
| Overhead belajar & setup di tim semester 3 | Tinggi (state management, HCL, plugin tidak resmi) | Sedang (inventory, SSH key, playbook idempotent) | **Rendah & cepat diaudit** (YAML deklaratif + skrip Bash idempotent di Git) |
| Reproduksibilitas & auditabilitas | Tinggi (state file) | Tinggi (YAML playbook) | **Tinggi untuk layer layanan & konfigurasi** (`docker-compose.yml`, config WAF/Suricata/Wazuh terversi Git, checksum SHA-256 `MANIFEST.md`) |
| Kesesuaian jadwal & beban lab (13 VM / 32 GB) | Tidak sebanding dengan risiko kompatibilitas provider | Kandidat kuat untuk **Fase 2** (migrasi ke Proxmox/Cloud) | **Optimal untuk Fase 1** — zero extra control-plane overhead |

### Keputusan Arsitektur
1. **Layer Virtualisasi & Firewall (VM-01 s.d. VM-13):** Provisioning dilakukan pada VMware Workstation Pro menggunakan **golden template/thin provisioning**; seluruh konfigurasi jaringan, VLAN, alias, dan rule OPNsense diekspor dalam bentuk JSON teredaksi & diikat dengan checksum SHA-256 pada [`../network-config/MANIFEST.md`](../network-config/MANIFEST.md) serta bukti [`../soc/km/KM-1-segmentasi-dan-sumber-log/`](../soc/km/KM-1-segmentasi-dan-sumber-log/).
2. **Layer Layanan & Aplikasi (*Declarative IaC*):**
   - **Honeypot Sensor (VM-04 `10.10.10.3`):** [`honeypot/docker-compose.yml`](./honeypot/docker-compose.yml) + config Cowrie/OpenCanary + [`honeypot/ufw-anti-pivoting.sh`](./honeypot/ufw-anti-pivoting.sh).
   - **SOC-IR Stack (VM-10 `10.10.40.3`):** `docker-compose.yml` TheHive 5.4, Cortex 3.1.1-1, dan MISP 3.0 dengan batas memori (`mem_limit`) deklaratif di `soc/soc-ir/`.
   - **BunkerWeb WAF (VM-03 `10.10.10.2`):** Exclusion ModSecurity CRS & allowlist `/admin` terversi di [`bunkerweb/configs/`](./bunkerweb/configs/) beserta runbook migrasi reproducible.
   - **CD Otomatis Idempotent:** [`scripts/deploy.sh`](./scripts/deploy.sh) (lockdir, kandidat port `5051`, `--env-file` eksternal, pencatatan `.deploy_state`) dan [`scripts/healthcheck.sh`](./scripts/healthcheck.sh) (retry 10×2s `Host: itcorner.id` + rollback otomatis berbasis `.deploy_state`).
3. **Roadmap Fase 2 (Multi-Node / Cloud):** Jika proyek dipindahkan ke hypervisor ber-API (Proxmox VE / ESXi / AWS), **Terraform** direkomendasikan untuk layer provisioning VM/VPC dan **Ansible** untuk *baseline hardening* SSH/NTP/Wazuh Agent secara seragam.

---

## 2. Penerapan *Secure-by-Design* Lintas Layer

| Layer | Kontrol Keamanan yang Diterapkan | Lokasi Artefak / Bukti |
| --- | --- | --- |
| **Jaringan & Isolasi Zona** | 6 VLAN tersegmentasi di dua OPNsense (`fw-edge` + `fw-internal`), default-deny inter-VLAN, DMZ (`10.10.10.2`) hanya menerima port layanan (ICMP diblokir), tanpa NAT port-forward SSH/DB/RDP dari WAN, akses admin hanya via Tailscale. | [`../network-config/evidence/network/hasil-uji.md`](../network-config/evidence/network/hasil-uji.md), `soc/km/KM-1-segmentasi-dan-sumber-log/` |
| **Isolasi Honeypot (*Anti-Pivoting*)** | VM-04 `honeypot-server` (`10.10.10.3`) dibatasi egress default-deny (`HP04`) di firewall & UFW host sehingga penyerang tidak dapat pivot ke VLAN internal; SSH admin dipindah ke port `22222`. | [`honeypot/ufw-anti-pivoting.sh`](./honeypot/ufw-anti-pivoting.sh), [`honeypot/docker-compose.yml`](./honeypot/docker-compose.yml) |
| **Shift-Left CI/CD Pipeline** | Workflow 3-job [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml): (1) Unit & security tests `pytest` (117+ test), **Bandit SAST**, & **`pip-audit` SCA**; (2) Container build & smoke test; (3) Deploy produksi ke DMZ melalui **`self-hosted` runner** (`mgmt-server`) dengan trigger manual `workflow_dispatch` + approval GitHub Environment `production`. | [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml), [`scripts/deploy.sh`](./scripts/deploy.sh), [`scripts/healthcheck.sh`](./scripts/healthcheck.sh) |
| **WAF & Validasi Layer 7** | BunkerWeb `1.6.20` dengan OWASP CRS `v4.30.0`, *strict Host header* (`HTTP 400` untuk akses IP mentah tanpa `Host: itcorner.id`), allowlist `/admin` khusus manajemen/Tailscale, dan exclusion terukur (`id:100010`) untuk upload valid. | [`bunkerweb/configs/`](./bunkerweb/configs/), [`scripts/test_waf_attacks.sh`](./scripts/test_waf_attacks.sh) |
| **Host & Container Hardening** | Akun non-root `danish` di `web-server` **tidak diberi akses `/var/run/docker.sock`** (*least-privilege*; terbukti `permission denied` saat audit); seluruh container `soc-ir` & `honeypot-server` diberi `mem_limit` mencegah *noisy-neighbor* OOM. | [`../network-config/evidence/network/uji-kapasitas-32gb.md`](../network-config/evidence/network/uji-kapasitas-32gb.md) |
| **Secrets Hygiene** | Tidak ada password/API key/token yang di-hardcode di repository. Runtime env dipisah melalui `--env-file` (`chmod 600`), konfigurasi export OPNsense/TheHive diredaksi (`<REDACTED>`), dan secret scan dilakukan sebelum commit. | `soc/km/KM-8-rbac-platform-soc/`, [`scripts/deploy.sh`](./scripts/deploy.sh) |
| **RBAC & Auditabilitas** | Pembagian peran Tier 1 (`read-only`), Tier 2 (`analyst`), dan Tier 3 (`admin`) pada **Wazuh Indexer** & **TheHive 5 Community** dengan pengujian negatif HTTP `403`. | `soc/km/KM-8-rbac-platform-soc/` |
| **Backup & Ketahanan Data** | `db-backup` (`10.10.30.3`) menjalankan Restic REST Server mode **`--append-only`** sehingga host klien yang terkompromi tidak dapat menghapus/mengenkripsi riwayat backup. | [`../network-config/docs/network/spesifikasi-vm-32gb.md`](../network-config/docs/network/spesifikasi-vm-32gb.md) |
| **Integritas Paket Konfigurasi** | Setiap berkas di dalam `network-config/` dilindungi manifest hash SHA-256 yang diverifikasi ulang setelah setiap perubahan. | [`../network-config/MANIFEST.md`](../network-config/MANIFEST.md) |

---

## 3. Monitoring & Kapasitas (`CLO-6`)

Pemantauan operasional dan kapasitas dijalankan pada tiga lapisan terintegrasi:
1. **Telemetri Host & Container Runtime:** Pengukuran berkala CPU, RAM, swap, disk `/`, load average 8 VM Linux + `docker stats --no-stream` 10 container `soc-ir` terdokumentasi di [`../network-config/evidence/network/uji-kapasitas-32gb.md`](../network-config/evidence/network/uji-kapasitas-32gb.md).
2. **SIEM & Retensi Penyimpanan:** Wazuh Dashboard `4.9.2` (4-panel `Dashboard-Operasional-SOC-Tim`, bukti `soc/km/KM-7-notifikasi-dan-visualisasi/`) dengan kebijakan **OpenSearch ISM 7 hari** (`wazuh-alerts-retention-policy`, bukti `soc/km/KM-2-pengumpulan-log-terpusat/`) untuk mencegah *disk flood-stage watermark*.
3. **Alerting & ChatOps Read-Only:** Notifikasi real-time alert Level ≥ 10 melalui `soc/wazuh/custom-telegram.py` (format waktu `Asia/Jakarta` WIB & fallback FIM), serta pengembangan bot interaktif *read-only* Telegram (`itcorner-soc-bot`, branch `telegram_soc_bot`) dengan *systemd hardening* dan metrik CPU/RAM/Disk pada perintah `/status`.
