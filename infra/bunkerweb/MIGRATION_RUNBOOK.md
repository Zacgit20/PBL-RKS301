# Runbook Migrasi WAF: Nginx + ModSecurity ➔ BunkerWeb Linux Native (+ Web UI)

**Target Host:** `web-server` (`10.10.10.2` / VLAN 10 DMZ) & `soc-siem` (`10.10.40.2` / VLAN 40 SOC)  
**Sistem Operasi Web VM:** Ubuntu 24.04.3 LTS (`2 vCPU`, `~3.8 GiB RAM`, disk `/` `16 GiB`)  
**Layanan Backend yang Tidak Boleh Terganggu:** `itcorner_web` (`127.0.0.1:5000`), `itcorner_redis` (`127.0.0.1:6379`), `itcorner_mailpit` (`127.0.0.1:1025`, `127.0.0.1:8025`), `wazuh-agent`.

---

## Fase 2: Backup & Pra-Syarat DNS/Egress di VM Web (`10.10.10.2`)

1. **Pastikan tidak ada perubahan paralel:** Koordinasikan dengan anggota tim agar tidak ada yang mengubah `/etc/nginx` atau sertifikat SSL saat proses migrasi berjalan.
2. **Cek kondisi host & kontainer aktif:**
   ```bash
   ssh web
   free -h
   df -h / /var
   sudo docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
   ```
   Pastikan `itcorner_web`, `itcorner_mailpit`, dan `itcorner_redis` berstatus `Up`.
3. **Verifikasi & perbaiki DNS resolver ke OPNsense (`10.10.10.1`) sebelum copot Nginx:**
   Rule 4 `VLAN10_DMZ` hanya mengizinkan DNS ke `10.10.10.1`. Jika `/etc/systemd/resolved.conf` atau netplan masih mengarah ke `8.8.8.8`/`10.10.30.4`, `curl`/`apt` akan mengalami `Resolving timed out`.
   ```bash
   sudo sed -i 's/^DNS=.*/DNS=10.10.10.1/; s/^FallbackDNS=.*/#FallbackDNS=/' /etc/systemd/resolved.conf
   sudo systemctl restart systemd-resolved
   sudo resolvectl dns vlan10 10.10.10.1
   cat /etc/resolv.conf
   ```
   *(Pastikan juga `nameservers` pada `/etc/netplan/*.yaml` diisi `[10.10.10.1]` agar permanen setelah reboot).*
   Uji egress HTTPS ke repositori instalasi:
   ```bash
   curl -fsSI --max-time 5 https://github.com | head -n 1
   curl -fsSI --max-time 5 https://nginx.org | head -n 1
   curl -fsSI --max-time 5 https://packagecloud.io | head -n 1
   ```
4. **Backup konfigurasi lama (wajib sebelum uninstall Nginx):**
   ```bash
   BACKUP_DIR="/root/backup-nginx-modsec-$(date +%Y%m%d-%H%M)"
   sudo mkdir -p "${BACKUP_DIR}"
   sudo cp -a /etc/nginx "${BACKUP_DIR}/nginx"
   sudo cp -a /var/ossec/etc/ossec.conf "${BACKUP_DIR}/ossec.conf"
   sudo ls -la "${BACKUP_DIR}" "${BACKUP_DIR}/nginx/ssl"
   ```

---

## Fase 3: Copot Nginx Ubuntu & Install BunkerWeb Native v1.6.20 (+ Web UI)

BunkerWeb Linux native mewajibkan paket `nginx` resmi dari repositori `nginx.org` (bukan paket bawaan Ubuntu `1.24.0`).

1. **Hentikan dan purge Nginx + ModSecurity Ubuntu:**
   ```bash
   sudo systemctl disable --now nginx || true
   sudo apt-get purge -y nginx nginx-common libnginx-mod-http-modsecurity libnginx-mod-http-ndk modsecurity-crs
   sudo apt-get autoremove -y
   ```
