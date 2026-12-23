# Topologi Acuan RPP Rev.4 (13 VM — BunkerWeb WAF & Hybrid Honeypot)

**Versi:** 1.1 (Revisi 4) - Desember 2026  
**Sumber:** `topologi-soc-1.png` (diperbarui dengan ikon **BunkerWeb WAF**)  
**Status:** Diagram Arsitektur Target Resmi Well-Architected SOC 1.

![Topologi Resmi RPP Rev.4](topologi-soc-1.png)

> **Catatan Visual:** Diagram `topologi-soc-1.png` sudah menampilkan migrasi **BunkerWeb WAF** pada zona DMZ. Untuk kelengkapan 100% RPP Rev.4, ikon **VM 13 Hybrid Honeypot Sensor (`10.10.10.3`, Cowrie + OpenCanary)** perlu ditambahkan ke kotak DMZ pada file sumber draw.io saat finalisasi poster/sidang.

## Keselarasan Arsitektur dengan Baseline 13 VM (RPP Rev.4)

1. **Jumlah Virtual Machine (13 VM):** 12 VM baseline + 1 VM ekstensi **Hybrid Honeypot Sensor (`10.10.10.3`)** pada VLAN 10 DMZ untuk pemenuhan mata kuliah *Dasar Pertahanan Jaringan (Network Defender)*.
2. **Migrasi WAF ke BunkerWeb:** Inspeksi L7 HTTPS ditangani oleh **BunkerWeb WAF** (mengintegrasikan Nginx TLS, ModSecurity, dan OWASP CRS) pada `web-server` (`10.10.10.2`), dengan allowlist `/admin` khusus Tailnet (`100.64.0.0/10`) dan `mgmt-server` (`10.10.20.2`).
3. **Dual-Tier Firewall & Isolasi Anti-Pivoting:**
   - **`fw-edge` (`10.10.1.1`):** NAT/DNAT HTTPS 443, Tailscale Subnet Router, Suricata IDS/IPS, serta aturan `HP01–HP04` untuk isolasi Honeypot.
   - **`fw-internal` (`10.10.1.2`):** Inter-VLAN routing (VLAN 20–60), static return route Tailscale (`100.64.0.0/10` → `10.10.1.1`), dan Suricata IDS/IPS (`SID 1000001–1000006`).
4. **Total Sumber Daya Final Aktual Lab:** **28 vCPU, 36 GB RAM** (eksekusi serentak dengan optimasi memori — lihat [tabel-ip-vlsm.md](tabel-ip-vlsm.md) dan [spesifikasi-vm-32gb.md](spesifikasi-vm-32gb.md)).
