# Dokumentasi Konfigurasi Jaringan & Keamanan (`network-config/`)

**Proyek:** PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id  
**Penanggung Jawab:** Muhammad Danish — Leader, Network Engineer & System Integrator  
**Versi:** 1.1 (Revisi 4) - Desember 2026  
**Status:** Baseline Arsitektur Resmi **RPP Rev.4 (13 VM, 28 vCPU, 36 GB RAM, BunkerWeb WAF, Hybrid Honeypot)**.

Paket ini memuat seluruh rancangan arsitektur jaringan, topologi terbaru, perhitungan VLSM, panduan Dual-Tier OPNsense, Tailscale Subnet Router, matriks aturan firewall (*Least Privilege* + isolasi *anti-pivoting* `HP01–HP04`), dan 6 signature kustom Suricata IDS/IPS (`SID 1000001–1000006`).

---

## 1. Pokok Perubahan Arsitektur RPP Rev.4 (13 VM)

1. **Penambahan VM 13 Hybrid Honeypot Sensor (`10.10.10.3/29`):** Menjalankan container Cowrie (SSH/Telnet) dan OpenCanary (multi-service) pada VLAN 10 DMZ dengan batas memori `<= 512 MB`, SSH admin dipindah ke TCP `22222`, dan isolasi *anti-pivoting* `HP01–HP04` + UFW host.
2. **Migrasi WAF ke BunkerWeb:** Proteksi L7 HTTPS pada `web-server` (`10.10.10.2`) beralih ke **BunkerWeb WAF** (berbasis Nginx TLS dan ModSecurity/OWASP CRS).
3. **Eksekusi Serentak 13 VM (`28 vCPU / 36 GB RAM`):** Seluruh 13 VM dijalankan serentak pada PC Lab 32 GB melalui manajemen memori dinamis VMware, tuning JVM Heap Wazuh Indexer (`6 GB` RAM), dan pembatasan memori container `soc-ir` (`8 GB` RAM) serta Honeypot (`<= 512 MB`).
4. **Perluasan Ruleset Suricata (6 SID):** Menambahkan **`SID 1000005`** (probe/SYN scan ke Honeypot) dan **`SID 1000006`** (deteksi/drop upaya egress/pivoting ilegal dari Honeypot).

---

## 2. Struktur Berkas Paket `network-config/`

- `config/suricata/itcorner-local.rules` — Satu-satunya sumber aturan kustom Suricata (`SID 1000001–1000006`).
- `docs/network/tabel-ip-vlsm.md` — Pembagian 7 zona VLAN, VLSM, & daftar IP 13 VM (aktual lab).
- `docs/network/firewall-rule-matrix.md` — Matriks aturan firewall OPNsense Edge & Internal (termasuk `HP01–HP04` & `H01` Restic TCP `8000`).
- `docs/network/konfigurasi-edge-internal.md` — Panduan konfigurasi antarmuka OPNsense, VLAN 802.1Q, & static return route Tailscale.
- `docs/network/spesifikasi-vm-32gb.md` — Spesifikasi final 13 VM (`28 vCPU, 36 GB RAM`) & strategi optimasi memori serentak.
- `docs/network/rencana-ips-opnsense.md` — Panduan Suricata Netmap inline (`SID 1000001–1000006`).
- `docs/network/suricata-dan-integrasi-soc.md` — Integrasi Suricata (`eve.json`), BunkerWeb WAF, & Honeypot ke Wazuh SIEM.
- `docs/network/topologi-rpp.md` & `topologi-soc-1.png` — Diagram topologi terbaru (BunkerWeb WAF).
- `evidence/network/` — Lembar pencatatan hasil uji lab (`hasil-uji.md`, `uji-kapasitas-32gb.md`, `validasi-paket.md`).
- `scripts/` & `tests/suricata/` — Generator & verifier fixture PCAP offline Suricata.
- `MANIFEST.md` — Daftar checksum SHA-256 integritas paket.
