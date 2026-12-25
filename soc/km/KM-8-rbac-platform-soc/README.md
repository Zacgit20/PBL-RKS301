# KM-8 — Kendali Akses Berbasis Peran / RBAC Platform SOC (`8%` — Prioritas #1)

**Status:** **100% — Terverifikasi Live (2 Raw HTTP Logs + 6 Screenshot GUI Lengkap)**  
**Kriteria Keberterimaan:** Minimal **3 peran berbeda** dipetakan ke anggota tim yang nyata (tidak boleh berbagi 1 akun `admin`), dan **wajib dibuktikan lewat uji akses negatif** (peran berhak rendah ditolak saat mencoba tindakan berhak tinggi).

## 1. Matriks Peran — Hak Akses — Anggota Tim (Aktual Live)

| Tier / Peran | Hak Akses Wazuh / OpenSearch (`10.10.40.2`) | Hak Akses TheHive 5 (`10.10.40.3:9000`, `ITCorner-SOC`) | Anggota Tim / Akun Aktual |
| :--- | :--- | :--- | :--- |
| **Tier 1 — Read-Only Analyst** (`soc_tier1`) | `soc_tier1` + `kibana_user` (UI Dashboards & `/app/wz-home` terbuka normal; data & tenant terkunci `read`/`kibana_all_read` oleh `soc_tier1` — **dilarang** ubah rules, user, hapus indeks, atau hapus ISM policy) | `read-only` (**0 slot lisensi** — lihat alert/case; **dilarang** buat/hapus case atau kelola org/user) | **Alan Fabrian** (`4332501011`): `alan` / `alan@itcorner.id`<br>**Laila Rezky** (`4332511025`): `laila` / `laila@itcorner.id` |
| **Tier 2 — SOC Responder** (`soc_tier2`) | `soc_tier2` + `kibana_user` (baca alert/archive, kelola saved query & visualisasi; **dilarang** kelola Security/Roles/Users) | `analyst` (**Slot Normal 2/2** — triase alert, buat/update Case, jalankan Cortex analyzer, tutup Case; **dilarang** kelola user/org) | **Nur Arsyika Juana** (`4332511023`): `arsyika` / `arsyika@itcorner.id` |
| **Tier 3 — SOC Administrator** (`soc_tier3`) | `soc_tier3` + `kibana_user` + `all_access` via `backend_roles: ["admin"]` (kelola user, role, ISM policy, index, rule & integrasi) | `org-admin` (**Slot Normal 1/2** `analyst@itcorner.id` + **Service 0 slot** `wazuh-api@itcorner.id` untuk integrasi otomatis Wazuh) | **Muhammad Danish** (`4332511020`): `man-danish`<br>**Afry Zacky Ardiansyahri** (`4332511019`): `zacky`<br>TheHive: `analyst@itcorner.id` (`Normal`), `wazuh-api@itcorner.id` (`Service`) |

