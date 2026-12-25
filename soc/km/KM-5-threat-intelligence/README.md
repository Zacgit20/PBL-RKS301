# KM-5 — Threat Intelligence (`10%`)

**Status:** **~70% (Enrichment Cortex `MISP_2_1` terbukti di Case `#1/#2/#4`, tinggal screenshot feed MISP aktif & 1 threat hunt OpenSearch)**  
**Kriteria Keberterimaan:** Minimal 1 sumber TI eksternal terpasang **dan benar-benar dipakai memperkaya `>= 1` alert** (daftar feed aktif, 1 alert diperkaya indikator, penjelasan siklus TI), plus **(RPS P-12)** `1 hypothesis-driven threat hunt` di OpenSearch.

## Bukti Terverifikasi (PR #14)
- **MISP Event `#486`** (`UUID e7c33b1f-af9b-4f7f-a00b-97a021ac6d3a`) & hash MD5 EICAR (`44d88612fea8a8f36de82e1278abb02f`) terverifikasi via `virustotal_public` (42 object / 67 attribute).
- **Enrichment Cortex `MISP_2_1`:** berhasil memperkaya observable `10.10.60.2` pada **Case `#1`**, **Case `#2`**, dan **Case `#4`** (*repeat offender*).
- Dokumentasi lengkap: [`../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md`](../../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md).

## Tahapan Siklus Threat Intelligence yang Dijalankan
1. **Direction / Planning:** Menentukan kebutuhan pemantauan IP penyerang, payload SQLi/XSS, dan hash malware (fokus `TH-01` s.d. `TH-12`).
2. **Collection:** Mengaktifkan feed OSINT di MISP 3.0.0 (`10.10.40.3`) serta integrasi `VirusTotal_GetReport_3_1` pada Cortex 3.1.1-1.
3. **Processing:** Normalisasi indikator ke atribut MISP Event (`#486`) dan penghapusan duplikasi.
4. **Analysis & Enrichment:** Saat alert masuk ke TheHive 5, analis menjalankan analyzer `MISP_2_1` / `VirusTotal` terhadap observable untuk menentukan status IoC (`Yes`/`No`).
5. **Dissemination:** Menandai kasus sebagai *repeat offender* (Case `#4`), memperbarui blokir OPNsense `SOC_BLOCKED_IPS`, dan mendokumentasikan di PIR.
6. **Feedback:** Menyesuaikan feed dan aturan deteksi berdasarkan hasil triase/hunt.

## Sisa Bukti yang Perlu Dilampirkan
- [ ] Screenshot **daftar feed aktif** di UI MISP (`Sync Actions → List Feeds`).
- [ ] Screenshot hasil job **Cortex `MISP_2_1` Hit** pada Case `#2` atau `#4` + ekspor JSON report ke `raw/`.
- [ ] **(RPS P-12)** 1 skenario **Hypothesis-Driven Threat Hunt** di OpenSearch (hipotesis, query DQL, MITRE ATT&CK, screenshot & export JSON hasil di `raw/`).
