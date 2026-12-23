# TheHive 5 Case Templates Specification (`ITCorner-SOC`)

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Status:** **`TERPASANG & TERVERIFIKASI LIVE di TheHive 5 (ITCorner-SOC)`** (`http://10.10.40.3:9000` / `http://misp.itcorner.id:9000`)  
**Lokasi di TheHive 5:** Login sebagai `analyst@itcorner.id` (`org-admin`) → **Entities Management → Case Templates**

> Seluruh 5 template di bawah menggunakan **bahasa Inggris** agar selaras dengan antarmuka TheHive 5.4 dan laporan teknis, dan telah teruji langsung pada **Live IR Drills** (Cases `#2`, `#3`, `#4`).

---

## Cara Penggunaan Cepat
1. Saat alert baru masuk dari Wazuh (`soc/wazuh/custom-w2thive`), klik **Create case from alert** → pilih tab **From template** → pilih salah satu template di bawah sesuai kategori skenario (`TH-01` s.d. `TH-12`).
2. Daftar **5 Tasks** berbasis NIST SP 800-61 otomatis terbuat di dalam Case.
3. Jika ada beberapa alert terkait dari sumber/sesi serangan yang sama, gunakan **Merge alert into existing case** (contoh: Case `#2` dengan 2 linked alerts dan Case `#4` dengan 8 linked alerts).

---

## Template 1 — `ITCorner-Web-Attack`

- **Skenario Terkait:** `TH-01` (SQLi), `TH-02` (XSS), `TH-04` (Malicious File Upload / Web Shell)
- **Teruji Live Pada:** Case `#2` (Drill 1 — Outsider SQLi & XSS, 2 linked alerts, 5/5 tasks)
- **Name / Display Name:** `ITCorner-Web-Attack`
- **Title Prefix:** `[WEB-SEC] `
- **Severity Default:** `High` *(raise to `Critical` for `TH-04` Web Shell)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `itcorner-web`, `dmz`, `waf`, `owasp`
- **Description (Summary Template):**
  ```markdown
  ### Web Application Attack Investigation Summary
  - **Target:** DMZ Web/App Server (`10.10.10.2`)
  - **Wazuh / ModSecurity Rule:** `<Rule ID / CRS ID>`
  - **WAF Block Status (`HTTP 403`):** `<Yes / No>`
  - **Cortex Enrichment (`MISP_2_1` / `VirusTotal`):** `<Summary>`
  - **Containment & Recovery Actions:** `<OPNsense IP Block / File Quarantine / Docker Rollback>`
  ```
- **Tasks (5):**
  1. Group `1. Detection & Triage` | Title `Detection & Triage` — Inspect `modsec_audit.log`, Nginx `access.log`, and FIM `uploads/` on `10.10.10.2` to confirm whether the request was blocked (`HTTP 403`) or bypassed.
  2. Group `2. Enrichment` | Title `Cortex & MISP Enrichment` — Run `MISP_2_1` on `srcip` (and `VirusTotal_GetReport_3_1` for public IPs or uploaded file hashes in `TH-04`).
  3. Group `3. Containment` | Title `Containment` — Add the attacker IP to the OPNsense blocklist alias (`SOC_BLOCKED_IPS`) or quarantine malicious files and disable the uploader account for `TH-04`.
  4. Group `4. Eradication & Recovery` | Title `Eradication & Recovery` — Remove malicious artifacts, verify parameterized queries / `html.escape` / magic-byte validation, or roll back via `itcorner-app:rollback`, then verify `https://10.10.10.2/health`.
  5. Group `5. Post-Incident` | Title `Post-Incident & Closure` — Attach log evidence under Attachments, export confirmed IoCs to MISP, and close the Case (`ResolutionStatus`, `ImpactStatus`, `Summary`).

---

## Template 2 — `ITCorner-Auth-BruteForce`

- **Skenario Terkait:** `TH-03` (Web Login Brute-Force), `TH-05` (SSH Brute-Force DMZ), `TH-07` (Unauthorized `/admin`), `TH-08` (Active Directory Brute-Force / Lockout)
- **Teruji Live Pada:** Case `#3` (Drill 2 — Insider / Local Host `GET /admin`, `Rule 100104`, 5/5 tasks)
- **Name / Display Name:** `ITCorner-Auth-BruteForce`
- **Title Prefix:** `[AUTH-BF] `
- **Severity Default:** `High` *(raise to `Critical` for `TH-05` SSH Brute-Force DMZ)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `authentication`, `brute-force`, `access-control`
- **Description (Summary Template):**
  ```markdown
  ### Authentication & Access Attack Investigation Summary
  - **Target Host / Endpoint:** `<10.10.10.2 (/login | /admin | :22) or 10.10.20.3 (AD DS)>`
  - **Targeted Account:** `<Username / Email>`
  - **Successful Login After Burst:** `<No / Yes>`
  - **Containment Actions:** `<Account Lockout / OPNsense IP Block / Disable Account>`
  ```
