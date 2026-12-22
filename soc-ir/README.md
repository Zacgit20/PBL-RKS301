# SOC-IR Stack — VM-09 (`10.10.40.3`, VLAN 40)

Paket konfigurasi terverifikasi untuk **VM-09 SOC-IR Stack** pada proyek **PBL-RKS301: ITCorner.id (Well-Architected SOC 1)**.

## Ringkasan Komponen & Port

| Layanan | Versi Terverifikasi | Port Host | Akses Internal Docker (`soc_ir_net`) | Keterangan |
| :--- | :--- | :---: | :--- | :--- |
| **TheHive** | `strangebee/thehive:5.4` (`5.4.11-1`) | `9000/tcp` | `http://thehive:9000` | Case Management, backend Cassandra 4.1 + Elasticsearch 7.17 + `localfs` |
| **Cortex** | `thehiveproject/cortex:3.1.1-1` | `9001/tcp` | `http://cortex:9001` | Analyzer engine (`MISP_2_1`, `VirusTotal_GetReport_3_1`, `Abuse_Finder_3_0`) |
| **MISP** | `MISP/misp-docker` (`3.0.0`) | `80/tcp`, `443/tcp` | `https://misp-nginx:8443` | Threat Intelligence feeds (OSINT) & enrichment `virustotal_public` |
| **Wazuh Agent** | `4.x` | Outbound `1514/1515` | — | Melapor ke Wazuh SIEM Manager (`10.10.40.2`) |

> **Catatan Arsitektur:**
> - **Attachment Storage (`localfs`):** TheHive 5.4 single-node menggunakan `storage.provider = localfs` (`/opt/thp/thehive/files`), menghindari ketergantungan image publik MinIO yang sudah ditarik dari registry sekaligus menghemat ~384 MiB RAM.
> - **Total RAM Aktual (10 Container):** ~6.3 GiB pada VM 12 GiB RAM + 4 GiB Swap (masih menyisakan ~5 GiB RAM bebas).
> - **Tailscale MSS Clamping:** Layanan `tailscale-mss-clamp.service` menerapkan `mtu 1280` & `TCPMSS --set-mss 1240` agar aset web besar dari container Docker (MTU 1500) tidak mengalami *Path MTU Blackhole* saat diakses melalui Tailscale VPN (MTU 1280).

---

## Struktur Direktori

```text
soc-ir/
├── README.md
├── thehive-cortex/
│   ├── docker-compose.yml
│   ├── .env.example
│   ├── thehive/application.conf.example
│   └── cortex/application.conf.example
├── misp/
│   ├── docker-compose.override.yml
│   └── .env.example
├── incident-response/
│   ├── IR-RUNBOOK.md
│   ├── PLAYBOOKS-TH01-TH12.md
│   ├── POST-INCIDENT-REPORT-TEMPLATE.md
│   ├── FALSE-POSITIVE-TUNING.md
│   └── THEHIVE-CASE-TEMPLATES.md
└── scripts/
    ├── tailscale-mss-clamp.sh
    └── tailscale-mss-clamp.service
```

---

## Panduan Deployment Cepat (Ubuntu 24.04 LTS — `10.10.40.3`)

### 1. Prasyarat Host VM-09
- Spesifikasi minimum terverifikasi: **4 vCPU**, **12 GiB RAM** (+ 4 GiB swapfile), **≥ 100 GiB disk**, NIC VMXNET3 di **VLAN 40 (`10.10.40.3/29`, gw `10.10.40.1`)**.
- Parameter kernel wajib Elasticsearch:
  ```bash
  echo "vm.max_map_count=262144" | sudo tee /etc/sysctl.d/99-soc-ir.conf
  sudo sysctl --system
  ```
- Install Docker Engine & Docker Compose plugin (`docker-ce`, `docker-compose-plugin`), lalu tambahkan user ke grup `docker`.

### 2. Deploy TheHive 5.4 + Cortex 3.1.1
```bash
sudo mkdir -p /opt/soc-ir/thehive-cortex/thehive/files /opt/soc-ir/thehive-cortex/cortex
sudo mkdir -p /tmp/cortex-jobs && sudo chmod 1777 /tmp/cortex-jobs
# Salin isi soc-ir/thehive-cortex/ ke /opt/soc-ir/thehive-cortex/
# Buat .env, thehive/application.conf, dan cortex/application.conf dari file *.example
cd /opt/soc-ir/thehive-cortex
docker compose up -d
```