> **Catatan `all_access` Wazuh Indexer:** Resource `all_access` bersifat *reserved* untuk `backend_roles: ["admin"]`, sehingga mapping akun `man-danish` & `zacky` ke `all_access` dilakukan melalui `PATCH /internalusers/{user}` pada `backend_roles` (`["admin","soc_tier3"]`) tanpa mengubah password eksisting.
>
> **Catatan Troubleshooting Jujur (SOP #3 RKS301 — `kibana_read_only` vs `/app/wz-home`):** Pada pengujian awal GUI Wazuh Dashboard `4.9.2`, akun `alan` yang dipetakan ke role bawaan `kibana_read_only` menampilkan error **`Application Not Found`** saat membuka `/app/wz-home` karena role tersebut menyembunyikan seluruh plugin aplikasi kecuali `/app/dashboards`. Perbaikan dilakukan dengan memindahkan `alan` & `laila` ke `kibana_user` sementara izin data & tenant tetap dikunci *read-only* oleh **`soc_tier1`**. Uji ulang (`[W6]`) mengonfirmasi menu **Indexer management → Security** tidak tampil untuk `alan`, sekaligus hasil API tetap **`W1=200`**, **`W2=403`**, **`W3=403`**, **`W4=403`**. *(Catatan: untuk menu **Server management → Security**, pembatasan API Manager juga dapat dilihat pada `rbac.db` bila diperluas.)*

## 2. Analisis *Least Privilege* & Batasan Lisensi TheHive 5 Community Edition (`5.4.11-1`)

- **Pemisahan Tugas (*Least Privilege*):** Anggota non-admin tim (AppSec/DBA) berada di **Tier 1 (`read-only`)** agar tetap memiliki visibilitas pemantauan tanpa risiko perubahan atau penghapusan bukti forensik/indeks. **Tier 2 (`analyst`)** diberi wewenang penuh siklus triase dan *incident response* di TheHive serta pembuatan visualisasi di OpenSearch, tetapi diblokir dari administrasi identitas (`manageUser` / Security API). Hanya **Tier 3 (`org-admin` / `all_access`)** yang berhak mengelola konfigurasi sistem, kebijakan retensi ISM, dan manajemen akun.
- **Transparansi Batasan Lisensi TheHive 5 Community Edition (`5.4.11-1`):** Edisi gratis *Community* membatasi maksimal **2 akun bertipe `Normal` dengan izin tulis/operasional aktif**. Oleh karena itu, arsitektur akun `ITCorner-SOC` dioptimalkan tanpa melanggar batas lisensi maupun biaya:
  1. `analyst@itcorner.id` (`type=Normal`, `profile=org-admin`) — **Slot 1/2** (administrasi organisasi & case).
  2. `arsyika@itcorner.id` (`type=Normal`, `profile=analyst`) — **Slot 2/2** (responden insiden Tier 2).
  3. `wazuh-api@itcorner.id` (`type=Service`, `profile=org-admin`) — **0 slot** (akun layanan khusus API Key integrasi otomatis `custom-w2thive`).
  4. `alan@itcorner.id` & `laila@itcorner.id` (`type=Normal`, `profile=read-only`) — **0 slot** (izin baca saja, bebas kuota lisensi).

## 3. Rekap Uji Akses Positif & Negatif Terverifikasi (`2026-12-25` WIB)

| Kode | Platform & Timestamp (WIB) | Akun & Peran | Aksi Uji | Status HTTP | Hasil & Bukti |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **`W1`** | Wazuh Indexer (`10.10.40.2`)<br>`2026-12-25T20:42:00+0700` | `alan` (`soc_tier1` + `kibana_read_only`) | `GET /wazuh-alerts-*/_count` | **`200 OK`** | **Lulus (Positif)** — membaca `777.937` dokumen alert |
| **`W2`** | Wazuh Indexer (`10.10.40.2`)<br>`2026-12-25T20:42:00+0700` | `alan` (`soc_tier1` + `kibana_read_only`) | `GET /_plugins/_security/api/internalusers` | **`403 Forbidden`** | **Lulus (Negatif)** — ditolak (`No permission to access REST API`) |
| **`W3`** | Wazuh Indexer (`10.10.40.2`)<br>`2026-12-25T20:42:00+0700` | `alan` (`soc_tier1` + `kibana_read_only`) | `DELETE /wazuh-alerts-4.x-2026.12.25` | **`403 Forbidden`** | **Lulus (Negatif)** — ditolak (`no permissions for [indices:admin/delete]`) |
| **`W4`** | Wazuh Indexer (`10.10.40.2`)<br>`2026-12-25T20:42:00+0700` | `alan` (`soc_tier1` + `kibana_read_only`) | `DELETE /_plugins/_ism/policies/wazuh-7d-retention` | **`403 Forbidden`** | **Lulus (Negatif)** — ditolak (`no permissions for [cluster:admin/opendistro/ism/policy/delete]`) |
| **`T1`** | TheHive 5 (`10.10.40.3:9000`)<br>`2026-12-25T20:56:18+0700` | `alan@itcorner.id` (`read-only`) | `POST /api/v1/query` (`listCase`) | **`200 OK`** | **Lulus (Positif)** — membaca 4 Case (`#1–#4`) |
| **`T2`** | TheHive 5 (`10.10.40.3:9000`)<br>`2026-12-25T20:56:18+0700` | `alan@itcorner.id` (`read-only`) | `POST /api/v1/case` (buat Case baru) | **`403 Forbidden`** | **Lulus (Negatif)** — ditolak (`permission manageCase/create... read-only`) |
| **`T3`** | TheHive 5 (`10.10.40.3:9000`)<br>`2026-12-25T20:56:18+0700` | `arsyika@itcorner.id` (`analyst`) | `POST /api/v1/user` (buat user baru) | **`403 Forbidden`** | **Lulus (Negatif)** — ditolak (`permission manageUser`) |

- **Raw Log Wazuh (`W1–W6`):** [`raw/rbac_negative_wazuh_tier1.txt`](raw/rbac_negative_wazuh_tier1.txt)
- **Raw Log TheHive 5 (`T1–T4`, cookie JWT tersanitasi):** [`raw/rbac_negative_thehive_tier1.txt`](raw/rbac_negative_thehive_tier1.txt)

## 4. Bukti Screenshot GUI (`screenshots/`)

| No | File Screenshot | Keterangan |
| :---: | :--- | :--- |
| 1 | [`screenshots/wazuh_security_roles_3_tiers.png`](screenshots/wazuh_security_roles_3_tiers.png) | Daftar 3 custom role (`soc_tier1`, `soc_tier2`, `soc_tier3`) di OpenSearch Security |
| 2 | [`screenshots/wazuh_security_internal_users_5_members.png`](screenshots/wazuh_security_internal_users_5_members.png) | Daftar 5 akun tim (`alan`, `laila`, `arsyika`, `man-danish`, `zacky`) dengan `backend_roles` masing-masing |
| 3 | [`screenshots/wazuh_login_alan_tier1_overview.png`](screenshots/wazuh_login_alan_tier1_overview.png) | Login live sebagai `alan` (Tier 1) pada `/app/wz-home` pasca-penyesuaian `kibana_user` |
| 4 | [`screenshots/wazuh_login_alan_tier1_discover_readonly.png`](screenshots/wazuh_login_alan_tier1_discover_readonly.png) | Halaman Discover `wazuh-alerts-*` (`4.843` hits) saat login sebagai `alan` |
| 5 | [`screenshots/wazuh_login_alan_tier1_no_indexer_security_menu.jpg`](screenshots/wazuh_login_alan_tier1_no_indexer_security_menu.jpg) | Sidebar Wazuh Dashboard saat login `alan` menunjukkan menu **Indexer management → Security** tidak tersedia |
| 6 | [`screenshots/thehive_itcorner_soc_users_3_profiles.png`](screenshots/thehive_itcorner_soc_users_3_profiles.png) | Daftar 5 akun TheHive 5 (`ITCorner-SOC`) dengan 3 profile (`read-only`, `analyst`, `org-admin`) |

## Checklist Bukti Wajib
- [x] Screenshot **daftar Roles** (`soc_tier1`, `soc_tier2`, `soc_tier3`) di **Wazuh Dashboard / OpenSearch Security**.
- [x] Screenshot **daftar Internal Users** (5 user tim: `alan`, `laila`, `arsyika`, `man-danish`, `zacky`) di **Wazuh Dashboard / OpenSearch Security**.
- [x] Screenshot **Wazuh Dashboard login sebagai `alan`** (overview, discover, dan tidak adanya menu Indexer Security).
- [x] Screenshot **daftar Users & Profiles** (3 profile: `read-only`, `analyst`, `org-admin`, termasuk `Service` account) di **TheHive 5 (`ITCorner-SOC`)**.
- [x] Raw HTTP response **`200 OK` & `403 Forbidden`** uji akses positif & negatif **Tier 1 & Tier 2** (`raw/rbac_negative_wazuh_tier1.txt`, `raw/rbac_negative_thehive_tier1.txt`).
- [x] *(Nilai tambah 80–100)* Penjelasan pemetaan peran ke tingkatan analis **Tier 1–3**, alasan *least privilege*, dan catatan transparan batas lisensi TheHive 5 Community Edition.
