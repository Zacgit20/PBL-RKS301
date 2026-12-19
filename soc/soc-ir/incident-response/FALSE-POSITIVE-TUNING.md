# Panduan & Pencatatan False Positive Tuning (KM-7)

**Proyek:** PBL-RKS301 — ITCorner.id (Well-Architected SOC 1)  
**Target Kompetensi:** KM-7 (*Monitoring Evaluasi & False Positive Tuning*)  
**Acuan Ruleset:** `config/wazuh/local_rules.xml`, `itcorner-id/config/waf/crs-setup.conf`, `network-config/config/suricata/itcorner-local.rules`

---

## 1. Prinsip Dasar False Positive Tuning

1. **Jangan Mematikan Rule Secara Global:** Menonaktifkan rule ID secara menyeluruh menciptakan *blind spot*. Selalu gunakan pengecualian (*exception*) yang sempit pada kombinasi `srcip`, `hostname`, `url`, atau penyesuaian `frequency`/`timeframe`.
2. **Validasi Konteks Terlebih Dahulu:** Pastikan aktivitas benar-benar sah (*authorized*), misalnya:
   - Healthcheck deployment dari Management Runner (`10.10.20.2`) ke `/health` atau `/admin`.
   - Sesi pengujian penetrasi terjadwal dari Kali Linux (`10.10.60.2`) dengan tiket resmi.
   - Akses halaman `/admin` yang ditolak karena administrator lupa terhubung ke Tailscale (`100.64.0.0/10`) atau sesi habis.
3. **Wajib Uji Sintaks Sebelum & Sesudah Perubahan:**
   - **Wazuh:** jalankan `/var/ossec/bin/wazuh-logtest` dengan contoh log asli dan pastikan `wazuh-manager` reload bersih tanpa error.
   - **Suricata:** jalankan `suricata -T` sebelum menerapkan ruleset.
   - **ModSecurity WAF:** jalankan `nginx -t` sebelum reload Nginx.
4. **Simpan Bukti Sebelum & Sesudah (*Before / After*):** Setiap tuning untuk pemenuhan KM-7 wajib menyertakan bukti log/alert sebelum tuning, perubahan rule persis, dan verifikasi sesudah tuning.

---

## 2. Template Laporan Kasus False Positive Tuning

```markdown
### Kasus Tuning #XX — [Judul Singkat]
- **Status:** `SELESAI` / `MENUNGGU VERIFIKASI LIVE`
- **Tanggal & Pelaksana:** `YYYY-MM-DD` — `<Nama Analis / Detection Engineer>`
- **Komponen & Rule Terkait:** `<Wazuh Rule ID / ModSecurity CRS ID / Suricata SID>`

1. **Gejala (Before):**
   - Alert apa yang sering muncul, berapa frekuensinya, dan apa nilai `srcip` / `url` / `agent`?
2. **Analisis Akar Masalah (Root Cause):**
   - Mengapa rule terpicu oleh trafik normal/sah?
3. **Perubahan Tuning yang Diterapkan:**
   - Cuplikan konfigurasi lama vs baru (atau child rule level rendah di `local_rules.xml`).
4. **Verifikasi (After):**
   - Output `wazuh-logtest` / `nginx -t` / `suricata -T` + uji trafik normal tidak lagi mengirim alert Level ≥ 10 ke Telegram/TheHive, sementara serangan nyata tetap memicu alert Level ≥ 10.
```

---

## 3. Kasus Tuning Referensi (Siap Eksekusi & Dokumentasi Bukti Live KM-7)

> **Status Dokumentasi:** **`TEMPLATE / SIAP UJI LIVE`** — Langkah dan rancangan rule di bawah disusun selaras dengan `config/wazuh/local_rules.xml` aktual. Jalankan uji dengan `wazuh-logtest` serta trafik lab nyata pada sesi demo, lalu lengkapi bagian *Bukti Aktual* sebelum dikumpulkan sebagai laporan KM-7.

### Kasus Tuning #01 — False Positive Akses `/admin` dari Host Management (`10.10.20.2`) atau Sesi Kedaluwarsa

