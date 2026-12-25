# KM-6 — Respons Insiden (`15%`)

**Status:** **100% — Terverifikasi Live (Runbook 6 Tahap + 12 Playbook + PIR Cases `#1–#4` + Bukti Respons Otomatis & Containment Lengkap)**  
**Kriteria Keberterimaan:** Runbook tertulis minimal 2 jenis insiden mengikuti 6 tahap daur hidup IR (persiapan, identifikasi, penahanan, pemberantasan, pemulihan, analisis pascainsiden), **minimal 1 respons otomatis/semi-otomatis benar-benar terpicu**, dan **1 laporan pascainsiden (PIR)**.

## 1. Paket Dokumentasi IR & PIR (Repo)
- **Runbook IR Utama (6 Tahap NIST SP 800-61):** [`../../soc-ir/incident-response/IR-RUNBOOK.md`](../../soc-ir/incident-response/IR-RUNBOOK.md)
- **Playbook Skenario `TH-01` s.d. `TH-12`:** [`../../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](../../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md)
- **PIR Terisi (Cases `#1–#4`):** [`../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md`](../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md)
- **Integrasi Otomatis Wazuh → TheHive 5:** [`../../wazuh/custom-w2thive`](../../wazuh/custom-w2thive)

## 2. Bukti Respons Otomatis & Containment Terverifikasi (`raw/` & `screenshots/`)
- **Eskalasi Otomatis Wazuh → TheHive 5 (`custom-w2thive`, `level >= 10`) & Telegram (`custom-telegram`) + `active-responses.log` (`restart.sh manager`):** [`raw/wazuh_automated_response_and_integratord.txt`](raw/wazuh_automated_response_and_integratord.txt)
  - Tercatat waktu deteksi-ke-alert otomatis **`< 1 detik`**: Case `#2` (`23ms`), Case `#3` (`4ms`), dan Case `#4` (`3ms`) pada [`../KM-4-triase-tiket-dan-fp-tuning/raw/thehive_cases_1_to_4.json`](../KM-4-triase-tiket-dan-fp-tuning/raw/thehive_cases_1_to_4.json).
- **Containment Perimeter OPNsense Floating Rule (`SOC Containment - Block SOC_BLOCKED_IPS`, `seq 4861`, `Quick`, `Log`):**
  - Screenshot GUI: [`screenshots/fw_internal_floating_soc_blocked_ips.png`](screenshots/fw_internal_floating_soc_blocked_ips.png)
  - Raw JSON 5 sampel log blokir `pf` / `Rule 87702` terhadap `10.10.60.2`: [`raw/opnsense_containment_blocks_10_10_60_2.json`](raw/opnsense_containment_blocks_10_10_60_2.json) (mencakup blokir `SOC_BLOCKED_IPS` UUID `8204a174-6c70-4b97-98f5-f503e70fe731` pada `23 Des 2026` & isolasi VLAN 60 UUID `1439bf2f-9ffb-41ff-bab3-45d800977412` pada `24–25 Des 2026`).

> **Catatan Desain & Kejujuran Operasional (SOP #3 RKS301):**
> 1. **Alasan Pemilihan *Automated Alerting + Semi-Automated Perimeter Containment*:** Tim sengaja memilih eskalasi otomatis penuh (`custom-w2thive` + `custom-telegram`) yang dipadukan dengan blokir perimeter terverifikasi analis (`SOC_BLOCKED_IPS` di `fw-internal`), bukan auto `firewall-drop` host-level secara membabi buta. Hal ini terbukti mencegah *self-DoS* saat drill **Case `#3`** ketika sumber alert berasal dari IP produksi internal `10.10.10.2`.
> 2. **Kendala DNS Sementara Boot (`ossec.log`):** Tercatat secara transparan 1 kegagalan DNS sementara pada `custom-telegram` (`2026/12/25 06:41:03`, `Temporary failure in name resolution`) sebelum layanan kembali normal pada `06:41:19`, `17:41:28`, dan `18:58:53`.

## Checklist Bukti Wajib
- [x] Runbook 6 tahap NIST SP 800-61 & 12 Playbook (`TH-01..TH-12`) + PIR terisi (`Cases #1–#4`).
- [x] Raw log bukti eksekusi otomatis `custom-w2thive` & `custom-telegram` (`raw/wazuh_automated_response_and_integratord.txt`).
- [x] Bukti containment perimeter OPNsense `SOC_BLOCKED_IPS` (`screenshots/fw_internal_floating_soc_blocked_ips.png` & `raw/opnsense_containment_blocks_10_10_60_2.json`).
