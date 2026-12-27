# Laporan Verifikasi Host-Based Firewall `iptables` (Isolasi East-West VLAN 30)

**Tanggal Pengujian:** 26 Desember 2026 (22:04–22:25 WIB)  
**Penanggung Jawab:** Muhammad Danish — System Integrator & Network Engineer  
**Status Keseluruhan:** **7/7 PASS**

---

## Ringkasan Ruang Lingkup

Untuk menutup celah *east-west traffic* intra-VLAN 30 (`10.10.30.0/29`) yang tidak melewati OPNsense `fw-internal`, diterapkan host-based firewall **`iptables` + `iptables-persistent` (`netfilter-persistent`)** pada dua VM non-Docker VLAN 30:

- **`db-server` (`10.10.30.2`, interface `vlan30`):** Hanya mengizinkan `lo`, `ESTABLISHED,RELATED`, SSH `TCP/22` dari `10.10.20.2`, PostgreSQL `TCP/5432` dari `10.10.10.2`, serta ICMP echo-request terbatas (`5/s`, burst `10`) dari `10.10.20.2` dan `10.10.30.1`. Default policy `INPUT/FORWARD DROP`, `OUTPUT ACCEPT`. Log prefix: `IPTABLES-DB-DROP: `.
- **`db-backup` (`10.10.30.3`, interface `vlan30`):** Hanya mengizinkan `lo`, `ESTABLISHED,RELATED`, SSH `TCP/22` dari `10.10.20.2`, Restic REST `TCP/8000` dari `10.10.30.2`, serta ICMP echo-request terbatas (`5/s`, burst `10`) dari `10.10.20.2` dan `10.10.30.1`. Default policy `INPUT/FORWARD DROP`, `OUTPUT ACCEPT`. Log prefix: `IPTABLES-BKP-DROP: `.
- **Proteksi IPv6 Anti-Bypass:** `ip6tables` dikonfigurasi `INPUT/FORWARD DROP`, `OUTPUT ACCEPT` pada kedua server (`rules.v6`).
- **Pengecualian Host Docker:** `web-server` (`10.10.10.2`), `soc-ir` (`10.10.40.3`), dan `honeypot-server` (`10.10.10.3`) tidak dipasang `iptables` manual agar tidak berkonflik dengan chain `DOCKER`/`DOCKER-USER`.

## Hasil Pengujian

| ID | Skenario | Hasil Ringkas | Status |
| --- | --- | --- | --- |
| `HOST-01` | Positif: `web-server` (`10.10.10.2`) → `db-server:5432` | `succeeded!` (`22:06:19 WIB`) | **PASS** |
| `HOST-02` | Positif: `mgmt-server` (`10.10.20.2`) → SSH & ICMP `10.10.30.2`/`30.3` | SSH lancar; ping `0% loss` (`0.580–1.660 ms`) | **PASS** |
| `HOST-03` | Positif: Layanan & Wazuh Agent (`004` & `009`) | Seluruh daemon `active`; kedua agent `Active` di `soc-siem` | **PASS** |
| `HOST-04` | Negatif *East-West*: `db-backup` → `db-server` (`5432`, `22`, ICMP) | `timed out` / `100% loss`; `8 pkts (528 B)` di-DROP & masuk `/var/log/kern.log` (`IPTABLES-DB-DROP:`) | **PASS** |
| `HOST-05` | Negatif *East-West*: `db-server` → `db-backup` (`22`, ICMP vs `8000`) | `22` `timed out`, ICMP `100% loss` (`5 pkts / 348 B` `IPTABLES-BKP-DROP:`); `8000` `Connection refused` (`1 pkt ACCEPT` rule #5 → TCP RST) | **PASS** |
| `HOST-06` | Persistensi: `netfilter-persistent reload` | `15-ip4tables` & `25-ip6tables` reload sukses; chain `INPUT DROP` utuh | **PASS** |
| `HOST-07` | Integrasi Wazuh SIEM (`soc-siem` `10.10.40.2`) | Rules `100134` (L7), `100135` (L7), & `100136` (L10 CRITICAL, `freq=5/60s`, MITRE `T1021`/`T1046`) terpicu live di `alerts.json` | **PASS** |

## Artefak Terkait

- Skrip hardening `db-server`: `database/hardening/iptables-db-server.sh`
- Skrip hardening `db-backup`: `database/hardening/iptables-db-backup.sh`
- Bukti raw lengkap (`/etc/iptables/rules.v4`, `/var/log/kern.log`, counter `iptables`, & JSON alert Wazuh): `database/hardening/evidence-host-iptables-vlan30.md`
- Sinkronisasi rule deteksi Wazuh: `soc/wazuh/local_rules.xml` (`100134`–`100137`)
