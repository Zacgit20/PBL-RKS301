#!/usr/bin/env bash
# ============================================================================
# HOST-BASED FIREWALL HARDENING (iptables + iptables-persistent)
# Target  : db-backup (10.10.30.3, interface vlan30, VLAN 30)
# Layanan : Restic REST Server TCP/8000 (dari db-server 10.10.30.2)
#           SSH TCP/22 (dari mgmt-server 10.10.20.2)
#           Wazuh Agent (outbound ke soc-siem 10.10.40.2:1514/1515)
# Proyek  : PBL-RKS301 — Well-Architected SOC 1 (ITCorner.id)
# ============================================================================
set -euo pipefail

IFACE="vlan30"
MGMT_IP="10.10.20.2"
DB_IP="10.10.30.2"
GW_IP="10.10.30.1"
LOG_PREFIX_V4="IPTABLES-BKP-DROP: "
LOG_PREFIX_V6="IPTABLES6-BKP-DROP: "
WATCHDOG_SECONDS=90
AUTO_YES=0
SENTINEL="/tmp/.iptables_bkp_confirmed.$$"
WATCHDOG_PID=""

usage() {
  echo "Penggunaan: sudo bash $0 [--yes]"
  echo "  --yes  Lewati konfirmasi interaktif 90 detik (untuk re-run otomatis)."
}

for arg in "$@"; do
  case "${arg}" in
    --yes) AUTO_YES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERROR] Argumen tidak dikenal: ${arg}"; usage; exit 1 ;;
  esac
done

if [[ "${EUID}" -ne 0 ]]; then
  echo "[ERROR] Skrip ini harus dijalankan sebagai root (gunakan sudo)."
  exit 1
fi

if ! ip link show dev "${IFACE}" >/dev/null 2>&1; then
  echo "[ERROR] Interface '${IFACE}' tidak ditemukan di host ini."
  ip -br addr
  exit 1
fi

rollback_rules() {
  echo "[ROLLBACK] Mengembalikan policy iptables/ip6tables ke ACCEPT dan flush rules..."
  iptables -P INPUT ACCEPT || true
  iptables -P FORWARD ACCEPT || true
  iptables -P OUTPUT ACCEPT || true
  iptables -F || true
  iptables -X || true

  if command -v ip6tables >/dev/null 2>&1; then
    ip6tables -P INPUT ACCEPT || true
    ip6tables -P FORWARD ACCEPT || true
    ip6tables -P OUTPUT ACCEPT || true
    ip6tables -F || true
    ip6tables -X || true
  fi
}

cleanup_watchdog() {
  touch "${SENTINEL}"
  if [[ -n "${WATCHDOG_PID}" ]] && kill -0 "${WATCHDOG_PID}" 2>/dev/null; then
    kill "${WATCHDOG_PID}" 2>/dev/null || true
    wait "${WATCHDOG_PID}" 2>/dev/null || true
  fi
  rm -f "${SENTINEL}"
}

echo "[1/5] Memastikan paket iptables-persistent & netfilter-persistent terpasang..."
if ! dpkg-query -W -f='${Status}' iptables-persistent 2>/dev/null | grep -q "install ok installed" || \
   ! dpkg-query -W -f='${Status}' netfilter-persistent 2>/dev/null | grep -q "install ok installed"; then
  echo "iptables-persistent iptables-persistent/autosave_v4 boolean false" | debconf-set-selections
  echo "iptables-persistent iptables-persistent/autosave_v6 boolean false" | debconf-set-selections
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables-persistent netfilter-persistent
else
  echo "  -> Paket sudah terpasang."
fi

echo "[2/5] Menonaktifkan ufw agar tidak konflik dengan netfilter-persistent saat reboot..."
if command -v ufw >/dev/null 2>&1; then
  ufw disable || true
fi
systemctl disable ufw 2>/dev/null || true

if [[ "${AUTO_YES}" -eq 0 ]]; then
  rm -f "${SENTINEL}"
  echo "[SAFETY] Menjalankan watchdog auto-rollback ${WATCHDOG_SECONDS} detik..."
  (
    sleep "${WATCHDOG_SECONDS}"
    if [[ ! -f "${SENTINEL}" ]]; then
      logger -t iptables-db-backup "Watchdog timeout ${WATCHDOG_SECONDS}s tanpa konfirmasi; melakukan rollback ke ACCEPT." || true
      iptables -P INPUT ACCEPT || true
      iptables -P FORWARD ACCEPT || true
      iptables -P OUTPUT ACCEPT || true
      iptables -F || true
      iptables -X || true
      if command -v ip6tables >/dev/null 2>&1; then
        ip6tables -P INPUT ACCEPT || true
        ip6tables -P FORWARD ACCEPT || true
        ip6tables -P OUTPUT ACCEPT || true
        ip6tables -F || true
        ip6tables -X || true
      fi
    fi
  ) </dev/null >/dev/null 2>&1 &
  WATCHDOG_PID=$!
