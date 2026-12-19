#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# SKRIP PENGUJIAN DETEKSI BUNKERWEB WAF (SQLi & XSS) — RPP Rev.4
# Sumber Uji: kali (10.10.60.2 - VLAN 60 Security Testing)
# Target    : web-server (10.10.10.2 - VLAN 10 DMZ)
# ============================================================================

TARGET_URL="${1:-https://10.10.10.2}"

echo "=== [1/3] Menguji Akses Normal ke Endpoint Katalog / Health ==="
NORMAL_CODE=$(curl -k -s -o /dev/null -w "%{http_code}" "${TARGET_URL}/health")
echo "Status Akses Normal (/health): HTTP ${NORMAL_CODE} (Ekspektasi: 200)"

echo "=== [2/3] Menguji Serangan SQL Injection pada Pencarian Katalog (/) ==="
SQLI_CODE=$(curl -k -s -o /dev/null -w "%{http_code}" "${TARGET_URL}/?q=1'%20OR%20'1'='1")
echo "Status Serangan SQLi: HTTP ${SQLI_CODE} (Ekspektasi: 403 Forbidden dari BunkerWeb WAF)"

echo "=== [3/3] Menguji Serangan Cross-Site Scripting (XSS) pada Pencarian (/) ==="
XSS_CODE=$(curl -k -s -o /dev/null -w "%{http_code}" "${TARGET_URL}/?q=<script>alert(1)</script>")
echo "Status Serangan XSS : HTTP ${XSS_CODE} (Ekspektasi: 403 Forbidden dari BunkerWeb WAF)"
