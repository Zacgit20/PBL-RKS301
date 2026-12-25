# KM-6 — Respons Insiden (`15%`)

**Status:** **~85% (Runbook, Playbook TH-01..TH-12, dan PIR Cases `#1–#4` lengkap; tinggal lampirkan raw log respons otomatis terpicu)**  
**Kriteria Keberterimaan:** Runbook tertulis minimal 2 jenis insiden mengikuti 6 tahap daur hidup IR (persiapan, identifikasi, penahanan, pemberantasan, pemulihan, analisis pascainsiden), **minimal 1 respons otomatis/semi-otomatis benar-benar terpicu**, dan **1 laporan pascainsiden (PIR)**.

## Bukti Tersedia di Repositori
- **Runbook IR Utama (6 Tahap NIST):** [`../../soc-ir/incident-response/IR-RUNBOOK.md`](../../soc-ir/incident-response/IR-RUNBOOK.md)
- **Playbook Skenario `TH-01` s.d. `TH-12`:** [`../../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](../../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md)
- **PIR Terisi (Cases `#1–#4`):** [`../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md`](../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md)
- **Integrasi Otomatis Wazuh → TheHive 5:** [`../../wazuh/custom-w2thive`](../../wazuh/custom-w2thive)

## Sisa Bukti Wajib yang Perlu Dilampirkan ke `raw/`
- [ ] **Raw log bukti `>= 1` respons otomatis/semi-otomatis benar-benar terpicu:**
  - Bukti eksekusi `custom-w2thive` di `/var/ossec/logs/integrations.log` (atau `ossec.log`) yang otomatis membuat Alert di TheHive 5 (`< 1s`), **dan/atau**
  - Bukti Wazuh Active Response `firewall-drop` di `/var/ossec/logs/active-responses.log` *(wajib menyertakan whitelist `soc-siem` `10.10.40.2`, `fw-edge`/`fw-internal`, `mgmt-server` `10.10.20.2`)*.
- [ ] Potongan log containment `SOC_BLOCKED_IPS` OPNsense saat `10.10.60.2` diblokir (Case `#2`).