fi

echo "[3/5] Menerapkan ruleset IPv4 anti-lockout & least-privilege pada ${IFACE}..."
iptables -P INPUT ACCEPT
iptables -P OUTPUT ACCEPT
iptables -F
iptables -X

# Anti-lockout & stateful rules (harus di urutan paling atas)
iptables -A INPUT -i lo -j ACCEPT
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT -m conntrack --ctstate INVALID -j DROP

# Administrasi SSH hanya dari mgmt-server
iptables -A INPUT -i "${IFACE}" -p tcp -s "${MGMT_IP}" --dport 22 -m conntrack --ctstate NEW -j ACCEPT

# Layanan Restic REST Server hanya dari db-server
iptables -A INPUT -i "${IFACE}" -p tcp -s "${DB_IP}" --dport 8000 -m conntrack --ctstate NEW -j ACCEPT

# ICMP echo-request terbatas dari mgmt-server dan gateway VLAN 30
iptables -A INPUT -i "${IFACE}" -p icmp --icmp-type echo-request -s "${MGMT_IP}" -m limit --limit 5/sec --limit-burst 10 -j ACCEPT
iptables -A INPUT -i "${IFACE}" -p icmp --icmp-type echo-request -s "${GW_IP}" -m limit --limit 5/sec --limit-burst 10 -j ACCEPT

# Silent DROP trafik rutin multicast/broadcast (mis. DHCP Discover 0.0.0.0 -> 255.255.255.255) agar tidak memicu false positive alert
iptables -A INPUT -m addrtype --dst-type MULTICAST -j DROP
iptables -A INPUT -m addrtype --dst-type BROADCAST -j DROP

# Logging rate-limited sebelum default DROP
iptables -A INPUT -m limit --limit 10/min --limit-burst 20 -j LOG --log-prefix "${LOG_PREFIX_V4}" --log-level 4

# Default policies (OUTPUT tetap ACCEPT untuk Wazuh Agent, NTP, DNS, apt)
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

echo "[4/5] Menerapkan ruleset IPv6 anti-bypass (ip6tables)..."
ip6tables -P INPUT ACCEPT
ip6tables -P OUTPUT ACCEPT
ip6tables -F
ip6tables -X

ip6tables -A INPUT -i lo -j ACCEPT
ip6tables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
ip6tables -A INPUT -m conntrack --ctstate INVALID -j DROP
ip6tables -A INPUT -m limit --limit 10/min --limit-burst 20 -j LOG --log-prefix "${LOG_PREFIX_V6}" --log-level 4

ip6tables -P INPUT DROP
ip6tables -P FORWARD DROP
ip6tables -P OUTPUT ACCEPT

echo ""
echo "=== RINGKASAN RULESET AKTIF (IPv4) ==="
iptables -L -n -v --line-numbers
echo ""

if [[ "${AUTO_YES}" -eq 0 ]]; then
  echo "PENTING: Buka terminal BARU dan pastikan 'ssh backup' dari mgmt-server masih lancar sebelum konfirmasi!"
  echo "Jika tidak dikonfirmasi dalam ${WATCHDOG_SECONDS} detik, ruleset otomatis di-rollback ke ACCEPT."
  CONFIRM=""
  read -r -t "${WATCHDOG_SECONDS}" -p "Ketik YES untuk menyimpan permanen: " CONFIRM || CONFIRM=""
  if [[ "${CONFIRM}" != "YES" ]]; then
    echo ""
    echo "[BATAL] Konfirmasi bukan 'YES' (diterima: '${CONFIRM}'). Membatalkan..."
    cleanup_watchdog
    rollback_rules
    exit 1
  fi
  cleanup_watchdog
fi

echo "[5/5] Menyimpan konfigurasi permanen dengan netfilter-persistent..."
systemctl enable netfilter-persistent
netfilter-persistent save

echo ""
echo "=== ISI /etc/iptables/rules.v4 ==="
cat /etc/iptables/rules.v4
echo ""
echo "[SELESAI] Hardening iptables db-backup aktif dan tersimpan permanen."
