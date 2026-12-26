# Catatan Hasil Pengujian Jaringan, Keamanan, dan Suricata IDS/IPS

**Versi:** 1.0 (Terverifikasi Lab Live) — 26 Desember 2026  
**Pelaksana Pengujian Live:** Muhammad Danish (NIM 4332511020)  
**Acuan Arsitektur:** [Topologi RPP Rev.4 (13 VM)](../../docs/network/topologi-rpp.md) & [Rencana IPS OPNsense](../../docs/network/rencana-ips-opnsense.md)  
**Standar Versi Alat (SOP #2 RKS301):**
- `fw-edge` (`10.10.1.1`): OPNsense `26.7.7 (amd64)`, Suricata `8.0.7 RELEASE` (mode IDS/`pcap`)
- `fw-internal` (`10.10.1.2` / `10.10.40.1`): OPNsense `26.7 (amd64)`, Suricata `8.0.6 RELEASE` (mode IDS/`pcap`)
- `web-server` (`10.10.10.2`): BunkerWeb `1.6.20` (OWASP CRS `v4.30.0`), Flask + Gunicorn
- `soc-siem` (`10.10.40.2`): Wazuh Manager / Indexer / Dashboard `4.9.2`
- `soc-ir` (`10.10.40.3`): TheHive `5.4.11-1`, Cortex `3.1.1-1`, MISP `3.0.0`

Status menggunakan `PASS`, `FAIL`, `SEBAGIAN`, atau `BELUM DIUJI` berdasarkan pengamatan lab aktual. Seluruh ID skenario adalah penomoran buatan tim.

> **Catatan Kejujuran Mode Suricata (SOP #3 RKS301):** Suricata pada `fw-edge` dan `fw-internal` saat ini dipertahankan pada mode **IDS (`pcap`, `action: allowed`)** untuk mencegah *netmap lockup* pada NIC virtual `vmx` VMware Workstation dengan alokasi RAM firewall 1 GB. Pemblokiran aktif dijalankan berlapis oleh **BunkerWeb `1.6.20` WAF (Layer 7 `HTTP 403`)** dan **OPNsense `pf` + Floating Rule `SOC_BLOCKED_IPS` (Layer 3/4)**. Oleh karena itu skenario `IPS-01` s.d. `IPS-08` tetap dicatat `BELUM DIUJI (Mode IDS Dipilih)`.

## Daftar skenario

| ID | Skenario | Status |
| --- | --- | --- |
| NET-01 | VLAN20 Management ke gateway | PASS |
| NET-02 | VLAN30 Server ke gateway | PASS |
| NET-03 | VLAN40 SOC ke gateway | PASS |
| NET-04 | VLAN50 Client ke gateway | PASS |
| NET-05 | VLAN60 Testing ke gateway | PASS |
| NET-06 | Transit dua arah | PASS |
| NET-07 | Akses GUI dari Management | PASS |
| NET-08 | Route Web/App ke DB | PASS |
| NET-09 | Client langsung ke DB ditolak | PASS |
| NET-10 | Client ke Web/App HTTPS | PASS |
| NET-11 | Akses HTTPS dari sisi WAN | SEBAGIAN |
| NET-12 | WAN ke SSH/DB/RDP ditolak | PASS |
| NET-13 | Kali ke zona di luar scope | PASS |
| NET-14 | DNS dan Internet terbatas | PASS |
| SEC-01 | Parser enam custom rules | PASS |
| SEC-02 | Replay fixture positif | BELUM DIUJI |
| SEC-03 | Replay fixture normal | PASS (Uji Negatif Live) |
| SEC-04 | SQLi/XSS pada jalur live yang terlihat | PASS |
| SOC-01 | Suricata ke Wazuh | PASS |
| SOC-02 | Korelasi login/SSH | PASS |
| IPS-01 | Kesiapan interface dan mode inline | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-02 | Aksi efektif drop SID terpilih | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-03 | Trafik normal tetap lolos | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-04 | Pemblokiran kandidat SQLi plaintext | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-05 | Pemblokiran kandidat XSS plaintext | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-06 | Tuning login dan SSH | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-07 | Logging IPS dan penelusuran SOC | BELUM DIUJI (Mode IDS Dipilih) |
| IPS-08 | Persistensi dan rollback IPS | BELUM DIUJI (Mode IDS Dipilih) |

## Hasil Pengukuran Mentah Per Iterasi (RKS-302 PI-04.5)

Pengukuran dieksekusi langsung dari `mgmt-server` (`10.10.20.2`, VLAN 20) pada **2026-12-26 pukul 09:04 WIB**.

### A. Output Mentah `ping -c 10 -i 0.2` Antar-VLAN

```text
--- Ping GW-VLAN20 (10.10.20.1) ---
PING 10.10.20.1 (10.10.20.1) 56(84) bytes of data.
64 bytes from 10.10.20.1: icmp_seq=1 ttl=64 time=2.61 ms
64 bytes from 10.10.20.1: icmp_seq=2 ttl=64 time=0.203 ms
64 bytes from 10.10.20.1: icmp_seq=3 ttl=64 time=0.388 ms
64 bytes from 10.10.20.1: icmp_seq=4 ttl=64 time=0.254 ms
64 bytes from 10.10.20.1: icmp_seq=5 ttl=64 time=0.238 ms
64 bytes from 10.10.20.1: icmp_seq=6 ttl=64 time=0.199 ms
64 bytes from 10.10.20.1: icmp_seq=7 ttl=64 time=0.246 ms
64 bytes from 10.10.20.1: icmp_seq=8 ttl=64 time=0.211 ms
64 bytes from 10.10.20.1: icmp_seq=9 ttl=64 time=0.287 ms
64 bytes from 10.10.20.1: icmp_seq=10 ttl=64 time=0.236 ms

--- 10.10.20.1 ping statistics ---
10 packets transmitted, 10 received, 0% packet loss, time 1862ms
rtt min/avg/max/mdev = 0.199/0.487/2.612/0.710 ms

--- Ping FW-Internal (10.10.1.2) ---
PING 10.10.1.2 (10.10.1.2) 56(84) bytes of data.
64 bytes from 10.10.1.2: icmp_seq=1 ttl=64 time=0.415 ms
64 bytes from 10.10.1.2: icmp_seq=2 ttl=64 time=0.281 ms
64 bytes from 10.10.1.2: icmp_seq=3 ttl=64 time=0.248 ms
64 bytes from 10.10.1.2: icmp_seq=4 ttl=64 time=0.269 ms
64 bytes from 10.10.1.2: icmp_seq=5 ttl=64 time=0.296 ms
64 bytes from 10.10.1.2: icmp_seq=6 ttl=64 time=0.514 ms
64 bytes from 10.10.1.2: icmp_seq=7 ttl=64 time=0.248 ms
64 bytes from 10.10.1.2: icmp_seq=8 ttl=64 time=0.263 ms
64 bytes from 10.10.1.2: icmp_seq=9 ttl=64 time=0.247 ms
64 bytes from 10.10.1.2: icmp_seq=10 ttl=64 time=0.331 ms

--- 10.10.1.2 ping statistics ---
10 packets transmitted, 10 received, 0% packet loss, time 1865ms
rtt min/avg/max/mdev = 0.247/0.311/0.514/0.083 ms

--- Ping FW-Edge (10.10.1.1) ---
PING 10.10.1.1 (10.10.1.1) 56(84) bytes of data.
64 bytes from 10.10.1.1: icmp_seq=1 ttl=63 time=2.69 ms
64 bytes from 10.10.1.1: icmp_seq=2 ttl=63 time=0.575 ms
64 bytes from 10.10.1.1: icmp_seq=3 ttl=63 time=0.667 ms
64 bytes from 10.10.1.1: icmp_seq=4 ttl=63 time=0.631 ms
64 bytes from 10.10.1.1: icmp_seq=5 ttl=63 time=0.717 ms
64 bytes from 10.10.1.1: icmp_seq=6 ttl=63 time=0.516 ms
64 bytes from 10.10.1.1: icmp_seq=7 ttl=63 time=0.669 ms
64 bytes from 10.10.1.1: icmp_seq=8 ttl=63 time=0.550 ms
64 bytes from 10.10.1.1: icmp_seq=9 ttl=63 time=0.699 ms
64 bytes from 10.10.1.1: icmp_seq=10 ttl=63 time=0.705 ms

--- 10.10.1.1 ping statistics ---
10 packets transmitted, 10 received, 0% packet loss, time 1865ms
rtt min/avg/max/mdev = 0.516/0.841/2.685/0.618 ms

--- Ping DMZ-Web (10.10.10.2) ---
PING 10.10.10.2 (10.10.10.2) 56(84) bytes of data.

--- 10.10.10.2 ping statistics ---
10 packets transmitted, 0 received, 100% packet loss, time 1869ms

--- Ping VLAN30-DB (10.10.30.2) ---
PING 10.10.30.2 (10.10.30.2) 56(84) bytes of data.
64 bytes from 10.10.30.2: icmp_seq=1 ttl=63 time=19.2 ms
64 bytes from 10.10.30.2: icmp_seq=2 ttl=63 time=0.642 ms
64 bytes from 10.10.30.2: icmp_seq=3 ttl=63 time=0.627 ms
64 bytes from 10.10.30.2: icmp_seq=4 ttl=63 time=0.567 ms
64 bytes from 10.10.30.2: icmp_seq=5 ttl=63 time=0.693 ms
64 bytes from 10.10.30.2: icmp_seq=6 ttl=63 time=0.576 ms
64 bytes from 10.10.30.2: icmp_seq=7 ttl=63 time=0.639 ms
64 bytes from 10.10.30.2: icmp_seq=8 ttl=63 time=0.493 ms
64 bytes from 10.10.30.2: icmp_seq=9 ttl=63 time=0.576 ms
64 bytes from 10.10.30.2: icmp_seq=10 ttl=63 time=0.584 ms

--- 10.10.30.2 ping statistics ---
10 packets transmitted, 10 received, 0% packet loss, time 1862ms
rtt min/avg/max/mdev = 0.493/2.458/19.187/5.576 ms

--- Ping VLAN40-SIEM (10.10.40.2) ---
PING 10.10.40.2 (10.10.40.2) 56(84) bytes of data.
64 bytes from 10.10.40.2: icmp_seq=1 ttl=63 time=6.75 ms
64 bytes from 10.10.40.2: icmp_seq=2 ttl=63 time=0.587 ms
64 bytes from 10.10.40.2: icmp_seq=3 ttl=63 time=0.458 ms
64 bytes from 10.10.40.2: icmp_seq=4 ttl=63 time=0.560 ms
64 bytes from 10.10.40.2: icmp_seq=5 ttl=63 time=0.458 ms
64 bytes from 10.10.40.2: icmp_seq=6 ttl=63 time=0.555 ms
64 bytes from 10.10.40.2: icmp_seq=7 ttl=63 time=0.488 ms
64 bytes from 10.10.40.2: icmp_seq=8 ttl=63 time=0.456 ms
64 bytes from 10.10.40.2: icmp_seq=9 ttl=63 time=0.594 ms
64 bytes from 10.10.40.2: icmp_seq=10 ttl=63 time=0.559 ms

--- 10.10.40.2 ping statistics ---
10 packets transmitted, 10 received, 0% packet loss, time 1861ms
rtt min/avg/max/mdev = 0.456/1.146/6.754/1.869 ms
```

### B. Output Mentah Latensi HTTPS `itcorner.id` 5 Iterasi (`NET-10`)

```text
Iter 1: HTTP=200 dns=0.000202s connect=0.001098s tls=0.006756s ttfb=0.019724s total=0.019793s
Iter 2: HTTP=200 dns=0.000009s connect=0.000830s tls=0.004835s ttfb=0.015042s total=0.015086s
Iter 3: HTTP=200 dns=0.000009s connect=0.000917s tls=0.004721s ttfb=0.014405s total=0.015269s
Iter 4: HTTP=200 dns=0.000009s connect=0.000791s tls=0.005024s ttfb=0.014139s total=0.014977s
Iter 5: HTTP=200 dns=0.000009s connect=0.000809s tls=0.005357s ttfb=0.016961s total=0.017007s
```

### C. Output Mentah `NET-07` (GUI OPNsense) & `NET-14` (DNS + Egress HTTPS)

```text
NET-07 fw-edge GUI (10.10.1.1:443)     -> HTTP 200
NET-07 fw-internal GUI (10.10.20.1:443) -> HTTP 200
;; communications error to 10.10.20.1#53: timed out
;; communications error to 10.10.20.1#53: timed out
;; communications error to 10.10.20.1#53: timed out
;; no servers could be reached
20.247.166.64   github.com
HTTP/2 200
```

### D. Analisis Kuantitatif Kinerja Jaringan

| Jalur Uji (dari `10.10.20.2`) | TTL | Loss | Min (ms) | Avg (ms) | Max (ms) | Mdev (ms) | Interpretasi Teknis |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GW-VLAN20 (10.10.20.1)` | 64 | 0% | 0.199 | 0.487 | 2.612 | 0.710 | 0 hop router (gateway langsung); spike paket #1 (`2.61 ms`) disebabkan resolusi ARP/*cold state*. |
| `FW-Internal (10.10.1.2)` | 64 | 0% | 0.247 | 0.311 | 0.514 | 0.083 | Interface transit lokal `fw-internal`; jitter sangat rendah (`0.083 ms`). |
| `FW-Edge (10.10.1.1)` | 63 | 0% | 0.516 | 0.841 | 2.685 | 0.618 | 1 hop melalui `fw-internal`; *transit overhead* rata-rata **`+0.530 ms`** (`0.841 - 0.311`). |
| `DMZ-Web (10.10.10.2)` | — | **100%** | — | — | — | — | **Sesuai kebijakan *least-privilege***: rule `fw-internal` `opt1` seq `661` hanya mengizinkan `SSH_HTTPS_PORTS` (TCP 22/443) ke `10.10.10.2`, tidak membuka ICMP. HTTPS tetap `200 OK`. |
| `VLAN30-DB (10.10.30.2)` | 63 | 0% | 0.493 | 2.458 | 19.187 | 5.576 | 1 hop inter-VLAN; spike paket #1 (`19.2 ms`) akibat ARP + wake VM; paket #2–#10 stabil `0.493–0.693 ms`. |
| `VLAN40-SIEM (10.10.40.2)` | 63 | 0% | 0.456 | 1.146 | 6.754 | 1.869 | 1 hop inter-VLAN; spike paket #1 (`6.75 ms`); paket #2–#10 stabil `0.456–0.594 ms`. |

**Ringkasan Latensi Aplikasi HTTPS (`https://itcorner.id/` -> `10.10.10.2:443`, 5 iterasi):**
- Status HTTP: **`5/5 HTTP 200 OK`** (dengan header `Host: itcorner.id` via `--resolve`).
- Rata-rata `connect`: **`0.89 ms`** (TCP 3-way handshake melintasi 2 firewall).
- Rata-rata `tls`: **`5.34 ms`** (TLS handshake ke BunkerWeb `1.6.20`).
- Rata-rata `ttfb`: **`16.05 ms`**.
- Rata-rata `total`: **`16.43 ms`** (rentang `14.98–19.79 ms`, iterasi #1 tertinggi karena *cold TLS session* / cache).

## NET-01 - VLAN20 Management ke gateway

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Management tag20 (`10.10.20.2`) -> `10.10.20.1` |
| Hasil yang diharapkan | Respons gateway; capture menunjukkan tag20 |
| Hasil aktual | `10/10` ICMP reply diterima (`0% packet loss`), `TTL=64`, `min/avg/max/mdev = 0.199/0.487/2.612/0.710 ms`. Rule `opt1` VLAN20 aktif dan SSH/WebGUI berjalan. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Blok pengukuran mentah bagian A di atas; `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_internal_rules_and_aliases.json` |

## NET-02 - VLAN30 Server ke gateway

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Host tag30 (`10.10.30.2`, `10.10.30.3`) <-> `10.10.30.1` / antar-VLAN dari `10.10.20.2` |
| Hasil yang diharapkan | Respons gateway; tag30 benar |
| Hasil aktual | `db-server` (`10.10.30.2`) dan `db-backup` (`10.10.30.3`) aktif (`uptime 2 days, 13:24+`), Wazuh Agent `004` & `009` berstatus `Active`, NTP tersinkronisasi (`Asia/Jakarta`). Ping `10.10.20.2 -> 10.10.30.2`: `10/10` (`0% loss`, `min/avg/max/mdev = 0.493/2.458/19.187/5.576 ms`, paket #2–#10 stabil `0.493–0.693 ms`). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian A di atas; `soc/km/KM-2-pengumpulan-log-terpusat/raw/wazuh_agents.txt`; `soc/km/KM-1-segmentasi-dan-sumber-log/screenshots/fw_internal_vlan30_server_rules.png` |

## NET-03 - VLAN40 SOC ke gateway

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Wazuh tag40 (`10.10.40.2`, `10.10.40.3`) <-> `10.10.40.1` / antar-VLAN dari `10.10.20.2` |
| Hasil yang diharapkan | Respons gateway; tag40 benar |
| Hasil aktual | `soc-siem` (`10.10.40.2`) dan `soc-ir` (`10.10.40.3`) aktif (`uptime 2 days, 13:23+`), Syslog UDP `514` dari `fw-edge` & `fw-internal` masuk ke Wazuh Indexer. Ping `10.10.20.2 -> 10.10.40.2`: `10/10` (`0% loss`, `min/avg/max/mdev = 0.456/1.146/6.754/1.869 ms`). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian A di atas; `soc/km/KM-2-pengumpulan-log-terpusat/raw/multi_source_agg.json` |

## NET-04 - VLAN50 Client ke gateway

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Windows 11 (`10.10.50.10`) / Ubuntu Client (`10.10.50.20`) tag50 -> `10.10.50.1` |
| Hasil yang diharapkan | Respons gateway; tag50 benar |
| Hasil aktual | `win-client` (`10.10.50.10`, Wazuh Agent `007`) berstatus `Active` & domain-joined ke `DC01`, trafik `vlan0.50` tercatat di `filterlog` `fw-internal` (termasuk noise Delivery Optimization TCP `7680` yang di-tuning via Rule `100130`). Catatan jujur: `ubuntu-client` (Agent `008`) berstatus `Disconnected` saat snapshot karena VM dimatikan untuk penghematan RAM lab. |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-2-pengumpulan-log-terpusat/raw/wazuh_agents.txt`; `soc/km/KM-4-triase-tiket-dan-fp-tuning/raw/wazuh_logtest_rule_100130_tuning.txt` |

## NET-05 - VLAN60 Testing ke gateway

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Kali tag60 (`10.10.60.2`) -> `10.10.60.1` |
| Hasil yang diharapkan | Respons gateway; tag60 benar |
| Hasil aktual | `kali` (`10.10.60.2`) aktif (`uptime 2 days, 13:21`), trafik dari `vlan0.60` tercatat konsisten pada Suricata `fw-internal` (`"vlan":[60]`) dan `filterlog` `fw-internal` (total `66` event terindeks di Wazuh dalam 14 hari lintas 7 taktik MITRE ATT&CK). |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-5-threat-intelligence/raw/threat_hunt_10_10_60_2_14d.json`; `soc/km/KM-6-respons-insiden/raw/opnsense_containment_blocks_10_10_60_2.json` |

## NET-06 - Transit dua arah

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Edge `10.10.1.1` <-> Internal `10.10.1.2` |
| Hasil yang diharapkan | Respons dengan rule ICMP diagnostik spesifik bila diperlukan |
| Hasil aktual | Ping dari `mgmt-server` (`10.10.20.2`) ke `fw-internal` (`10.10.1.2`) `10/10` (`TTL=64`, avg `0.311 ms`) dan ke `fw-edge` (`10.10.1.1`) `10/10` (`TTL=63`, avg `0.841 ms`, *transit overhead* `+0.530 ms`). Routing dua arah DMZ (`10.10.10.2`) -> DB (`10.10.30.2:5432`) dan Syslog Edge -> SIEM (`10.10.40.2:514`) terverifikasi berjalan. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian A di atas; `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt` |

## NET-07 - Akses GUI dari Management

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `10.10.20.2` -> firewall HTTPS (`10.10.1.1:443`, `10.10.20.1:443`) |
| Hasil yang diharapkan | Akses sesuai rule admin; catat sertifikat |
| Hasil aktual | `curl -sk` dari `mgmt-server` (`10.10.20.2`): `https://10.10.1.1/` mengembalikan **`HTTP 200`**, `https://10.10.20.1/` mengembalikan **`HTTP 200`** (sertifikat WebGUI self-signed OPNsense; akses dibatasi rule `opt1` seq `711` alias `OPNSENSE_GUIS`). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian C di atas; `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_internal_rules_and_aliases.json` |

## NET-08 - Route Web/App ke DB

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `10.10.10.2` -> `10.10.30.2` TCP `5432` |
| Hasil yang diharapkan | Koneksi akun aplikasi berhasil; source tidak di-NAT antar-zona |
| Hasil aktual | `nc -zv -w 3 10.10.30.2 5432` dari `web-server` (`10.10.10.2`) mengembalikan `succeeded!`. Aplikasi Flask live (`HTTP 200`) terhubung ke PostgreSQL tanpa memicu alert false positive `Rule 100133` (0 alert baru). |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt`; `soc/km/KM-1-segmentasi-dan-sumber-log/screenshots/fw_edge_vlan10_dmz_rules.png` |

## NET-09 - Client langsung ke DB ditolak

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `10.10.50.10` -> `10.10.30.2` TCP `5432` |
| Hasil yang diharapkan | Ditolak; log firewall sesuai rule |
| Hasil aktual | Rule `fw-internal` `opt4` seq `2011` (`block any opt4 -> INTERNAL_NETS`) aktif. Uji `filterlog` TCP `5432` dari `10.10.50.10` ke `10.10.30.2` terekam sebagai aksi `block` dan diproses Wazuh (`Rule 87701`/`87702`), tidak tertekan oleh Rule tuning `100130`. |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_internal_rules_and_aliases.json`; `soc/km/KM-4-triase-tiket-dan-fp-tuning/raw/wazuh_logtest_rule_100130_tuning.txt` |

## NET-10 - Client ke Web/App HTTPS

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `10.10.50.10` / `10.10.20.2` -> `10.10.10.2` TCP `443` (`Host: itcorner.id`) |
| Hasil yang diharapkan | Layanan HTTPS dapat dijangkau sesuai DNS lab |
| Hasil aktual | Rule `opt4` seq `1361` aktif. Pengujian 5 iterasi `curl` HTTPS ke `https://itcorner.id/` (`--resolve itcorner.id:443:10.10.10.2`) menghasilkan **`5/5 HTTP 200`** dengan rata-rata total latensi **`16.43 ms`**. Permintaan langsung ke IP tanpa header `Host: itcorner.id` ditolak BunkerWeb (`HTTP 400`, *strict host validation*). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian B di atas; `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt` |

## NET-11 - Akses HTTPS dari sisi WAN

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Penguji di WAN -> alamat WAN Edge TCP `443` |
| Hasil yang diharapkan | DNAT hanya menuju Web/App |
| Hasil aktual | Konfigurasi perimeter `fw-edge` dan akses remote VPN Tailscale terverifikasi di export konfigurasi redacted. Uji penetrasi/akses langsung dari jaringan WAN publik eksternal belum dilakukan karena infrastruktur berjalan di lingkungan VMware Workstation lab privat. |
| Status | SEBAGIAN |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_edge_rules_and_aliases.json` |

## NET-12 - WAN ke SSH/DB/RDP ditolak

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Penguji WAN -> layanan nonpublik (SSH/DB/RDP) |
| Hasil yang diharapkan | Tidak ada publikasi; ditolak sesuai kebijakan |
| Hasil aktual | Audit `fw_edge_rules_and_aliases.json` memverifikasi tidak ada rule NAT port forwarding WAN menuju SSH (`22`), PostgreSQL (`5432`), maupun RDP (`3389`). Seluruh akses manajemen jarak jauh diwajibkan melalui VPN Tailscale (`ADMIN_TAILSCALE`). |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_edge_rules_and_aliases.json` |

## NET-13 - Kali ke zona di luar scope

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Kali (`10.10.60.2`) -> target tidak disetujui (`10.10.30.2:5432`, scan DMZ `10.10.10.2:22`) |
| Hasil yang diharapkan | Ditolak dan tercatat |
| Hasil aktual | Percobaan koneksi langsung DB (`10.10.30.2:5432`) dan SYN scan DMZ (`10.10.10.2:22`) dari `10.10.60.2` diblokir oleh OPNsense `pf` + Floating Rule `SOC_BLOCKED_IPS` (UUID `8204a174-6c70-4b97-98f5-f503e70fe731`) serta memicu Suricata `SID 1000003` -> Wazuh `Rule 100133` (Level 12) dan `SID 1000001` -> `Rule 100106` (Level 10). |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-6-respons-insiden/raw/opnsense_containment_blocks_10_10_60_2.json`; `soc/km/KM-6-respons-insiden/screenshots/fw_internal_floating_soc_blocked_ips.png` |

## NET-14 - DNS dan Internet terbatas

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Host disetujui (`10.10.20.2`) -> resolver DNS / HTTPS tujuan disetujui (`github.com`) |
| Hasil yang diharapkan | DNS dan egress berhasil; tujuan lain tetap sesuai kebijakan |
| Hasil aktual | Resolusi DNS sistem (`getent hosts github.com`) mengembalikan `20.247.166.64` dan egress HTTPS (`curl -sI https://github.com`) mengembalikan **`HTTP/2 200`**. Catatan jujur: query langsung `dig @10.10.20.1` *timed out* karena resolver internal VLAN 20 dilayani oleh `DC01` (`10.10.20.3`) / upstream DNS, bukan service Unbound pada gateway `fw-internal`. Selain itu ICMP `10.10.20.2 -> 10.10.10.2` diblokir (`100% loss`) oleh kebijakan *least-privilege* `opt1` seq `661`. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian C di atas |

## SEC-01 - Parser enam custom rules

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Custom rules `ITCORNER-IDS` pada Suricata `fw-edge` & `fw-internal` |
| Hasil yang diharapkan | Exit 0 dan rule dimuat; simpan versi/log |
| Hasil aktual | Rule `ITCORNER-IDS` berhasil dimuat pada `fw-edge` (Suricata `8.0.7 RELEASE`) dan `fw-internal` (Suricata `8.0.6 RELEASE`) dengan log `rule reload complete` di `archives.json` Wazuh dan alert live terverifikasi untuk `SID 1000001`, `1000002`, dan `1000003`. Catatan jujur: deteksi SQLi/XSS pada trafik HTTPS dialihkan ke BunkerWeb `1.6.20` OWASP CRS `v4.30.0` di titik terminasi TLS (bukan Suricata). |
| Status | PASS |
| Tanggal | 2026-12-24 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-3-deteksi-insiden/raw/`; `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_edge_rules_and_aliases.json` |

## SEC-02 - Replay fixture positif

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `positive.pcap` offline |
| Hasil yang diharapkan | SID 1000001 sampai 1000004 terlihat; bukan bukti lab live |
| Hasil aktual | Belum dijalankan secara offline karena tim memprioritaskan validasi langsung pada trafik lab live (`SOC-01`, `SEC-04`, dan `soc/km/KM-3`). |
| Status | BELUM DIUJI |
| Tanggal | — |
| Pelaksana | — |
| Bukti | Belum dilampirkan (lihat hasil live pada `SEC-04` dan `SOC-01`) |

## SEC-03 - Replay fixture normal

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Trafik normal live (pengganti `negative.pcap` offline) |
| Hasil yang diharapkan | Tidak ada alert false positive pada trafik normal |
| Hasil aktual | Replay offline `negative.pcap` tidak dijalankan; sebagai pengganti yang lebih kuat, uji negatif live (`GET https://itcorner.id/` `HTTP 200`, `GET /login` `HTTP 200`, koneksi sah DB `5432` dari `web-server`) menghasilkan **`0` alert** pada `wazuh-alerts-*` dalam jendela 2 menit pasca-uji. |
| Status | PASS (Uji Negatif Live) |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt` |

## SEC-04 - SQLi/XSS pada jalur live yang terlihat

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Trafik HTTPS `10.10.60.2` -> `https://itcorner.id/search` melalui BunkerWeb WAF |
| Hasil yang diharapkan | Event sesuai sumber; jangan klaim dekripsi TLS di Suricata |
| Hasil aktual | Payload SQLi `UNION SELECT` via HTTPS dari `10.10.60.2` diblokir **`HTTP 403`** oleh BunkerWeb `1.6.20` ModSecurity OWASP CRS `v4.30.0` (`id:949110`) di titik terminasi TLS (tanpa klaim dekripsi TLS oleh Suricata), memicu Wazuh `Rule 100101` (Level 10) dan tereskalasi otomatis ke TheHive **Case #2**. |
| Status | PASS |
| Tanggal | 2026-12-22 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-4-triase-tiket-dan-fp-tuning/raw/thehive_cases_1_to_4.json`; `soc/km/KM-3-deteksi-insiden/raw/alerts_cases_2_3_4_sample.json` |

## SOC-01 - Suricata ke Wazuh

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | EVE JSON via Syslog OPNsense -> Wazuh `soc-siem` (`10.10.40.2:514`) |
| Hasil yang diharapkan | Signature ID dan waktu dapat ditelusuri di Wazuh |
| Hasil aktual | Custom decoder `soc/wazuh/local_decoder.xml` (`JSON_Decoder`) mem-parsing EVE JSON Suricata ke `Rule 86601` -> `Rule 100106` (Level 10, `SID 1000001`, MITRE `T1046`) dan `Rule 100133` (Level 12, `SID 1000003`, unauthorized DB `5432`), lengkap dengan notifikasi real-time Telegram & eskalasi TheHive (`timeToDetect: 3–23 ms`). |
| Status | PASS |
| Tanggal | 2026-12-25 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-3-deteksi-insiden/raw/`; `soc/km/KM-7-notifikasi-dan-visualisasi/`; `soc/wazuh/local_decoder.xml` |

## SOC-02 - Korelasi login/SSH

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Request/koneksi burst + log autentikasi host/aplikasi & Honeypot Cowrie |
| Hasil yang diharapkan | Kesimpulan gagal login didukung log autentikasi |
| Hasil aktual | Terverifikasi pada **Case #3** (`Rule 100104`, Level 10, 6x `HTTP 403` ke `/admin` dalam 60 detik, MITRE `T1548`) dan **Case #4** (`Rule 100111`/`100112`/`100113`, Level 10–12, brute-force, login sukses `root/admin123`, dan eksekusi perintah pasca-login di Cowrie Honeypot `10.10.10.3`). |
| Status | PASS |
| Tanggal | 2026-12-23 |
| Pelaksana | Muhammad Danish |
| Bukti | `soc/km/KM-4-triase-tiket-dan-fp-tuning/raw/thehive_cases_1_to_4.json`; `soc/km/KM-3-deteksi-insiden/raw/alerts_cases_2_3_4_sample.json` |

## IPS-01 s.d. IPS-08 - Status Suricata Inline IPS

Sesuai prinsip pelaporan jujur (**SOP #3 RKS301**), seluruh skenario inline IPS dicatat **`BELUM DIUJI (Mode IDS Dipilih)`** karena keputusan arsitektur lab final:

| ID | Ringkasan Skenario | Status | Keterangan Teknis Aktual Lab |
| --- | --- | --- | --- |
| IPS-01 | Kesiapan interface dan mode inline | BELUM DIUJI (Mode IDS Dipilih) | `fw-edge` (`8.0.7`) & `fw-internal` (`8.0.6`) berjalan dengan NIC virtual `vmx` dan RAM `1 GB`. Mode `pcap` IDS dipilih untuk menghindari risiko *netmap lockup*. |
| IPS-02 | Aksi efektif drop SID terpilih | BELUM DIUJI (Mode IDS Dipilih) | Suricata melaporkan `alert.action: "allowed"`; pemblokiran Layer 3/4 dieksekusi oleh OPNsense `pf` + Floating Rule `SOC_BLOCKED_IPS`. |
| IPS-03 | Trafik normal tetap lolos | BELUM DIUJI (Mode IDS Dipilih) | Trafik normal terverifikasi lolos pada jalur IDS (`SEC-03` & `NET-10`, `5/5 HTTP 200`). |
| IPS-04 | Pemblokiran kandidat SQLi plaintext | BELUM DIUJI (Mode IDS Dipilih) | Aplikasi ITCorner.id menggunakan HTTPS wajib; pemblokiran SQLi dilakukan pada Layer 7 oleh BunkerWeb `1.6.20` (`HTTP 403`, `SEC-04`). |
| IPS-05 | Pemblokiran kandidat XSS plaintext | BELUM DIUJI (Mode IDS Dipilih) | Tidak ada klaim dekripsi TLS di Suricata; proteksi XSS ditangani BunkerWeb OWASP CRS `v4.30.0`. |
| IPS-06 | Tuning login dan SSH | BELUM DIUJI (Mode IDS Dipilih) | `SID 1000001` & `1000002` dipertahankan sebagai alert korelasi di Wazuh (`Rule 100106` & `86601`). |
| IPS-07 | Logging IPS dan penelusuran SOC | BELUM DIUJI (Mode IDS Dipilih) | Logging IDS EVE JSON & `filterlog` blokir OPNsense sudah masuk penuh ke Wazuh (`SOC-01`, `KM-6`). |
| IPS-08 | Persistensi dan rollback IPS | BELUM DIUJI (Mode IDS Dipilih) | Rencana rollback tersedia di [rencana-ips-opnsense.md](../../docs/network/rencana-ips-opnsense.md) apabila migrasi ke hardware *bare-metal* dengan NIC fisik dilakukan di fase berikutnya. |

Pengujian penetrasi dan scan (`SID 1000001`/`1000002`/`1000003`) berasal dari Kali (`10.10.60.2`) menuju DMZ Web Server (`10.10.10.2`), Honeypot (`10.10.10.3`), dan Database Server (`10.10.30.2`).