### 3. Pasang Tailscale MSS Clamping Permanen
```bash
sudo cp scripts/tailscale-mss-clamp.sh /usr/local/sbin/tailscale-mss-clamp.sh
sudo chmod +x /usr/local/sbin/tailscale-mss-clamp.sh
sudo cp scripts/tailscale-mss-clamp.service /etc/systemd/system/tailscale-mss-clamp.service
sudo systemctl daemon-reload
sudo systemctl enable --now tailscale-mss-clamp.service
```

### 4. Deploy MISP 3.0 (`https://10.10.40.3`)
```bash
git clone https://github.com/MISP/misp-docker.git /opt/soc-ir/misp
cd /opt/soc-ir/misp
cp template.env .env
# Sesuaikan .env mengikuti soc-ir/misp/.env.example dan salin docker-compose.override.yml

# Buat self-signed SSL cert dengan SAN untuk misp-nginx (non-root UID 101)
sudo mkdir -p ./ssl
sudo openssl req -x509 -nodes -newkey rsa:4096 -days 365 \
  -subj "/CN=10.10.40.3/O=ITCorner-SOC" \
  -addext "subjectAltName=IP:10.10.40.3,DNS:misp-nginx,DNS:localhost" \
  -keyout ./ssl/key.pem -out ./ssl/cert.pem
sudo chown -R 101:101 ./ssl && sudo chmod 640 ./ssl/key.pem && sudo chmod 644 ./ssl/cert.pem

docker compose pull
docker compose up -d
```

### 5. Integrasi Wazuh SIEM (`10.10.40.2`) → TheHive 5 (`10.10.40.3`)
Lihat skrip dan konfigurasi pada:
- `itcorner-id/config/wazuh/custom-w2thive`
- `itcorner-id/config/wazuh/ossec_thehive_integration.conf`

### 6. Verifikasi End-to-End Teruji
1. Alert Wazuh Level ≥ 10 terkirim otomatis melalui `wazuh-integratord` (`custom-w2thive`) ke `http://10.10.40.3:9000/api/v1/alert` lengkap dengan ekstraksi observable IP & URI.
2. Analis mempromosikan Alert menjadi Case di organisasi `ITCorner-SOC`.
3. Cortex (`http://cortex:9001`) menjalankan analyzer **`MISP_2_1`** (query `https://10.10.40.3`) dan **`VirusTotal_GetReport_3_1`**, serta modul MISP **`virustotal_public`** memperkaya attribute IoC.
4. Case ditutup dengan resolusi `TruePositive` / `NoImpact` dan metrik waktu (*Detection, Triage, Resolution*).

---

## Paket Dokumentasi Incident Response (`incident-response/`)

- [IR-RUNBOOK.md](incident-response/IR-RUNBOOK.md) — Master Incident Response Runbook berbasis NIST SP 800-61 untuk arsitektur **13 VM (RPP Rev.4)** (RACI 5 anggota, SLA P1–P4, alur eskalasi, dan prosedur rollback/restore).
- [PLAYBOOKS-TH01-TH12.md](incident-response/PLAYBOOKS-TH01-TH12.md) — 12 playbook operasional terperinci untuk skenario `TH-01` s.d. `TH-12` (termasuk **VM 13 Honeypot Sensor Cowrie & OpenCanary**).
- [POST-INCIDENT-REPORT-TEMPLATE.md](incident-response/POST-INCIDENT-REPORT-TEMPLATE.md) — Template kosong PIR + contoh terisi aktual dari simulasi lab Case `#1` (`TH-01`).
- [FALSE-POSITIVE-TUNING.md](incident-response/FALSE-POSITIVE-TUNING.md) — Pedoman dan format pelaporan False Positive Tuning (KM-7).
- [THEHIVE-CASE-TEMPLATES.md](incident-response/THEHIVE-CASE-TEMPLATES.md) — Spesifikasi 5 Case Template siap pakai di TheHive 5 (`ITCorner-SOC`, termasuk `ITCorner-Honeypot-Deception`).