2. **Pastikan port `80` & `443` kosong dan aplikasi Flask tetap hidup:**
   ```bash
   ss -tulpn | grep -E ":(80|443|5000|6379|1025|8025)\b"
   curl -s http://127.0.0.1:5000/health
   ```
3. **Download & jalankan installer resmi dari GitHub Releases:**
   ```bash
   cd /tmp
   curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/latest/download/install-bunkerweb.sh
   curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/latest/download/install-bunkerweb.sh.sha256
   sha256sum -c install-bunkerweb.sh.sha256
   chmod +x install-bunkerweb.sh
   sudo ./install-bunkerweb.sh --yes
   ```
   *(Opsional — akselerasi unduhan paket `bunkerweb` ~170 MB jika `repo.bunkerweb.io` lambat pada 1 koneksi `apt`):*
   Jika `apt` terlalu lambat, tekan `Ctrl+C`, lalu gunakan `aria2c` 16 koneksi paralel langsung ke cache `apt`:
   ```bash
   sudo apt-get install -y aria2
   read -r URL FILE _ < <(apt-get --print-uris download bunkerweb | grep "^'" | tr -d "'")
   sudo rm -f "/var/cache/apt/archives/partial/${FILE}"*
   sudo aria2c -x 16 -s 16 -k 1M -c -d /var/cache/apt/archives -o "$FILE" "$URL"
   sudo /tmp/install-bunkerweb.sh --yes
   ```
4. **Verifikasi 3 service BunkerWeb aktif:**
   ```bash
   dpkg -l | grep -iE "bunkerweb|nginx"
   sudo systemctl status bunkerweb bunkerweb-scheduler bunkerweb-ui --no-pager
   ```

---

## Fase 4: Terapkan Konfigurasi, SSL, Web UI & Integrasi Wazuh

1. **Perbaiki `DNS_RESOLVERS` & pindah `API_HTTP_PORT` di `/etc/bunkerweb/variables.env`:**
   BunkerWeb API default memakai port `127.0.0.1:5000` yang bentrok dengan kontainer Flask Gunicorn (`itcorner_web`). Pindahkan API internal BunkerWeb ke `5001`, dan arahkan `DNS_RESOLVERS` ke OPNsense `10.10.10.1`:
   ```bash
   sudo sed -i 's/^DNS_RESOLVERS=.*/DNS_RESOLVERS=10.10.10.1/' /etc/bunkerweb/variables.env
   echo "API_HTTP_PORT=5001" | sudo tee -a /etc/bunkerweb/variables.env
   sudo grep -E "^(DNS_RESOLVERS|MULTISITE|UI_HOST|API_LISTEN_IP|API_HTTP_PORT)" /etc/bunkerweb/variables.env
   ```
2. **Salin sertifikat SSL custom dari backup Fase 2:**
   ```bash
   sudo mkdir -p /etc/bunkerweb/ssl
   sudo cp "${BACKUP_DIR}/nginx/ssl/itcorner.crt" /etc/bunkerweb/ssl/itcorner.crt
   sudo cp "${BACKUP_DIR}/nginx/ssl/itcorner.key" /etc/bunkerweb/ssl/itcorner.key
   sudo chown root:nginx /etc/bunkerweb/ssl/itcorner.crt /etc/bunkerweb/ssl/itcorner.key
   sudo chmod 644 /etc/bunkerweb/ssl/itcorner.crt
   sudo chmod 640 /etc/bunkerweb/ssl/itcorner.key
   ```
3. **Pasang custom snippet per-service & ModSecurity exclusion:**
   Salin file dari `infra/bunkerweb/configs/` ke `/etc/bunkerweb/configs/`:
   - `/etc/bunkerweb/configs/server-http/itcorner.id/admin-whitelist.conf` *(eksklusif untuk service `itcorner.id`, tidak mengganggu `bw-ui.local`)*
   - `/etc/bunkerweb/configs/modsec-crs/itcorner-exclusions.conf` *(rule `100010` anti-false-positive upload)*
   ```bash
   sudo chown -R nginx:nginx /etc/bunkerweb/configs
   ```
