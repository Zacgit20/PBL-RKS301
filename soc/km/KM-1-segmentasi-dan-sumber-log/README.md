# KM-1 — Segmentasi Jaringan & Sumber Log (`10%`)

**Status:** **100% — Terverifikasi Live (2 Ekspor Redacted JSON OPNsense + 3 Screenshot GUI Lengkap)**  
**Kriteria Keberterimaan:** Minimal 3 zona jaringan terpisah dengan aturan lintas-zona terdokumentasi + minimal 4 jenis sumber log aktif (Linux, Windows/Web, perangkat jaringan/firewall, aplikasi web).

---

## 1. Dokumentasi Arsitektur & Topologi (Repo)
- **Diagram Topologi 13 VM (BunkerWeb + VM 13 Hybrid Honeypot):** [`../../../network-config/docs/network/topologi-soc-1.png`](../../../network-config/docs/network/topologi-soc-1.png)
- **Tabel IP & VLSM (7 zona / 13 VM):** [`../../../network-config/docs/network/tabel-ip-vlsm.md`](../../../network-config/docs/network/tabel-ip-vlsm.md)
- **Matriks Aturan Firewall (`E01–HP04`):** [`../../../network-config/docs/network/firewall-rule-matrix.md`](../../../network-config/docs/network/firewall-rule-matrix.md)
- **Tabel Pemetaan 13 Sumber Log:** [`../../docs/threat_matrix_soc.md`](../../docs/threat_matrix_soc.md)

---

## 2. Ekspor Live OPNsense & Versi Eksak Alat (SOP #2 RKS301)

| Host Firewall | Versi OPNsense | Versi Suricata | VLAN | Alias | Jumlah Rule | Raw JSON (Redacted) |
| :--- | :--- | :--- | :-: | :-: | :-: | :--- |
| **`fw-edge.itcorner.id`** (`10.10.1.1`) | `OPNsense 26.7.7 (amd64)` | `Suricata 8.0.7 RELEASE` | `1` (`vlan0.10` DMZ) | `17` | `34` | [`raw/fw_edge_rules_and_aliases.json`](raw/fw_edge_rules_and_aliases.json) |
| **`fw-internal.itcorner.id`** (`10.10.1.2`) | `OPNsense 26.7 (amd64)` | `Suricata 8.0.6 RELEASE` | `5` (`vlan0.20..60`) | `17` | `56` | [`raw/fw_internal_rules_and_aliases.json`](raw/fw_internal_rules_and_aliases.json) |

*(Catatan: `fw-internal` memuat Floating Rule `seq 4861` **`SOC Containment - Block SOC_BLOCKED_IPS`** yang digunakan pada respons insiden Case `#2`, serta rule isolasi eksplisit ber-logging pada setiap VLAN `20/30/40/50/60`.)*

---

## 3. Bukti Screenshot GUI OPNsense (`screenshots/`)
- **`fw-edge` — VLAN10_DMZ:** [`screenshots/fw_edge_vlan10_dmz_rules.png`](screenshots/fw_edge_vlan10_dmz_rules.png)
- **`fw-internal` — VLAN30_SERVER:** [`screenshots/fw_internal_vlan30_server_rules.png`](screenshots/fw_internal_vlan30_server_rules.png)
- **`fw-internal` — Floating Containment (`SOC_BLOCKED_IPS`):** [`screenshots/fw_internal_floating_soc_blocked_ips.png`](screenshots/fw_internal_floating_soc_blocked_ips.png) *(juga dirujuk di KM-6)*

## Checklist Bukti Wajib
- [x] Screenshot aturan firewall lintas-zona OPNsense **`fw-edge`** (`10.10.1.1`) & **`fw-internal`** (`10.10.1.2`).
- [x] Ekspor raw daftar aturan/alias OPNsense ter-redact (`raw/fw_edge_rules_and_aliases.json` & `raw/fw_internal_rules_and_aliases.json`).
