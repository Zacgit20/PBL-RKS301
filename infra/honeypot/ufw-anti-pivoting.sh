#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# ISOLASI ANTI-PIVOTING HOST UFW — HYBRID HONEYPOT SENSOR (10.10.10.3)
# RPP Rev.4: Aturan containment host pendukung firewall OPNsense HP01–HP04
# ============================================================================

WAZUH_IP="${WAZUH_IP:-10.10.40.2}"
MGMT_IP="${MGMT_IP:-10.10.20.2}"
TAILNET_CIDR="${TAILNET_CIDR:-100.64.0.0/10}"
GW_IP="${GW_IP:-10.10.10.1}"

echo "[UFW] Reset dan terapkan default-deny inbound & outbound..."
ufw --force reset
ufw default deny incoming
ufw default deny outgoing

# HP02: SSH administrasi host dipindah ke TCP 22222 (hanya dari Management & Tailnet)
ufw allow from "${MGMT_IP}" to any port 22222 proto tcp comment "HP02-Admin-SSH-Mgmt"
ufw allow from "${TAILNET_CIDR}" to any port 22222 proto tcp comment "HP02-Admin-SSH-Tailnet"

# HP01: Port umpan Cowrie (22, 23) & OpenCanary (21, 80, 3306, 3389, 5432, 8080)
for port in 21 22 23 80 3306 3389 5432 8080; do
  ufw allow in on ens160 to any port "${port}" proto tcp comment "HP01-Decoy-Port-${port}"
done

# HP03: Egress HANYA ke Wazuh SIEM (10.10.40.2 TCP 1514/1515)
ufw allow out to "${WAZUH_IP}" port 1514 proto tcp comment "HP03-Wazuh-Events"
ufw allow out to "${WAZUH_IP}" port 1515 proto tcp comment "HP03-Wazuh-Enroll"

# DNS & NTP terbatas ke gateway OPNsense DMZ
ufw allow out to "${GW_IP}" port 53 proto udp comment "DNS-Gateway"
ufw allow out to "${GW_IP}" port 123 proto udp comment "NTP-Gateway"

ufw --force enable
ufw logging on
ufw status verbose
