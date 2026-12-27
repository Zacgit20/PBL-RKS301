# Bukti Implementasi & Pengujian Host-Based Firewall `iptables` (VLAN 30)

**Proyek:** PBL-RKS301 — Well-Architected SOC 1 (ITCorner.id)  
**Tanggal Eksekusi:** 26 Desember 2026 (22:04–22:25 WIB)  
**Pelaksana:** Tim PBL RKS-301 (Muhammad Danish — System Integrator & Network Engineer)  
**Target Host:**
- `db-server` (`10.10.30.2`, interface `vlan30`, PostgreSQL `TCP/5432`, Wazuh Agent ID `004` / `database-server`)
- `db-backup` (`10.10.30.3`, interface `vlan30`, Restic REST Server `TCP/8000`, Wazuh Agent ID `009` / `database-backup`)

**Skrip Hardening:**
- `database/hardening/iptables-db-server.sh`
- `database/hardening/iptables-db-backup.sh`

---

## 1. Justifikasi Arsitektur & Ruang Lingkup

Trafik *east-west* intra-VLAN 30 (antar-VM pada subnet `10.10.30.0/29`) tidak melewati firewall OPNsense `fw-internal`, sehingga memerlukan kontrol *defense-in-depth* langsung di level host menggunakan **`iptables` + `iptables-persistent` (`netfilter-persistent`)**.

- **Host yang dikeraskan:** `db-server` (`10.10.30.2`) dan `db-backup` (`10.10.30.3`) — keduanya merupakan VM non-Docker pada VLAN 30.
- **Host yang dikecualikan secara sengaja:** `web-server` (`10.10.10.2`), `soc-ir` (`10.10.40.3`), dan `honeypot-server` (`10.10.10.3`) karena menjalankan container Docker; manipulasi `iptables` manual berisiko mengganggu chain `DOCKER` / `DOCKER-USER` dan isolasi NAT kontainer.

---

## 2. Audit Awal (Read-Only, 26 Desember 2026)

| Parameter | `db-server` (`10.10.30.2`) | `db-backup` (`10.10.30.3`) |
| --- | --- | --- |
| Interface L3 | `vlan30@ens160` (`10.10.30.2/29`) | `vlan30@ens160` (`10.10.30.3/29`) |
| Gateway | `10.10.30.1` via `vlan30` | `10.10.30.1` via `vlan30` |
| Status awal `ufw` | `Status: inactive` (dihapus bersih saat instalasi `iptables-persistent`) | `Status: inactive` (dihapus bersih saat instalasi `iptables-persistent`) |
| Versi `iptables` | `iptables v1.8.10 (nf_tables)` | `iptables v1.8.10 (nf_tables)` |
| Policy awal | `INPUT/FORWARD/OUTPUT ACCEPT` | `INPUT/FORWARD/OUTPUT ACCEPT` |
| Paket persistensi awal | Belum terpasang (`un`) -> dipasang `iptables-persistent` `1.0.20` & `netfilter-persistent` `1.0.20` | Belum terpasang (`un`) -> dipasang `iptables-persistent` `1.0.20` & `netfilter-persistent` `1.0.20` |
| Port listening awal | `TCP/22` (`sshd`), `TCP/5432` (`postgres`), `53` (`systemd-resolve` loopback) | `TCP/22` (`sshd`), `53` (`systemd-resolve` loopback); Restic REST `TCP/8000` sedang tidak aktif saat audit namun tetap disiapkan rule *allow* eksklusif dari `10.10.30.2` |
| Logging & Agent | `rsyslog` `active`, `wazuh-agent` `active`, `/var/log/kern.log` & `journald` aktif | `rsyslog` `active`, `wazuh-agent` `active`, `/var/log/kern.log` & `journald` aktif |

---

## 3. Matriks Hasil Pengujian (`HOST-01` s.d. `HOST-07` — 7/7 PASS)

