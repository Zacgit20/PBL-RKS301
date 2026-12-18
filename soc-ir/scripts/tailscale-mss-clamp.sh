#!/bin/bash
# Mengatasi Path MTU Blackhole antara container Docker (MTU 1500) di VLAN 40
# dan akses admin jarak jauh melalui Tailscale VPN (MTU 1280 / MSS 1240).
# Lokasi target pada VM-09 (10.10.40.3): /usr/local/sbin/tailscale-mss-clamp.sh

set -euo pipefail

ip route replace 100.64.0.0/10 via 10.10.40.1 dev vlan40 mtu 1280 advmss 1240

iptables -t mangle -C FORWARD -i vlan40 -s 100.64.0.0/10 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1240 2>/dev/null || \
  iptables -t mangle -I FORWARD -i vlan40 -s 100.64.0.0/10 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1240

iptables -t mangle -C FORWARD -o vlan40 -d 100.64.0.0/10 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1240 2>/dev/null || \
  iptables -t mangle -I FORWARD -o vlan40 -d 100.64.0.0/10 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1240