- **Komponen & Rule Terkait:** Wazuh Rule `100121` (Level 5) → korelasi **`100104`** (Level 10 — *Percobaan Akses Ilegal Berulang ke Dashboard Administrator `/admin`*, `frequency="4" timeframe="60"`).
- **1. Gejala (Before):**
  Saat admin/developer melakukan pengecekan endpoint atau skrip *smoke test* dari Management Server (`10.10.20.2`) sebelum autentikasi/sesi admin terbentuk, aplikasi mencatat 4+ baris `UNAUTHORIZED ACCESS: Percobaan akses admin tanpa izin` dalam 60 detik. Kondisi ini memicu Rule `100104` (Level 10), sehingga mengirim alert kritis ke Telegram dan membuat alert palsu di TheHive 5.
- **2. Analisis Akar Masalah (Root Cause):**
  Rule `100104` saat ini menghitung seluruh `if_matched_sid 100121` secara agregat tanpa memisahkan sumber IP internal manajemen terotorisasi (`10.10.20.2`) maupun mensyaratkan `<same_source_ip />` (berbeda dengan Rule `100103` SSH Brute-Force yang sudah memakai `<same_source_ip />`). Akibatnya, 4 pengguna berbeda atau pengecekan dari host manajemen dapat bergabung memicu alert Level 10.
- **3. Rancangan Perubahan Tuning pada `local_rules.xml`:**
  1. Tambahkan `<same_source_ip />` pada Rule `100104` agar korelasi `4x/60s` hanya menghitung burst dari sumber IP yang sama.
  2. Buat child rule pengecualian informasional (Level `3`, di bawah ambang Telegram/TheHive `level >= 10`) khusus untuk host manajemen `10.10.20.2` (atau penyesuaian threshold bila berasal dari aktivitas uji terverifikasi), sambil tetap mencatat log di OpenSearch untuk audit:

  ```xml
  <!-- Penyesuaian Rule 100104: wajib same_source_ip agar tidak terjadi agregasi lintas-IP -->
  <rule id="100104" level="10" frequency="4" timeframe="60">
    <if_matched_sid>100121</if_matched_sid>
    <same_source_ip />
    <description>ITCorner SOC: Percobaan Akses Ilegal Berulang ke Dashboard Administrator (/admin)</description>
    <mitre>
      <id>T1548</id>
    </mitre>
  </rule>

  <!-- Tuning FP: Aktivitas smoke-check dari Management Server terotorisasi (10.10.20.2) diturunkan ke Level 3 -->
  <rule id="100124" level="3">
    <if_sid>100121</if_sid>
    <srcip>10.10.20.2</srcip>
    <description>ITCorner SOC (Tuned): Akses /admin 403 dari Management Runner (10.10.20.2) — audit only</description>
  </rule>
  ```

  *(Catatan teknis: pastikan format log aplikasi yang memicu `100121` menyertakan field IP yang ter-decode sebagai `srcip` oleh decoder Wazuh, atau gunakan `<match>10.10.20.2</match>` jika log masih plaintext tanpa field `srcip` terstruktur.)*

- **4. Daftar Verifikasi Uji Live (Untuk Dilengkapi Tim SOC):**
  - [ ] Uji 1 (*Before*): Kirim 4 request tanpa sesi ke `/admin` dari IP uji → tangkap screenshot alert `100104` muncul di Telegram & TheHive.
  - [ ] Uji 2 (*Syntax Check*): Jalankan `/var/ossec/bin/wazuh-logtest` pada Wazuh Manager (`10.10.40.2`) dengan log `10.10.20.2` (terpicu `100124` Level 3) dan log IP penyerang non-manajemen (tetap terpicu `100104` Level 10).
  - [ ] Uji 3 (*After*): Ulangi *smoke check* dari `10.10.20.2` → verifikasi alert tetap tercatat di Wazuh Dashboard (`Level 3`) tanpa membanjiri Telegram/TheHive, sedangkan percobaan dari IP lain (`10.10.50.10` / `10.10.60.2` / eksternal) tetap memicu Rule `100104` Level 10.