4. **Restart ke-3 service BunkerWeb & cek port:**
   ```bash
   sudo systemctl restart bunkerweb bunkerweb-scheduler bunkerweb-ui
   ss -tulpn | grep -E ":(80|443|5000|5001|7000)\b"
   ```
   Pastikan `0.0.0.0:80/443`, `127.0.0.1:5000` (Flask), `127.0.0.1:5001` (BunkerWeb API), dan `127.0.0.1:7000` (Web UI) aktif.
5. **Buka Web UI via SSH Tunnel (pakai `-C` kompresi agar ringan lewat Tailscale):**
   ```bash
   # Jika memakai alias ~/.ssh/config:
   ssh -C -N -L 7000:127.0.0.1:7000 web
   # Atau langsung via ProxyJump mgmt:
   ssh -C -N -J <user>@10.10.20.2 -L 7000:127.0.0.1:7000 <user>@10.10.10.2
   ```
   Buka `http://localhost:7000` di browser:
   - **Setup Wizard Step 2 (`UI Settings`):**
     - `Server Name`: **`bw-ui.local`** *(jangan pakai `itcorner.id` di wizard UI)*
     - `UI Host`: **`http://127.0.0.1:7000`** | `UI URL`: **`/`**
     - `Auto Let's Encrypt`: **OFF** | `Skip Public Suffix List Check`: **ON**
     - `Use Custom SSL`: **ON** (`/etc/bunkerweb/ssl/itcorner.crt` & `/etc/bunkerweb/ssl/itcorner.key`)
   - **Menu `Instances`:** Jika instance `127.0.0.1` masih tercatat pada port `5000`, ubah menjadi **`5001`** lalu **Save** hingga status menjadi **`1 up / 0 down`**.
   - **Menu `Global Settings`:**
     - `WHITELIST_IP`: `127.0.0.1` dan `10.10.20.2`
     - Matikan plugin eksternal/online: `USE_BUNKERNET=no`, `USE_BLACKLIST=no`, `USE_DNSBL=no`, `USE_CROWDSEC=no`, `USE_ANTIBOT=no`
     - `Limits`: `USE_LIMIT_REQ=yes` (`/` = `10r/s`), `USE_LIMIT_CONN=yes` (`HTTP/1` = `15`)
     - `Bad behavior`: `USE_BAD_BEHAVIOR=yes`, `THRESHOLD=15`, `COUNT_TIME=60`, `BAN_TIME=300`
     - `ModSecurity`: `USE_MODSECURITY=yes`, `USE_MODSECURITY_CRS=yes`, `Version=4`, `SecRuleEngine=On`, `SecAuditEngine=RelevantOnly`, `SecAuditLogFormat=JSON`, `SecAuditLog=/var/log/bunkerweb/modsec_audit.log`
   - **Menu `Services` ➔ `New Service` (`itcorner.id`):**
     - `Server Name`: `itcorner.id 10.10.10.2`
     - `HTTP - General`: `MAX_CLIENT_SIZE=2m`
     - `Reverse proxy` *(mode Advanced)*: `USE_REVERSE_PROXY=yes`, `REVERSE_PROXY_URL=/`, `REVERSE_PROXY_HOST=http://127.0.0.1:5000`, **`REVERSE_PROXY_HEADERS`: `X-Forwarded-Protocol ""`** *(wajib agar Gunicorn 26.2.0 tidak menolak `Contradictory scheme headers` HTTP 400)*
     - `Custom SSL`: `AUTO_LETS_ENCRYPT=no`, `REDIRECT_HTTP_TO_HTTPS=yes`, `USE_CUSTOM_SSL=yes`, Cert & Key `/etc/bunkerweb/ssl/itcorner.{crt,key}`
     - `Security - ModSecurity`: pada `modsec/anomaly_score.conf` pastikan `tx.inbound_anomaly_score_threshold=5` dan `tx.outbound_anomaly_score_threshold=4`
     - `Security - Headers`: set `REFERRER_POLICY=same-origin` *(wajib agar tidak menimpa header Flask `same-origin` yang dibutuhkan validasi CSRF HTTPS `WTF_CSRF_SSL_STRICT=True`)*; bila CSP diaktifkan, pastikan `img-src` menyertakan `'self' data: blob:` (serta origin Midtrans Sandbox jika `MIDTRANS_ENABLED=true`)