- **Tasks (5):**
  1. Group `1. Detection & Triage` | Title `Detection & Triage` — Verify failed attempt count, targeted account(s), and confirm no `LOGIN SUCCESS` or SSH `Accepted` event occurred after the failed burst.
  2. Group `2. Enrichment` | Title `Cortex & MISP Enrichment` — Run `MISP_2_1` on `srcip` and verify whether `srcip` originates from internal VLAN 50/60 clients or an external source.
  3. Group `3. Containment` | Title `Containment` — Block `srcip` on OPNsense if rate limits are exceeded, disable compromised accounts, or confirm GPO Account Lockout contained the AD attack.
  4. Group `4. Eradication & Recovery` | Title `Eradication & Recovery` — Reset impacted passwords / rotate SSH keys, verify `PasswordAuthentication no` and `/admin` RBAC, and unlock AD accounts after verifying with the legitimate user.
  5. Group `5. Post-Incident` | Title `Post-Incident & Closure` — Archive `auth.log` or Windows Event ID `4625`/`4740` evidence, evaluate False Positive tuning (`Rule 100104`), and close the Case.

---

## Template 3 — `ITCorner-Network-Lateral`

- **Skenario Terkait:** `TH-06` (Unauthorized Direct DB Access `5432`), `TH-09` (Port Scan & OPNsense Block Spike)
- **Name / Display Name:** `ITCorner-Network-Lateral`
- **Title Prefix:** `[NET-SOC] `
- **Severity Default:** `High` *(raise to `Critical` for `TH-06` Direct DB Access)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `network`, `suricata-ips`, `opnsense`, `lateral-movement`
- **Description (Summary Template):**
  ```markdown
  ### Network Anomaly / Lateral Movement Investigation Summary
  - **Detection Sensor:** `<Suricata EVE / OPNsense filterlog>`
  - **SID / Rule:** `<sid:1000001 | sid:1000003 | Rule 100109>`
  - **Firewall / IPS Action:** `<Inline Drop / Block>`
  - **Segment Isolation Status:** `<Confirmed Blocked>`
  ```
- **Tasks (5):**
  1. Group `1. Detection & Triage` | Title `Detection & Triage` — Inspect Suricata `eve.json` and OPNsense `filterlog` to confirm `srcip`, destination port, and enforcement action (`drop`/`block`).
  2. Group `2. Enrichment` | Title `Cortex & MISP Enrichment` — Run `MISP_2_1` (and `VirusTotal_GetReport_3_1` for public IPs) and identify the host owner if `srcip` is internal.
  3. Group `3. Containment` | Title `Containment` — Add the attacker IP to the OPNsense blocklist alias (`SOC_BLOCKED_IPS`), disable scheduled rule `T01` if from `10.10.60.2`, or isolate any internal host attempting direct access to `10.10.30.2:5432`.
  4. Group `4. Eradication & Recovery` | Title `Eradication & Recovery` — Re-verify firewall matrix rules (`B01`, `B02`, `D01`) and confirm single-host whitelist `10.10.10.2/32` in PostgreSQL `pg_hba.conf`.
  5. Group `5. Post-Incident` | Title `Post-Incident & Closure` — Attach `eve.json` / `filterlog` excerpts, export malicious IoCs to MISP, and close the Case.

---

## Template 4 — `ITCorner-Backup-Integrity`

- **Skenario Terkait:** `TH-10` (Attempted Deletion / Manipulation of Restic Backup Snapshots)
- **Name / Display Name:** `ITCorner-Backup-Integrity`
- **Title Prefix:** `[BACKUP-CRIT] `
- **Severity Default:** `Critical`
- **TLP / PAP:** `TLP:RED` *(integer `4` in TheHive 5.4 TLP 2.0 API)* / `PAP:AMBER`
- **Tags:** `backup`, `restic`, `append-only`, `T1485`
- **Description (Summary Template):**
  ```markdown
  ### Backup Server Integrity Investigation Summary
  - **Target:** Backup Server (`10.10.30.3:8000`)
  - **`--append-only` Rejection Status:** `<Denied / HTTP 403>`
  - **Source Host Audit (`10.10.30.2`):** `<Findings>`
  - **`restic check` Result:** `<Intact / Clean>`
  ```
