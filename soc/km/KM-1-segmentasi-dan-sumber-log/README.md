# KM-1 — Segmentasi Jaringan & Sumber Log (`10%`)

**Status:** **~95% (Implementasi selesai, tinggal screenshot aturan firewall OPNsense)**  
**Kriteria Keberterimaan:** Minimal 3 zona jaringan terpisah dengan aturan lintas-zona terdokumentasi + minimal 4 jenis sumber log aktif (Linux, Windows/Web, perangkat jaringan/firewall, aplikasi web).

## Bukti Tersedia di Repositori
- **Diagram Topologi 13 VM (BunkerWeb + VM 13 Hybrid Honeypot):** [`../../../network-config/docs/network/topologi-soc-1.png`](../../../network-config/docs/network/topologi-soc-1.png)
- **Tabel IP & VLSM (7 zona / 13 VM):** [`../../../network-config/docs/network/tabel-ip-vlsm.md`](../../../network-config/docs/network/tabel-ip-vlsm.md)
- **Matriks Aturan Firewall (`E01–HP04`):** [`../../../network-config/docs/network/firewall-rule-matrix.md`](../../../network-config/docs/network/firewall-rule-matrix.md)
- **Tabel Pemetaan 13 Sumber Log:** [`../../docs/threat_matrix_soc.md`](../../docs/threat_matrix_soc.md)

## Sisa Bukti Wajib yang Perlu Dilampirkan
- [ ] Screenshot aturan firewall lintas-zona OPNsense **`fw-edge`** (`10.10.1.1`) & **`fw-internal`** (`10.10.1.2`) (simpan di `screenshots/` atau lampirkan ke Laporan Akhir).
- [ ] Ekspor raw daftar aturan/alias OPNsense (`config.xml` yang sudah di-redact kredensialnya atau ringkasan rule table) ke `raw/`.