6. **Integrasikan Log & FIM ke Wazuh Agent (`web-server`) & Rule `100101` (`soc-siem`):**
   - Pada `web-server` (`/var/ossec/etc/ossec.conf`), tambahkan isi `infra/bunkerweb/wazuh-ossec-snippet.xml` (`/var/log/bunkerweb/modsec_audit.log`, `access.log`, `error.log`, serta `<syscheck>` `/etc/bunkerweb`), lalu `sudo systemctl restart wazuh-agent`.
   - Pada `soc-siem` (`/var/ossec/etc/rules/local_rules.xml`), arahkan `Rule 100101` ke `<if_sid>31333</if_sid>` (event `ModSecurity rejected a query` dari `/var/log/bunkerweb/error.log`) lalu `sudo systemctl restart wazuh-manager`.

---

## Fase 5: Pengujian & Verifikasi End-to-End

1. **Verifikasi aplikasi & CI/CD Healthcheck (dari `web-server` / Management `10.10.20.2`):**
   ```bash
   curl -k -i --resolve itcorner.id:443:10.10.10.2 https://itcorner.id/health
   curl -k -I https://10.10.10.2/login
   bash infra/scripts/healthcheck.sh
   ```
   Ekspektasi: `HTTP/2 200`, dan `healthcheck.sh` dari `10.10.20.2` lulus tanpa terkena rate-limit/ban.
2. **Verifikasi WAF, Access Control & Anti-DoS (dari Kali Linux `10.10.60.2`):**
   ```bash
   bash infra/scripts/test_waf_attacks.sh https://10.10.10.2 --dos
   ```
   Ekspektasi:
   - `/health` & `/login`: `HTTP 200`
   - `Host: evil.invalid`: `HTTP 404` / drop (`000`/`444`/`403`)
   - `/admin` dari `10.10.60.2`: `HTTP 403`
   - SQLi & XSS: `HTTP 403`
   - Burst `--dos` (30 request cepat ke `/login`): memicu `429`/`403` dan IP Kali muncul di menu **Bans** Web UI (uji **Unban** dari UI).
3. **Verifikasi SOC / Wazuh SIEM (`10.10.40.2`):**
   - Pastikan `/var/log/bunkerweb/modsec_audit.log` mencatat JSON transaksi serangan.
   - Pastikan **Wazuh `Rule 100101`** (Level 10, MITRE `T1190`, `T1059.007`) terpicu di Threat Hunting dan mengirim alert ke Telegram Bot.
   - Cek kestabilan resource: `free -h` dan `df -h / /var`.

---

## Prosedur Rollback Cepat (Jika Terjadi Kendala Kritis)

```bash
# 1. Hentikan dan hapus paket BunkerWeb + nginx.org
sudo systemctl disable --now bunkerweb bunkerweb-scheduler bunkerweb-ui || true
sudo apt-get purge -y bunkerweb bunkerweb-ui nginx || true
sudo apt-get autoremove -y

# 2. Pasang kembali paket Nginx + ModSecurity bawaan Ubuntu 24.04
sudo apt-get update
sudo apt-get install -y nginx libnginx-mod-http-modsecurity libnginx-mod-http-ndk modsecurity-crs

# 3. Pulihkan konfigurasi Nginx, SSL, dan Wazuh dari backup
BACKUP_DIR="$(ls -dt /root/backup-nginx-modsec-* | head -n 1)"
sudo rm -rf /etc/nginx
sudo cp -a "${BACKUP_DIR}/nginx" /etc/nginx
sudo cp -a "${BACKUP_DIR}/ossec.conf" /var/ossec/etc/ossec.conf

# 4. Uji konfigurasi dan jalankan ulang layanan
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl restart wazuh-agent
curl -k -I https://10.10.10.2/health
```