- **Tasks (5):**
  1. Group `1. Detection & Triage` | Title `Detection & Triage` — Inspect `/var/log/restic/restic.log` and `/var/log/auth.log` on `10.10.30.3` to identify denied `DELETE` requests or `forget`/`prune` commands.
  2. Group `2. Enrichment` | Title `Host Audit & Enrichment` — Audit the source host (`10.10.30.2` Database Server) for unauthorized cron jobs, suspicious processes, or REST/SFTP credential abuse.
  3. Group `3. Containment` | Title `Containment` — Temporarily suspend backup access via UFW on `10.10.30.3` and verify `--append-only` mode and non-interactive shell restrictions remain enforced.
  4. Group `4. Eradication & Recovery` | Title `Eradication & Recovery` — Rotate Restic repository credentials and SSH keys, then run `restic snapshots` and `restic check` to confirm all backup snapshots are intact.
  5. Group `5. Post-Incident` | Title `Post-Incident & Closure` — Attach `restic check` output, close the Case, and complete a P1 Post-Incident Report.

---

## Template 5 — `ITCorner-Honeypot-Deception`

- **Skenario Terkait:** `TH-11` (Cowrie SSH/Telnet Shell & Malware Download `100111`–`100114`), `TH-12` (OpenCanary Multi-Service Probe & Anti-Pivoting `100115`–`100118`, Suricata `1000005`/`1000006`)
- **Teruji Live Pada:** Case `#4` (Drill 3 — VM 13 Cowrie Honeypot, 8 correlated alerts `100111–100113`, 5/5 tasks)
- **Name / Display Name:** `ITCorner-Honeypot-Deception`
- **Title Prefix:** `[HONEYPOT] `
- **Severity Default:** `Critical` *(adjust to `High` for initial probes `100111`, `100115`, `100116`, `100118`)*
- **TLP / PAP:** `TLP:AMBER` / `PAP:AMBER`
- **Tags:** `honeypot`, `deception`, `cowrie`, `opencanary`, `dmz`
- **Description (Summary Template):**
  ```markdown
  ### Deception Sensor Investigation Summary (VM 13 Honeypot)
  - **Target Sensor:** VM 13 (`10.10.10.3` — `itcorner_cowrie` / `itcorner_opencanary`)
  - **Wazuh / Suricata Rule:** `<100111..100118 / SID 1000005..1000006>`
  - **Attacker Source (`src_ip` / `src_host`):** `<Attacker IP>`
  - **TTY Replay / Captured Payload:** `<Yes / No — SHA256>`
  - **Anti-Pivoting Check (`HP04` & `DOCKER-USER`):** `<Confirmed Clean / Drops Observed>`
  ```
- **Tasks (5):**
  1. Group `1. Detection & Triage` | Title `TTY Replay & Log Forensics` — Inspect `cowrie.json` / `opencanary.log` on `10.10.10.3` (via Jump Host `10.10.20.2:22222`), replay TTY sessions with `python -m cowrie.scripts.playlog`, and compute `sha256sum` of any downloaded payloads.
  2. Group `2. Enrichment` | Title `Cortex & MISP Enrichment` — Run `MISP_2_1` on `src_ip`/`src_host` (and `VirusTotal_GetReport_3_1` for public IPs or captured malware hashes from Rule `100114`).
  3. Group `3. Containment` | Title `Anti-Pivoting Check (HP04 / DOCKER-USER)` — Verify kernel logs for `[HP-DOCKER-EGRESS-DROP]` and Suricata `SID 1000006` to confirm zero unauthorized outbound traffic from `10.10.10.3` (including zero outbound DNS).
  4. Group `4. Eradication & Recovery` | Title `Containment OPNsense` — Add the attacker IP to the `SOC_BLOCKED_IPS` alias on OPNsense to protect production assets (`10.10.10.2` / internal), or audit the source host if internal.
  5. Group `5. Post-Incident` | Title `IoC Sharing & Closure` — Attach JSON/TTY/hash evidence under Attachments, publish IoCs to MISP (`ITCorner-SOC`), and close the Case.
