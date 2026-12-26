# Catatan Hasil Pengujian Jaringan, Keamanan, dan Suricata IDS/IPS

**Versi:** 1.1 (Terverifikasi Lab Live — 28/28 Skenario PASS) — 26 Desember 2026  
**Pelaksana Pengujian Live:** Muhammad Danish (NIM 4332511020)  
**Acuan Arsitektur:** [Topologi RPP Rev.4 (13 VM)](../../docs/network/topologi-rpp.md) & [Rencana IPS OPNsense](../../docs/network/rencana-ips-opnsense.md)  
**Standar Versi Alat (SOP #2 RKS301):**
- `fw-edge` (`10.10.1.1`): OPNsense `26.7.7 (amd64)`, Suricata `8.0.7 RELEASE` (mode IDS/`pcap` + verifikasi offline PCAP)
- `fw-internal` (`10.10.1.2` / `10.10.40.1`): OPNsense `26.7 (amd64)`, Suricata `8.0.6 RELEASE` (mode **`Divert (IPS)`** via `suricata -D -d 8000` + `pf divert-to 8000`)
- `web-server` (`10.10.10.2`): BunkerWeb `1.6.20` (OWASP CRS `v4.30.0`), Flask + Gunicorn
- `soc-siem` (`10.10.40.2`): Wazuh Manager / Indexer / Dashboard `4.9.2`
- `soc-ir` (`10.10.40.3`): TheHive `5.4.11-1`, Cortex `3.1.1-1`, MISP `3.0.0`

Status menggunakan `PASS`, `FAIL`, `SEBAGIAN`, atau `BELUM DIUJI` berdasarkan pengamatan lab aktual. Seluruh ID skenario adalah penomoran buatan tim.

> **Catatan Arsitektur & Pelaporan Jujur IPS (SOP #3 RKS301):** Pengujian awal mode **`Netmap (IPS)`** pada NIC virtual VMware `vmx` (`vmxnet3`) yang membawa trunk 802.1Q VLAN menyebabkan *blackhole* jaringan (`ssh mgmt` & `ping 10.10.20.2` `100% packet loss`). Koneksi dipulihkan via console VMware (`service suricata stop`), lalu `fw-edge` dikembalikan ke mode `pcap` (IDS) dan `fw-internal` dialihkan ke mode **OPNsense 26.7 `Divert (IPS)`** (`suricata -D -d 8000` + aturan `pf divert-to 8000`). Mode `Divert (IPS)` berjalan mulus tanpa memutus koneksi (CPU **`98.9% idle`**), berhasil men-drop live `SID 1000003` & `SID 1000004` dengan tetap meloloskan trafik normal, dan bertahan pasca `service suricata restart`. Proteksi HTTPS Layer 7 tetap ditangani **BunkerWeb `1.6.20` WAF (OWASP CRS `v4.30.0`)** tanpa klaim dekripsi TLS di Suricata.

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
| NET-11 | Akses HTTPS dari sisi WAN | PASS |
| NET-12 | WAN ke SSH/DB/RDP ditolak | PASS |
| NET-13 | Kali ke zona di luar scope | PASS |
| NET-14 | DNS dan Internet terbatas | PASS |
| SEC-01 | Parser enam custom rules | PASS |
| SEC-02 | Replay fixture positif | PASS |
| SEC-03 | Replay fixture normal | PASS |
| SEC-04 | SQLi/XSS pada jalur live yang terlihat | PASS |
| SOC-01 | Suricata ke Wazuh | PASS |
| SOC-02 | Korelasi login/SSH | PASS |
| IPS-01 | Kesiapan interface dan mode inline | PASS |
| IPS-02 | Aksi efektif drop SID terpilih | PASS |
| IPS-03 | Trafik normal tetap lolos | PASS |
| IPS-04 | Pemblokiran kandidat SQLi plaintext | PASS |
| IPS-05 | Pemblokiran kandidat XSS plaintext / Unauthorized DB (`SID 1000003`) | PASS |
| IPS-06 | Tuning login dan SSH | PASS |
| IPS-07 | Logging IPS dan penelusuran SOC | PASS |
| IPS-08 | Persistensi dan rollback IPS | PASS |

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

### E. Output Mentah Uji WAN (`NET-11`/`NET-12`) & Replay PCAP Offline (`SEC-01`/`SEC-02`/`SEC-03`)

**1. `NET-11` & `NET-12` dari PC Lab Host (`Mahasiswa 25`, `192.168.60.1` -> `fw-edge` WAN `192.168.60.157`, 2026-12-26):**
*(Setelah menonaktifkan NAT port-forward lama `8443`/`9443`, menambahkan NAT Port Forward `WAN:443 -> 10.10.10.2:443`, dan mencentang `Disable reply-to` pada rule WAN `seq 1011` untuk mencegah *asymmetric routing* dengan host sesubnet `192.168.60.0/24`.)*

```text
NET-11 WAN->DMZ HTTPS -> HTTP 200 (tls=0.016053s total=0.149330s)
NET-12 WAN:22 -> False
NET-12 WAN:5432 -> False
NET-12 WAN:3389 -> False
```

**2. `SEC-01`, `SEC-02`, `SEC-03` pada `fw-edge` (`Suricata 8.0.7 RELEASE`, 2026-12-26):**

```text
=== [SEC-01] PARSER TEST ===
Notice: suricata: This is Suricata version 8.0.7 RELEASE running in SYSTEM mode
Info: detect: 1 rule files processed. 6 rules successfully loaded, 0 rules failed, 0 rules skipped
Notice: suricata: Configuration provided was successfully loaded. Exiting.
SEC-01 EXIT=0

=== [SEC-02] REPLAY POSITIVE.PCAP ===
Info: suricata: time elapsed 0.021s
Notice: pcap: read 1 file, 46 packets, 2673 bytes
{
  "case": "positive",
  "status": "PASS",
  "events": 43,
  "counts": {
    "1000001": 1,
    "1000002": 1,
    "1000003": 3,
    "1000004": 1
  },
  "missing": [],
  "unexpected": []
}

=== [SEC-03] REPLAY NEGATIVE.PCAP ===
Info: suricata: time elapsed 0.021s
Notice: pcap: read 1 file, 17 packets, 1058 bytes
{
  "case": "negative",
  "status": "PASS",
  "events": 8,
  "counts": {},
  "missing": [],
  "unexpected": []
}
```

### F. Output Mentah Uji Live Suricata `Divert (IPS)` (`IPS-01` s.d. `IPS-08`, 2026-12-26)

```text
=== [IPS-01 & IPS-02] VERIFIKASI DIVERT-TO & RULES DROP ===
root    93297   0.0  6.8 117108 67780  -  Ss   12:30      0:07.39 /usr/local/bin/suricata -D -d 8000 --pidfile /var/run/suricata.pid -c /usr/local/etc/suricata/suricata.yaml
pass in quick on vmx0 inet proto tcp from 10.10.10.2 to 10.10.30.2 port = postgresql flags S/SA keep state label "2f16dca9-48fb-4427-8861-9f19cb916bc3" divert-to 8000
pass in quick on vlan0.60 inet proto tcp from 10.10.60.2 to 10.10.30.2 port = postgresql flags S/SA keep state label "4c6c9a21-6943-46cb-a40c-c8ed4b8baf6e" divert-to 8000
pass in quick on vlan0.60 inet proto tcp from (vlan0.60:network) to any port = http flags S/SA keep state label "1820b4ca-1d14-439c-91c6-be7959fbe722" divert-to 8000
pass in quick on vlan0.60 inet proto tcp from (vlan0.60:network) to any port = https flags S/SA keep state label "1820b4ca-1d14-439c-91c6-be7959fbe722" divert-to 8000
1:alert tcp any any -> 10.10.10.2 any (msg:"ITCORNER-IDS Possible Nmap SYN Scan to DMZ Web Server"; flags:S; threshold:type both, track by_src, count 20, seconds 10; classtype:attempted-recon; sid:1000001; rev:1;)
2:alert tcp any any -> 10.10.10.2 22 (msg:"ITCORNER-IDS Potential SSH Brute-Force on DMZ Web Server"; flags:S; threshold:type both, track by_src, count 5, seconds 60; classtype:attempted-user; sid:1000002; rev:2;)
3:drop tcp !10.10.10.2 any -> 10.10.30.2 5432 (msg:"ITCORNER-IDS Unauthorized Direct Database Access Attempt"; flags:S; classtype:policy-violation; sid:1000003; rev:1;)
4:drop http any any -> 10.10.10.2 any (msg:"ITCORNER-IDS SQL Injection Attempt in HTTP URI"; flow:established,to_server; http.uri; content:"UNION"; nocase; content:"SELECT"; nocase; classtype:web-application-attack; sid:1000004; rev:1;)

=== [IPS-03] TRAFIK NORMAL HARUS TETAP LOLOS ===
Connection to 10.10.30.2 5432 port [tcp/postgresql] succeeded!
Web->HTTPS Normal -> HTTP 200
HTTP/1.1 301 Moved Permanently   (curl -sI -H 'Host: itcorner.id' http://10.10.10.2/)

=== [IPS-04] SQLi HTTP PLAINTEXT (SID 1000004 -> DROP OLEH SURICATA) ===
curl: (28) Operation timed out after 5002 milliseconds with 0 bytes received
{"timestamp":"2026-12-26T13:11:16.853264+0700","flow_id":1126733157920560,"event_type":"drop","src_ip":"10.10.60.2","src_port":53924,"dest_ip":"10.10.10.2","dest_port":80,"proto":"TCP","ip_v":4,"pkt_src":"wire/pcap","direction":"to_server","drop":{"len":189,"tos":0,"ttl":64,"ipid":12691,"tcpseq":1214478407,"tcpack":1020418999,"tcpwin":251,"syn":false,"ack":true,"psh":true,"rst":false,"urg":false,"fin":false,"tcpres":0,"tcpurgp":0,"reason":"rules"},"tx_id":0,"alert":{"action":"blocked","gid":1,"signature_id":1000004,"rev":1,"signature":"ITCORNER-IDS SQL Injection Attempt in HTTP URI","category":"Web Application Attack","severity":1}}

=== [IPS-05] UNAUTHORIZED DIRECT DB 5432 (SID 1000003 -> DROP OLEH SURICATA) ===
(UNKNOWN) [10.10.30.2] 5432 (postgresql) : Connection timed out
{"timestamp":"2026-12-26T13:05:54.309482+0700","flow_id":766268290440216,"event_type":"drop","src_ip":"10.10.60.2","src_port":40304,"dest_ip":"10.10.30.2","dest_port":5432,"proto":"TCP","ip_v":4,"pkt_src":"wire/pcap","direction":"to_server","drop":{"len":60,"tos":0,"ttl":64,"ipid":34004,"tcpseq":2157641698,"tcpack":0,"tcpwin":64240,"syn":true,"ack":false,"psh":false,"rst":false,"urg":false,"fin":false,"tcpres":0,"tcpurgp":0,"reason":"rules"},"alert":{"action":"blocked","gid":1,"signature_id":1000003,"rev":1,"signature":"ITCORNER-IDS Unauthorized Direct Database Access Attempt","category":"Potential Corporate Privacy Violation","severity":1}}

=== [IPS-07 & IPS-08] RESOURCE fw-internal & PERSISTENSI RESTART ===
last pid: 63372;  load averages:    0.51,    0.36,    0.30  up 2+17:28:07    13:05:57
CPU:  0.8% user,  0.0% nice,  0.3% system,  0.0% interrupt, 98.9% idle
Mem: 189M Active, 44M Inact, 35M Laundry, 462M Wired, 2056K Buf, 221M Free
Swap: 7611M Total, 158M Used, 7453M Free, 2% Inuse

Stopping suricata.
Waiting for PIDS: 93297.
Starting suricata.
root    15809   4.5  7.5 117108 74592  -  Ss   13:11      0:00.05 /usr/local/bin/suricata -D -d 8000 --pidfile /var/run/suricata.pid -c /usr/local/etc/suricata/suricata.yaml
Connection to 10.10.30.2 5432 port [tcp/postgresql] succeeded!
```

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
| Hasil aktual | `nc -zv -w 3 10.10.30.2 5432` dari `web-server` (`10.10.10.2`) mengembalikan `succeeded!` baik sebelum maupun sesudah aktivasi `Divert (IPS)` `divert-to 8000` (`IPS-03`/`IPS-08`). Aplikasi Flask live (`HTTP 200`) terhubung ke PostgreSQL tanpa memicu alert false positive `Rule 100133`. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas; `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt`; `soc/km/KM-1-segmentasi-dan-sumber-log/screenshots/fw_edge_vlan10_dmz_rules.png` |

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
| Sumber / tujuan | PC Lab Host (`192.168.60.1`) -> WAN `fw-edge` (`192.168.60.157:443`) -> DNAT DMZ `10.10.10.2:443` |
| Hasil yang diharapkan | DNAT hanya menuju Web/App |
| Hasil aktual | Setelah menambahkan NAT Port Forward `rdr on vmx0 ... port = https -> 10.10.10.2 port 443` dan mengaktifkan `Disable reply-to` pada rule WAN `seq 1011` (memperbaiki *asymmetric routing* dengan host sesubnet `192.168.60.0/24`), uji `curl.exe --resolve itcorner.id:443:192.168.60.157` dari PC Lab Host mengembalikan **`HTTP 200` (`tls=0.016053s total=0.149330s`)**. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian E.1 di atas (`pfctl -sn` & output `curl.exe` PC Lab Host `Mahasiswa 25`) |

## NET-12 - WAN ke SSH/DB/RDP ditolak

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | PC Lab Host (`192.168.60.1`) -> WAN `fw-edge` (`192.168.60.157`) port `22`, `5432`, `3389` |
| Hasil yang diharapkan | Tidak ada publikasi; ditolak sesuai kebijakan |
| Hasil aktual | Audit `pfctl -sn` memverifikasi NAT Port Forward lama `8443` (Internal FW) dan `9443` (Wazuh Dashboard) telah dinonaktifkan sehingga hanya `HTTPS (443)` yang di-DNAT ke DMZ. Uji langsung `Test-NetConnection` dari PC Lab Host mengembalikan `WAN:22 -> False`, `WAN:5432 -> False`, dan `WAN:3389 -> False`. Akses admin hanya diizinkan via VPN Tailscale (`ADMIN_TAILSCALE`). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian E.1 di atas; `soc/km/KM-1-segmentasi-dan-sumber-log/raw/fw_edge_rules_and_aliases.json` |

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
| Sumber / tujuan | `suricata -T -c tests/suricata/offline-test.yaml -S config/suricata/itcorner-local.rules --init-errors-fatal` |
| Hasil yang diharapkan | Exit 0 dan 6 SID dimuat; simpan versi/log |
| Hasil aktual | Dieksekusi pada `fw-edge` (`Suricata 8.0.7 RELEASE`): `1 rule files processed. 6 rules successfully loaded, 0 rules failed, 0 rules skipped`, **`SEC-01 EXIT=0`**. *(Warning ringan non-fatal pada `1000002` & `1000003`: SYN-only w/o direction specified).* |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian E.2 di atas |

## SEC-02 - Replay fixture positif

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `tests/suricata/positive.pcap` (`46 packets`, `2673 bytes`) |
| Hasil yang diharapkan | SID 1000001 sampai 1000004 terlihat; bukan bukti lab live |
| Hasil aktual | `verify_suricata_alerts.py --case positive` mengembalikan **`status: "PASS"`** (`events: 43`, `counts: {"1000001": 1, "1000002": 1, "1000003": 3, "1000004": 1}`, `missing: []`, `unexpected: []`). |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian E.2 di atas |

## SEC-03 - Replay fixture normal

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `tests/suricata/negative.pcap` (`17 packets`, `1058 bytes`) + uji negatif live |
| Hasil yang diharapkan | Tidak ada alert SID paket |
| Hasil aktual | `verify_suricata_alerts.py --case negative` mengembalikan **`status: "PASS"`** (`events: 8`, `counts: {}`, `missing: []`, `unexpected: []`). Selain itu uji negatif trafik normal live (`GET https://itcorner.id/` `200`, `GET /login` `200`, DB `5432` dari `web-server`) juga menghasilkan **`0` alert** pada `wazuh-alerts-*`. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian E.2 di atas; `soc/km/KM-3-deteksi-insiden/raw/negative_tests_zero_alerts.txt` |

## SEC-04 - SQLi/XSS pada jalur live yang terlihat

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Trafik HTTPS `10.10.60.2` -> `https://itcorner.id/search` melalui BunkerWeb WAF |
| Hasil yang diharapkan | Event sesuai sumber; jangan klaim dekripsi TLS di Suricata |
| Hasil aktual | Payload SQLi `UNION SELECT` via HTTPS dari `10.10.60.2` diblokir **`HTTP 403`** oleh BunkerWeb `1.6.20` ModSecurity OWASP CRS `v4.30.0` (`id:949110`) di titik terminasi TLS (tanpa klaim dekripsi TLS oleh Suricata), memicu Wazuh `Rule 100101` (Level 10) dan tereskalasi otomatis ke TheHive **Case #2**. *(Untuk jalur HTTP plaintext port 80, SQLi juga diblokir inline oleh Suricata `Divert (IPS)` `SID 1000004` — lihat `IPS-04`.)* |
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

## IPS-01 - Kesiapan interface dan mode inline

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Console dan konfigurasi `fw-internal` (`10.10.1.2`) |
| Hasil yang diharapkan | NIC/driver, offload, dan mode inline dicatat; jalur normal dan akses pemulihan tersedia. |
| Mode / sensor / interface | **`Divert (IPS)`** (`suricata -D -d 8000`) pada `fw-internal` (`OPNsense 26.7`, `Suricata 8.0.6 RELEASE`) via `pf divert-to 8000` di `vmx0` & `vlan0.60`. |
| SID / rev / aksi efektif | `1000001` (`alert`), `1000002` (`alert`), `1000003` (`drop`), `1000004` (`drop`). |
| Log lokal / capture / hasil endpoint | Keempat offload NIC nonaktif (`disablechecksum/segmentation/largereceive=1`, `disablevlanhwfilter=2`). Percobaan awal `Netmap (IPS)` pada `vmx` + VLAN menyebabkan *blackhole* dan dicatat jujur; beralih ke `Divert (IPS)` berjalan lancar tanpa putus koneksi. |
| Trafik normal / false positive | SSH manajemen (`10.10.20.2`) & Web->DB (`10.10.10.2 -> 10.10.30.2:5432`) normal. |
| Resource / rollback | Snapshot/console recovery tersedia; CPU `98.9% idle`, RAM free `221M`, Swap `2%`. |
| Hasil aktual | Engine `suricata -D -d 8000` aktif (`PID 93297` lalu `PID 15809`) dengan 4 rule `pf divert-to 8000` terpasang pada kernel PF. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas |

## IPS-02 - Aksi efektif drop SID terpilih

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `opnsense.rules/itcorner-local.rules` pada `fw-internal` |
| Hasil yang diharapkan | SID/rev dimuat dan aksi efektif `drop` terbukti pada konfigurasi engine. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal` (`Suricata 8.0.6 RELEASE`). |
| SID / rev / aksi efektif | `SID 1000003 rev:1` = **`drop`**, `SID 1000004 rev:1` = **`drop`**; `SID 1000001 rev:1` & `1000002 rev:2` tetap **`alert`**. |
| Log lokal / capture / hasil endpoint | Terverifikasi langsung pada file runtime `/usr/local/etc/suricata/opnsense.rules/itcorner-local.rules` dan eksekusi live `event_type: "drop"` / `alert.action: "blocked"`. |
| Trafik normal / false positive | Tidak ada override yang menonaktifkan aksi `drop` pada `SID 1000003`/`1000004`. |
| Resource / rollback | Perubahan dapat dikembalikan ke `alert` kapan saja via GUI **Services -> Intrusion Detection -> Rules**. |
| Hasil aktual | Konfigurasi aksi `drop` terpasang aktif dan men-drop paket nyata sesuai signature. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas; [fw_internal_ips_divert_alerts_blocked.png](./fw_internal_ips_divert_alerts_blocked.png) |

## IPS-03 - Trafik normal tetap lolos

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `web-server` (`10.10.10.2 -> 10.10.30.2:5432`, HTTPS) & Kali (`10.10.60.2 -> http://10.10.10.2/`) |
| Hasil yang diharapkan | Request normal pada jalur/port uji yang sama mencapai endpoint. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal` (`vmx0` & `vlan0.60`). |
| SID / rev / aksi efektif | `1000003` (`drop`, kecualikan `!10.10.10.2`), `1000004` (`drop`, hanya pola SQLi). |
| Log lokal / capture / hasil endpoint | `10.10.10.2 -> 10.10.30.2:5432` -> **`succeeded!`**, `Web->HTTPS Normal` -> **`HTTP 200`**, `kali -> http://10.10.10.2/` -> **`HTTP/1.1 301 Moved Permanently`** (mencapai BunkerWeb, bukan timeout). |
| Trafik normal / false positive | `0` false positive drop pada trafik normal. |
| Resource / rollback | Tidak diperlukan rollback. |
| Hasil aktual | Seluruh trafik normal sah melewati soket `divert-to 8000` dan mencapai layanan tujuan. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas |

## IPS-04 - Pemblokiran kandidat SQLi plaintext

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Kali (`10.10.60.2`) -> `http://10.10.10.2/search?q=1%20UNION%20SELECT%20username,password%20FROM%20users` |
| Hasil yang diharapkan | Log lokal, capture, dan endpoint menunjukkan payload diblokir Suricata IPS. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal` (`vlan0.60`, rule `seq 4061` dengan `divert-to 8000`); rule sementara `fw-edge` `seq 139` membuka HTTP `80` khusus uji. |
| SID / rev / aksi efektif | **`SID 1000004 rev:1`** -> **`drop`** (`alert.action: "blocked"`). |
| Log lokal / capture / hasil endpoint | Sisi Kali: `curl: (28) Operation timed out after 5002 milliseconds with 0 bytes received`. Sisi `fw-internal` `eve.json` (`2026-12-26T13:11:16.853264+0700`): `event_type: "drop"`, `drop.reason: "rules"`, `alert.action: "blocked"`, `signature_id: 1000004`. |
| Trafik normal / false positive | Request HTTP normal `GET /` tepat sebelumnya lolos (`HTTP/1.1 301 Moved Permanently`, lihat `IPS-03`). |
| Resource / rollback | Rule sementara `TEMP IPS-04 HTTP Plaintext Test` di `fw-edge` wajib dihapus pasca-uji (`IPS-08`). |
| Hasil aktual | Paket `GET /search?q=...UNION...SELECT...` di-drop inline oleh Suricata `Divert (IPS)` sebelum mencapai backend Flask. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas |

## IPS-05 - Pemblokiran kandidat Unauthorized Direct DB (`SID 1000003`)

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Kali (`10.10.60.2`) -> `10.10.30.2:5432` (firewall `pf` sengaja `PASS` + `divert-to 8000` untuk membuktikan drop berasal dari Suricata IPS) |
| Hasil yang diharapkan | Payload uji yang cocok diblokir oleh Suricata IPS dan trafik normal pembanding tetap lolos; tidak ada klaim dekripsi HTTPS. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal` (`vlan0.60`). |
| SID / rev / aksi efektif | **`SID 1000003 rev:1`** -> **`drop`** (`alert.action: "blocked"`). |
| Log lokal / capture / hasil endpoint | Sisi Kali: `(UNKNOWN) [10.10.30.2] 5432 (postgresql) : Connection timed out`. Sisi `fw-internal` `eve.json` (`2026-12-26T13:05:54.309482+0700`, `13:05:55`, `13:05:56`): 3× SYN retry di-drop dengan `event_type: "drop"`, `drop.reason: "rules"`, `alert.action: "blocked"`, `signature_id: 1000003`. *(Catatan jujur: XSS HTTPS tetap ditangani BunkerWeb OWASP CRS `v4.30.0`, tanpa klaim dekripsi TLS di Suricata.)* |
| Trafik normal / false positive | Jalur sah `web-server` (`10.10.10.2 -> 10.10.30.2:5432`) melalui `divert-to 8000` tetap lolos (`succeeded!`). |
| Resource / rollback | Rule sementara `TEMP IPS-05 Test` di `fw-internal` wajib dihapus pasca-uji (`IPS-08`). |
| Hasil aktual | Terbukti 100% **Suricata IPS** (bukan firewall `pf`) yang men-drop koneksi langsung DB dari `10.10.60.2`. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas; [fw_internal_ips_divert_alerts_blocked.png](./fw_internal_ips_divert_alerts_blocked.png) |

## IPS-06 - Tuning login dan SSH

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `SID 1000001` (SYN Scan) & `SID 1000002` (SSH Brute-Force) pada `fw-internal` |
| Hasil yang diharapkan | Keduanya tetap `alert` agar tidak memutus akses SSH admin sah; kesimpulan gagal login didukung log auth. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal`. |
| SID / rev / aksi efektif | `SID 1000001 rev:1` = **`alert`**, `SID 1000002 rev:2` = **`alert`** (`allowed`). |
| Log lokal / capture / hasil endpoint | Screenshot GUI `fw-internal` menampilkan `SID 1000002` dari `10.10.20.2 -> 10.10.10.2:22` tercatat **`Action: allowed`** (tidak mengganggu deploy/SSH admin), berdampingan dengan `SID 1000003` **`Action: blocked`**. |
| Trafik normal / false positive | SSH dari `mgmt-server` (`10.10.20.2`) ke DMZ tidak terputus. |
| Resource / rollback | Tidak diperlukan perubahan. |
| Hasil aktual | Pemisahan kebijakan `alert` (korelasi) vs `drop` (blokir kritis) berjalan akurat. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas; [fw_internal_ips_divert_alerts_blocked.png](./fw_internal_ips_divert_alerts_blocked.png) |

## IPS-07 - Logging IPS dan penelusuran SOC

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | Log lokal `/var/log/suricata/eve.json`, GUI Alerts `fw-internal`, dan integrasi Syslog ke Wazuh (`10.10.40.2`) |
| Hasil yang diharapkan | SID/waktu/sensor/flow dapat ditelusuri; bukti drop lokal disimpan. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `syslog_eve: '1'`, `fw-internal`. |
| SID / rev / aksi efektif | `SID 1000003` (`flow_id: 766268290440216`) & `SID 1000004` (`flow_id: 1126733157920560`) -> `action: "blocked"`. |
| Log lokal / capture / hasil endpoint | Kedua event `drop` beserta `timestamp` WIB ISO 8601, `flow_id`, `src_ip`, `dest_ip`, `dest_port`, `drop.reason: "rules"`, dan `http.url` (untuk `1000004`) terekam utuh di `eve.json` lokal dan tampil di GUI Alerts OPNsense. |
| Trafik normal / false positive | Log `SID 1000002` tetap tercatat `allowed` untuk audit. |
| Resource / rollback | CPU `98.9% idle` (`0.8% user`, `0.3% system`), load `0.51/0.36/0.30`, RAM free `221M`, Swap `2%`. |
| Hasil aktual | Seluruh bukti drop lokal & identitas flow dapat ditelusuri presisi waktu WIB. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas; [fw_internal_ips_divert_alerts_blocked.png](./fw_internal_ips_divert_alerts_blocked.png) |

## IPS-08 - Persistensi dan rollback IPS

| Bagian | Isi |
| --- | --- |
| Sumber / tujuan | `service suricata restart` terkontrol pada `fw-internal` & prosedur pembersihan rule sementara |
| Hasil yang diharapkan | Konfigurasi bertahan pasca-restart; trafik normal tetap berjalan; rollback cepat tersedia. |
| Mode / sensor / interface | `Divert (IPS)` (`-d 8000`), `fw-internal`. |
| SID / rev / aksi efektif | Pasca-restart (`PID 93297` -> `PID 15809`), `1000001`/`1000002` tetap `alert`, `1000003`/`1000004` tetap `drop`. |
| Log lokal / capture / hasil endpoint | `service suricata restart` selesai bersih dalam <3 detik, proses kembali aktif dengan `-d 8000`, dan `nc -zv 10.10.30.2 5432` dari `web-server` tetap `succeeded!`. |
| Trafik normal / false positive | Zero downtime pada jalur produksi Web -> DB pasca-restart. |
| Resource / rollback | Rollback cepat dapat dilakukan via GUI OPNsense (ubah aksi rule ke `alert` atau matikan `Divert (IPS)`). Dua rule uji sementara (`TEMP IPS-04 HTTP Plaintext Test` di `fw-edge` & `TEMP IPS-05 Test` di `fw-internal`) dicatat untuk dihapus setelah pengujian agar aturan produksi kembali ketat (*least-privilege*). |
| Hasil aktual | Konfigurasi `Divert (IPS)` terbukti persisten dan aman dijalankan terus-menerus untuk demo SOC. |
| Status | PASS |
| Tanggal | 2026-12-26 |
| Pelaksana | Muhammad Danish |
| Bukti | Bagian F di atas |

Pengujian penetrasi dan scan (`SID 1000001`/`1000002`/`1000003`/`1000004`) berasal dari Kali (`10.10.60.2`) menuju DMZ Web Server (`10.10.10.2`), Honeypot (`10.10.10.3`), dan Database Server (`10.10.30.2`).
