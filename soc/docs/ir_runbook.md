# Incident Response Runbook & False Positive Tuning

**Acuan:** NIST SP 800-61 Rev. 2 & RPP Rev.4 (Well-Architected SOC 1)  
**Penanggung Jawab:** Nur Arsyika Juana (`soc-siem` / `soc-ir`)

## 1. Siklus Penanganan Insiden

### Fase 1 — Preparation
- Pastikan seluruh Wazuh Agent aktif (13 host sesuai `threat_matrix_soc.md`).
- Pastikan integrasi Telegram (`soc/wazuh/ossec_telegram_integration.conf`) aktif untuk `Level >= 10`.
- Pastikan aturan anti-pivoting Honeypot (`HP01–HP04` + `ufw-anti-pivoting.sh`) aktif sebelum simulasi serangan.

### Fase 2 — Detection & Analysis
- Verifikasi alert pada **Wazuh Dashboard (`10.10.40.2`)** dan notifikasi Telegram.
- Kumpulkan bukti awal: timestamp (UTC/WIB), IP sumber, Rule ID (`100101–100118` / Suricata `1000001–1000006`), agent sumber, dan payload/TTY playlog (untuk Cowrie).
- Buka tiket **Case** di **TheHive (`10.10.40.3:9000`)** dan jalankan enrichment **Cortex** + pencocokan IoC **MISP**.

### Fase 3 — Containment, Eradication, & Recovery
| Kategori Insiden | Aksi Containment | Aksi Recovery |
| :--- | :--- | :--- |
| Serangan Web (SQLi/XSS/Brute-Force) | Pastikan blokir BunkerWeb (`403`), tambahkan IP ke blacklist OPNsense bila berulang | Audit log aplikasi & pastikan tidak ada perubahan FIM |
| Malicious Upload / Kompromi Web | Isolasi file pada `uploads/`, hentikan akses publik sementara | Rollback container via `infra/scripts/deploy.sh` |
| Pelanggaran DB / Backup | Putus sesi tidak sah, rotasi kredensial DB/Restic | Restore snapshot terenkripsi Restic (`--append-only`) |
| Aktivitas / Pivoting Honeypot (`10.10.10.3`) | Verifikasi UFW + `HP04` memblokir egress, simpan `cowrie.json` & TTY playlog | Rebuild container Cowrie/OpenCanary dari image bersih |

### Fase 4 — Post-Incident Activity
- Simpan screenshot, Alert ID, Case ID, dan log di `soc/evidence/`.
- Evaluasi tuning aturan agar tidak mengganggu trafik sah dan perbarui laporan *post-incident*.

## 2. Catatan False Positive Tuning (BunkerWeb WAF)
- **Kasus:** Upload gambar produk/avatar/bukti bayar multipart (`PNG`/`JPG`/`WebP`) berisiko memicu false positive rule OWASP CRS `920420` (Content-Type/body inspection).
- **Mitigasi:** Ditambahkan pengecualian terarah (`id:100010`) pada [`infra/bunkerweb/custom-confs/modsec-exclusions.conf`](../../infra/bunkerweb/custom-confs/modsec-exclusions.conf) khusus untuk path upload gambar yang sudah divalidasi ulang oleh Pillow/magic bytes di server aplikasi.