| ID | Jenis | Skenario & Arah Trafik | Ekspektasi | Hasil Aktual (26 Des 2026) | Status |
| --- | --- | --- | --- | --- | --- |
| `HOST-01` | Positif | `web-server` (`10.10.10.2`) → `db-server` (`10.10.30.2:5432`) | Koneksi PostgreSQL berhasil | `22:06:19 WIB` — `Connection to 10.10.30.2 5432 port [tcp/postgresql] succeeded!` | **PASS** |
| `HOST-02` | Positif | `mgmt-server` (`10.10.20.2`) → SSH `22` & ICMP ke `10.10.30.2` & `10.10.30.3` | SSH tetap lancar; ICMP echo-request diterima terbatas | SSH ke `db` dan `backup` lancar (verifikasi sebelum konfirmasi watchdog & setelah reload); ping `2/2` (`0% packet loss`, RTT `0.580–1.660 ms`) | **PASS** |
| `HOST-03` | Positif | Status layanan & Wazuh Agent (`004` & `009`) | Seluruh layanan inti aktif; agent tetap `Active` di `soc-siem` | `postgresql`, `wazuh-agent`, `rsyslog`, `netfilter-persistent` seluruhnya `active`; `agent_control -l` menampilkan `ID: 004 database-server Active` & `ID: 009 database-backup Active` | **PASS** |
| `HOST-04` | Negatif (*East-West*) | `db-backup` (`10.10.30.3`) → `db-server` (`10.10.30.2`) port `5432`, `22`, ICMP | Paket di-`DROP`, timeout, tercatat `IPTABLES-DB-DROP:` | `TCP/5432` & `TCP/22` `timed out`; ICMP `100% packet loss`; `8 packets (528 bytes)` dropped & tercatat di `/var/log/kern.log` (`3x 5432`, `3x 22`, `2x ICMP`) | **PASS** |
| `HOST-05` | Negatif (*East-West*) + Allow `8000` | `db-server` (`10.10.30.2`) → `db-backup` (`10.10.30.3`) port `22`, ICMP vs `8000` | `22` & ICMP di-`DROP` (`IPTABLES-BKP-DROP:`); `8000` lolos firewall | `TCP/22` `timed out`; ICMP `100% packet loss`; `5 packets (348 bytes)` dropped (`3x 22`, `2x ICMP`). `TCP/8000` langsung `Connection refused` (`1 pkt ACCEPT` di rule #5 → kernel TCP RST), membuktikan port Restic diizinkan saat daemon aktif | **PASS** |
| `HOST-06` | Persistensi | `netfilter-persistent reload` pada kedua server | Ruleset `15-ip4tables` & `25-ip6tables` dimuat ulang tanpa memutus SSH | Reload sukses bersih di `db-server` & `db-backup`; chain `INPUT (policy DROP)` lengkap 8 aturan utuh dan SSH tetap berjalan | **PASS** |
| `HOST-07` | Integrasi Wazuh SIEM | Deteksi *real-time* drop `iptables` oleh `soc-siem` (`10.10.40.2`) | Event muncul di `alerts.json` dengan MITRE mapping & korelasi berulang | Custom rules `100134` (Level 7, `db-server`), `100135` (Level 7, `db-backup`), dan `100136` (Level 10 CRITICAL, `frequency=5/60s`, MITRE `T1021` & `T1046`) lulus `wazuh-logtest` dan terekam live di `alerts.json` pukul `22:25:18–22:25:29+0700` | **PASS** |

---

## 4. Konfigurasi Permanen `/etc/iptables/rules.v4`

### 4.1 `db-server` (`10.10.30.2`)
```text
# Generated by iptables-save v1.8.10 (nf_tables) on Sat Dec 26 22:04:18 2026
*filter
:INPUT DROP [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [133:15202]
-A INPUT -i lo -j ACCEPT
-A INPUT -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A INPUT -m conntrack --ctstate INVALID -j DROP
-A INPUT -s 10.10.20.2/32 -i vlan30 -p tcp -m tcp --dport 22 -m conntrack --ctstate NEW -j ACCEPT
-A INPUT -s 10.10.10.2/32 -i vlan30 -p tcp -m tcp --dport 5432 -m conntrack --ctstate NEW -j ACCEPT
-A INPUT -s 10.10.20.2/32 -i vlan30 -p icmp -m icmp --icmp-type 8 -m limit --limit 5/sec --limit-burst 10 -j ACCEPT
-A INPUT -s 10.10.30.1/32 -i vlan30 -p icmp -m icmp --icmp-type 8 -m limit --limit 5/sec --limit-burst 10 -j ACCEPT
-A INPUT -m limit --limit 10/min --limit-burst 20 -j LOG --log-prefix "IPTABLES-DB-DROP: "
COMMIT
# Completed on Sat Dec 26 22:04:18 2026
```

### 4.2 `db-backup` (`10.10.30.3`)
```text
# Generated by iptables-save v1.8.10 (nf_tables) on Sat Dec 26 22:05:21 2026
*filter
:INPUT DROP [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [180:19224]
-A INPUT -i lo -j ACCEPT
-A INPUT -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A INPUT -m conntrack --ctstate INVALID -j DROP
-A INPUT -s 10.10.20.2/32 -i vlan30 -p tcp -m tcp --dport 22 -m conntrack --ctstate NEW -j ACCEPT
-A INPUT -s 10.10.30.2/32 -i vlan30 -p tcp -m tcp --dport 8000 -m conntrack --ctstate NEW -j ACCEPT
-A INPUT -s 10.10.20.2/32 -i vlan30 -p icmp -m icmp --icmp-type 8 -m limit --limit 5/sec --limit-burst 10 -j ACCEPT
-A INPUT -s 10.10.30.1/32 -i vlan30 -p icmp -m icmp --icmp-type 8 -m limit --limit 5/sec --limit-burst 10 -j ACCEPT
-A INPUT -m limit --limit 10/min --limit-burst 20 -j LOG --log-prefix "IPTABLES-BKP-DROP: "
COMMIT
# Completed on Sat Dec 26 22:05:21 2026
```

> **Proteksi Anti-Bypass IPv6 (`/etc/iptables/rules.v6`):** Kedua server menerapkan `INPUT DROP`, `FORWARD DROP`, `OUTPUT ACCEPT`, dengan allow hanya untuk `lo` dan `ESTABLISHED,RELATED`, drop `INVALID`, serta logging rate-limited `IPTABLES6-DB-DROP: ` (`db-server`, 419 bytes) dan `IPTABLES6-BKP-DROP: ` (`db-backup`, 420 bytes).

---

## 5. Bukti Raw Log Kernel (`/var/log/kern.log`) & Counter `iptables`

### 5.1 `db-server` (`10.10.30.2`) — 8 Paket DROP (528 bytes)
```text
2026-12-26T22:06:28.750571+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=5169 DF PROTO=TCP SPT=44840 DPT=5432 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:29.777183+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=5170 DF PROTO=TCP SPT=44840 DPT=5432 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:30.801235+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=5171 DF PROTO=TCP SPT=44840 DPT=5432 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:31.755781+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=14483 DF PROTO=TCP SPT=48890 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:32.785280+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=14484 DF PROTO=TCP SPT=48890 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:33.809162+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=14485 DF PROTO=TCP SPT=48890 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:34.806329+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=84 TOS=0x00 PREC=0x00 TTL=64 ID=16522 DF PROTO=ICMP TYPE=8 CODE=0 ID=32754 SEQ=1
2026-12-26T22:06:35.857192+07:00 db-server kernel: IPTABLES-DB-DROP: IN=vlan30 OUT= MAC=00:0c:29:5e:38:40:00:0c:29:9f:56:be:08:00 SRC=10.10.30.3 DST=10.10.30.2 LEN=84 TOS=0x00 PREC=0x00 TTL=64 ID=17547 DF PROTO=ICMP TYPE=8 CODE=0 ID=32754 SEQ=2
```
Counter `iptables -L INPUT -n -v --line-numbers`:
- `policy DROP 8 packets, 528 bytes`
- Rule 1 (`lo`): `8 pkts / 662 B`
- Rule 2 (`RELATED,ESTABLISHED`): `1591 pkts / 138K B`
- Rule 4 (`10.10.20.2 -> tcp dpt:22`): `3 pkts / 180 B`
- Rule 5 (`10.10.10.2 -> tcp dpt:5432`): `1 pkt / 60 B`
- Rule 6 (`10.10.20.2 -> icmp type 8`): `1 pkt / 84 B`
- Rule 8 (`LOG IPTABLES-DB-DROP:`): `8 pkts / 528 B`

### 5.2 `db-backup` (`10.10.30.3`) — 5 Paket DROP (348 bytes)
```text
2026-12-26T22:06:39.707840+07:00 db-backup kernel: IPTABLES-BKP-DROP: IN=vlan30 OUT= MAC=00:0c:29:9f:56:be:00:0c:29:5e:38:40:08:00 SRC=10.10.30.2 DST=10.10.30.3 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=65156 DF PROTO=TCP SPT=41256 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:40.731105+07:00 db-backup kernel: IPTABLES-BKP-DROP: IN=vlan30 OUT= MAC=00:0c:29:9f:56:be:00:0c:29:5e:38:40:08:00 SRC=10.10.30.2 DST=10.10.30.3 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=65157 DF PROTO=TCP SPT=41256 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:41.754983+07:00 db-backup kernel: IPTABLES-BKP-DROP: IN=vlan30 OUT= MAC=00:0c:29:9f:56:be:00:0c:29:5e:38:40:08:00 SRC=10.10.30.2 DST=10.10.30.3 LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID=65158 DF PROTO=TCP SPT=41256 DPT=22 WINDOW=64240 RES=0x00 SYN URGP=0
2026-12-26T22:06:42.763166+07:00 db-backup kernel: IPTABLES-BKP-DROP: IN=vlan30 OUT= MAC=00:0c:29:9f:56:be:00:0c:29:5e:38:40:08:00 SRC=10.10.30.2 DST=10.10.30.3 LEN=84 TOS=0x00 PREC=0x00 TTL=64 ID=57124 DF PROTO=ICMP TYPE=8 CODE=0 ID=49281 SEQ=1
2026-12-26T22:06:43.803030+07:00 db-backup kernel: IPTABLES-BKP-DROP: IN=vlan30 OUT= MAC=00:0c:29:9f:56:be:00:0c:29:5e:38:40:08:00 SRC=10.10.30.2 DST=10.10.30.3 LEN=84 TOS=0x00 PREC=0x00 TTL=64 ID=57435 DF PROTO=ICMP TYPE=8 CODE=0 ID=49281 SEQ=2
```
Counter `iptables -L INPUT -n -v --line-numbers`:
- `policy DROP 5 packets, 348 bytes`
- Rule 2 (`RELATED,ESTABLISHED`): `802 pkts / 71670 B`
- Rule 4 (`10.10.20.2 -> tcp dpt:22`): `3 pkts / 180 B`
- Rule 5 (`10.10.30.2 -> tcp dpt:8000`): `1 pkt / 60 B`
- Rule 6 (`10.10.20.2 -> icmp type 8`): `1 pkt / 84 B`
- Rule 8 (`LOG IPTABLES-BKP-DROP:`): `5 pkts / 348 B`

---

## 6. Bukti Live Integrasi Wazuh SIEM (`soc-siem` `10.10.40.2`)

Status agent (`/var/ossec/bin/agent_control -l`):
```text
ID: 000, Name: soc-siem (server), IP: 127.0.0.1, Active/Local
ID: 004, Name: database-server, IP: any, Active
ID: 003, Name: win-server, IP: any, Active
ID: 005, Name: web-server, IP: any, Active
ID: 006, Name: management-server, IP: any, Active
ID: 007, Name: win-client, IP: any, Active
ID: 009, Name: database-backup, IP: any, Active
ID: 010, Name: honeypot-sensor, IP: any, Active
```

Sampel live JSON alert dari `/var/ossec/logs/alerts/alerts.json` (rules `100134`, `100135`, dan eskalasi `100136` Level 10 — disinkronkan di `soc/wazuh/local_rules.xml`):
```json
{"timestamp":"2026-12-26T22:25:18.145+0700","rule":{"level":7,"description":"ITCorner Host Firewall: Unauthorized inbound packet dropped by iptables on db-server (10.10.30.2 - VLAN 30)","id":"100134","mitre":{"id":["T1046","T1021"],"tactic":["Discovery","Lateral Movement"],"technique":["Network Service Discovery","Remote Services"]},"firedtimes":1,"mail":false,"groups":["itcorner","soc","firewall","iptables"]},"agent":{"id":"004","name":"database-server","ip":"10.10.30.2"},"manager":{"name":"soc-siem"},"id":"1798298718.26545595","data":{"protocol":"TCP","action":"IPTABLES-DB-DROP:","srcip":"10.10.30.3","srcport":"50546","dstip":"10.10.30.2","dstport":"5432"},"location":"journald"}
{"timestamp":"2026-12-26T22:25:22.150+0700","rule":{"level":10,"description":"ITCorner SOC (CRITICAL): Repeated east-west lateral movement or port probing toward db-server (10.10.30.2) blocked by host iptables","id":"100136","mitre":{"id":["T1021","T1046"],"tactic":["Lateral Movement","Discovery"],"technique":["Remote Services","Network Service Discovery"]},"frequency":5,"firedtimes":1,"mail":false,"groups":["itcorner","soc","firewall","iptables"]},"agent":{"id":"004","name":"database-server","ip":"10.10.30.2"},"manager":{"name":"soc-siem"},"id":"1798298722.26547887","data":{"protocol":"TCP","action":"IPTABLES-DB-DROP:","srcip":"10.10.30.3","srcport":"33964","dstip":"10.10.30.2","dstport":"22"},"location":"journald"}
{"timestamp":"2026-12-26T22:25:27.691+0700","rule":{"level":7,"description":"ITCorner Host Firewall: Unauthorized inbound packet dropped by iptables on db-backup (10.10.30.3 - VLAN 30)","id":"100135","mitre":{"id":["T1046","T1021"],"tactic":["Discovery","Lateral Movement"],"technique":["Network Service Discovery","Remote Services"]},"firedtimes":1,"mail":false,"groups":["itcorner","soc","firewall","iptables"]},"agent":{"id":"009","name":"database-backup","ip":"10.10.30.3"},"manager":{"name":"soc-siem"},"id":"1798298727.26551411","data":{"protocol":"TCP","action":"IPTABLES-BKP-DROP:","srcip":"10.10.30.2","srcport":"51808","dstip":"10.10.30.3","dstport":"22"},"location":"journald"}
```
*(Catatan teknis: rule `100134` dan `100135` wajib menggunakan `<if_sid>4100</if_sid>` karena decoder `kernel` bawaan Wazuh mengelompokkan event firewall ke rule induk `4100` level 0.)*

*(Tindak lanjut review PR #22: rule eskalasi `100137` — Level 10, `frequency=5/60s`, `<if_matched_sid>100135</if_matched_sid>` — ditambahkan pada `soc/wazuh/local_rules.xml` agar deteksi probing/lateral movement berulang ke `db-backup` setara dengan `db-server`.)*

*(False Positive Tuning 27 Des 2026: ditambahkan silent `DROP` untuk `--dst-type MULTICAST` (baris 8) dan `--dst-type BROADCAST` (baris 9) tepat sebelum rule `LOG` di `db-server` & `db-backup` untuk menghentikan 67 paket / 21.976 bytes spam DHCP Discover `SRC=0.0.0.0 DST=255.255.255.255 UDP 68->67` pada `IN=ens160` yang sempat memicu alert Level 10 `100136`/`100137` di Telegram. Trafik unicast/east-west tetap tercatat penuh.)*
