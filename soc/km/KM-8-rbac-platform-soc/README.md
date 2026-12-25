# KM-8 — Kendali Akses Berbasis Peran / RBAC Platform SOC (`8%` — Prioritas #1)

**Status:** **0–15% (WAJIB SEGERA DIKONFIGURASI DI WAZUH & THEHIVE)**  
**Kriteria Keberterimaan:** Minimal **3 peran berbeda** dipetakan ke anggota tim yang nyata (tidak boleh berbagi 1 akun `admin`), dan **wajib dibuktikan lewat uji akses negatif** (peran berhak rendah ditolak saat mencoba tindakan berhak tinggi).

## 1. Matriks Peran — Hak Akses — Anggota Tim (Rencana Pemetaan)

| Tier / Peran | Hak Akses Wazuh / OpenSearch | Hak Akses TheHive 5 (`ITCorner-SOC`) | Anggota Tim (5 Orang) |
| :--- | :--- | :--- | :--- |
| **Tier 1 — Read-Only Analyst** (`soc_tier1_readonly`) | `readonly` (hanya lihat Dashboard, Discover, & alert; **dilarang** ubah rules, user, atau hapus indeks) | `read-only` (lihat alert/case; **dilarang** hapus case, ubah konfigurasi org/user) | **Alan Fabrian** (`4332501011`)<br>**Laila Rezky** (`4332511025`) |
| **Tier 2 — SOC Responder** (`soc_tier2_responder`) | Lihat alert, kelola saved query/visualisasi, baca status agent (**dilarang** kelola Security/Roles/Users) | `analyst` (triase alert, buat/update Case, jalankan Cortex analyzer, tutup Case; **dilarang** kelola user/org) | **Nur Arsyika Juana** (`4332511023`) |
| **Tier 3 — SOC Administrator** (`soc_tier3_admin`) | `admin` / `all_access` (kelola user, role, ISM policy, index, rule & integrasi) | `org-admin` (kelola organisasi, user, API key `wazuh-api@itcorner.id`, template case) | **Muhammad Danish** (`4332511020`)<br>**Afry Zacky Ardiansyahri** (`4332511019`) |

## 2. Langkah Uji Akses Negatif (Wajib Disimpan Screenshot + Raw Output)

1. **Login sebagai akun Tier 1** (mis. `alan@itcorner.id` / `laila@itcorner.id`) pada:
   - **Wazuh Dashboard (`10.10.40.2`):** coba akses **Security / Users / Roles** atau coba ubah/hapus index pattern/policy lewat API:
     ```bash
     # Simpan output HTTP 403 Forbidden ke raw/rbac_negative_wazuh_tier1.txt
     curl -sk -i -u "<user_tier1>" -X DELETE "https://10.10.40.2:9200/_plugins/_ism/policies/wazuh-7d-retention"
     ```
   - **TheHive 5 (`10.10.40.3:9000`):** coba buat/hapus Case atau kelola user lewat UI/API:
     ```bash
     # Simpan output HTTP 403 Forbidden ke raw/rbac_negative_thehive_tier1.txt
     curl -s -i -X DELETE -H "Authorization: Bearer <API_KEY_TIER1>" "http://10.10.40.3:9000/api/v1/case/<CASE_ID>"
     ```
2. **Verifikasi Positif:** pastikan akun Tier 1 tetap **bisa membaca** dashboard/case (`HTTP 200`), akun Tier 2 **bisa triase & buat case** tetapi ditolak saat mengakses manajemen user/org (`HTTP 403`).

## Checklist Bukti Wajib
- [ ] Screenshot **daftar Users & Roles** (3 peran berbeda) di **Wazuh Dashboard / OpenSearch Security**.
- [ ] Screenshot **daftar Users & Profiles** (3 peran berbeda) di **TheHive 5 (`ITCorner-SOC`)**.
- [ ] Screenshot + raw HTTP response **`403 Forbidden`** uji akses negatif **Tier 1** (`raw/rbac_negative_wazuh_tier1.txt`, `raw/rbac_negative_thehive_tier1.txt`).
- [ ] *(Nilai tambah 80–100)* Penjelasan pemetaan peran ke tingkatan analis **Tier 1–3** dan alasan *least privilege*.
