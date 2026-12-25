# KM-4 — Triase Alert, Tiket Insiden & False Positive Tuning (`12%`)

**Status:** **100% — Terverifikasi Live (Raw JSON Cases `#1–#4` + 3 Screenshot Cases `#2–#4` + Raw `wazuh-logtest` Tuning `100130`)**  
**Kriteria Keberterimaan:** Jalur resmi alert → tiket lengkap dengan penanggung jawab & tenggat (**3 tiket contoh + riwayat penanganan**), serta minimal **1 false positive** ditemukan, dianalisis sebabnya, dan disetel ulang.

## Bukti Terdokumentasi di Repositori
- **3 Live Case TheHive 5 (`ITCorner-SOC`) + Baseline Case `#1`:** [`../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md`](../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md)
  - **Case `#2`** — Outsider Web Attack SQLi/XSS (`TH-01`/`TH-02`, 2 linked alerts, 5/5 tasks, MTTR **`33m 43s`**) — [`screenshots/thehive_case_2_web_attack_general.png`](screenshots/thehive_case_2_web_attack_general.png).
  - **Case `#3`** — Insider / Local Host `/admin` (`TH-07`, 1 linked alert, 5/5 tasks, MTTR **`6m 15s`**) — [`screenshots/thehive_case_3_insider_admin_general.png`](screenshots/thehive_case_3_insider_admin_general.png).
  - **Case `#4`** — VM 13 Cowrie Honeypot (`TH-11`, 8 linked alerts, 5/5 tasks, MTTR **`22m`**) — [`screenshots/thehive_case_4_honeypot_cowrie_general.png`](screenshots/thehive_case_4_honeypot_cowrie_general.png).
- **Raw Export JSON Cases `#1–#4` (TheHive 5 `POST /api/v1/query` `listCase`, `2026-12-25T20:56:18+0700`):** [`raw/thehive_cases_1_to_4.json`](raw/thehive_cases_1_to_4.json) — memuat metadata SLA (`timeToDetect`, `timeToTriage`, `timeToResolve`, `handlingDuration`), assignee, status `Closed`/`TruePositive`, dan *raw log embedded* tiap insiden.
- **3 Kasus False Positive Tuning Live (`Rules 100130–100132`):** [`../../soc-ir/incident-response/FALSE-POSITIVE-TUNING.md`](../../soc-ir/incident-response/FALSE-POSITIVE-TUNING.md)
  - **`Rule 100130`:** Windows Delivery Optimization P2P (`TCP 7680` VLAN 50) — menyaring **84.530 event/hari** (akumulasi **637.365 hits** s.d. 24 Des 2026, kini `level=0`), uji non-regresi `TCP 5432` tetap memicu `87701/87702`.
  - **`Rule 100131`:** Pengecualian `apt-helper`/`apt`/`dpkg` pada `db-backup` dari `Rule 100110`.
  - **`Rule 100132`:** Pengecualian `/etc/cups/subscriptions.conf` dari FIM kritis `Rule 100107`.
- **Raw Log `wazuh-logtest` Tuning & Non-Regresi `Rule 100130`:** [`raw/wazuh_logtest_rule_100130_tuning.txt`](raw/wazuh_logtest_rule_100130_tuning.txt).

## Checklist Bukti Wajib
- [x] Screenshot **Case `#2`** di TheHive 5 (`screenshots/thehive_case_2_web_attack_general.png`).
- [x] Screenshot **Cases `#3` & `#4`** di TheHive 5 (`screenshots/thehive_case_3_insider_admin_general.png`, `screenshots/thehive_case_4_honeypot_cowrie_general.png`).
- [x] Raw log `wazuh-logtest` *after* (`level=0`) & non-regresi `Rule 100130` (`raw/wazuh_logtest_rule_100130_tuning.txt`).
- [x] Raw JSON ekspor **Cases `#1–#4`** dari TheHive 5 API (`raw/thehive_cases_1_to_4.json`).
