# KM-2 — Pengumpulan Log Terpusat (`12%`)

**Status:** **~50% (Log sudah masuk Wazuh, bukti wajib belum dikumpulkan)**  
**Kriteria Keberterimaan:** Seluruh sumber KM-1 terkumpul dalam satu penyimpanan yang bisa dicari, **NTP drift `<= 2 detik`**, **retensi minimal 7 hari**, plus **(RPS P-09)** `5 saved queries` di OpenSearch.

## Perintah Cepat Ambil Bukti Raw (Simpan ke `raw/`)

### 1. Bukti NTP Sync `<= 2s` (Linux & Windows)
```bash
# Jalankan pada mgmt-server (10.10.20.2) untuk cek seluruh VM Linux
for ip in 10.10.10.2 10.10.20.2 10.10.30.2 10.10.30.3 10.10.40.2 10.10.40.3 10.10.60.2; do
  echo "=== $ip ==="
  ssh danish@$ip "timedatectl status | grep -E 'Time zone|synchronized|Local time'; chronyc tracking 2>/dev/null | grep -E 'Last offset|System time' || true"
done
```
```powershell
# Jalankan pada DC01 (10.10.20.3) & win-client (10.10.50.10)
w32tm /query /status
```

### 2. Bukti Policy Retensi ISM `>= 7` Hari (di `soc-siem` `10.10.40.2`)
```bash
curl -sk -u admin https://127.0.0.1:9200/_plugins/_ism/policies?pretty
```

### 3. Bukti Kesehatan Agent Wazuh (di `soc-siem`)
```bash
sudo /var/ossec/bin/agent_control -l
```

## Checklist Bukti Wajib
- [ ] **1 query OpenSearch** yang menampilkan **`>= 4` sumber berbeda** dalam satu hasil (mis. `win-server`, `win-client`, `web-server`, `soc-siem/suricata`) — screenshot + export JSON ke `raw/`.
- [ ] Bukti **NTP drift `<= 2 detik`** tiap host (`raw/ntp_sync.txt`).
- [ ] Bukti **policy ISM retensi `>= 7 hari`** (`raw/ism_policy.json` + screenshot Index Management).
- [ ] Bukti **`5 saved queries`** di OpenSearch Dashboards (RPS P-09).
- [ ] Output `agent_control -l` (`raw/wazuh_agents.txt`) — nilai tambah *Melampaui (80–100)*.
