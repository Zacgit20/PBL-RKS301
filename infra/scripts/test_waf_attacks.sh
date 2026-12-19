#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# SKRIP PENGUJIAN WAF BUNKERWEB, ACCESS CONTROL, & L7 DOS - ITCORNER.ID
# Penggunaan: ./test_waf_attacks.sh [TARGET_URL] [--dos]
# Default   : TARGET_URL="https://10.10.10.2"
# ============================================================================

TARGET_URL="https://10.10.10.2"
RUN_DOS=false

for arg in "$@"; do
  case "${arg}" in
    --dos)
      RUN_DOS=true
      ;;
    http://*|https://*)
      TARGET_URL="${arg%/}"
      ;;
    -h|--help)
      echo "Penggunaan: $0 [TARGET_URL] [--dos]"
      exit 0
      ;;
    *)
      echo "Argumen tidak dikenal: ${arg}" >&2
      echo "Penggunaan: $0 [TARGET_URL] [--dos]" >&2
      exit 1
      ;;
  esac
done

CURL_COMMON=(-k -s -o /dev/null --max-time 5)

echo "Target pengujian: ${TARGET_URL}"
echo ""

echo "=== [1/6] Menguji Akses Normal Endpoint /health ==="
HEALTH_CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/health" || echo "000")
echo "Status /health         : HTTP ${HEALTH_CODE} (Ekspektasi: 200)"

echo "=== [2/6] Menguji Akses Normal Halaman /login ==="
LOGIN_CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/login" || echo "000")
echo "Status /login          : HTTP ${LOGIN_CODE} (Ekspektasi: 200)"

echo "=== [3/6] Menguji Host Header Asing (Host: evil.invalid) ==="
FOREIGN_HOST_CODE=$(curl "${CURL_COMMON[@]}" -H "Host: evil.invalid" -w "%{http_code}" "${TARGET_URL}/health" || echo "000")
echo "Status Host Asing      : HTTP ${FOREIGN_HOST_CODE} (Ekspektasi: 404/444/000 drop atau 403)"

echo "=== [4/6] Menguji IP Whitelist /admin dari Host Non-Whitelist ==="
ADMIN_CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/admin" || echo "000")
echo "Status /admin          : HTTP ${ADMIN_CODE} (Ekspektasi: 403 dari non-whitelist, mis. Kali 10.10.60.2)"

echo "=== [5/6] Menguji Serangan SQL Injection (OWASP CRS 942xxx) ==="
SQLI_CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/?q=1'%20OR%20'1'='1" || echo "000")
echo "Status Serangan SQLi   : HTTP ${SQLI_CODE} (Ekspektasi: 403 Forbidden dari WAF)"

echo "=== [6/6] Menguji Serangan Cross-Site Scripting (OWASP CRS 941xxx) ==="
XSS_CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/?q=%3Cscript%3Ealert(1)%3C/script%3E" || echo "000")
echo "Status Serangan XSS    : HTTP ${XSS_CODE} (Ekspektasi: 403 Forbidden dari WAF)"

if [ "${RUN_DOS}" = true ]; then
  echo ""
  echo "=== [7/7] Menguji Mitigasi L7 DoS / Rate-Limit Burst (30 request cepat ke /login) ==="
  COUNT_200=0
  COUNT_429=0
  COUNT_403=0
  COUNT_OTHER=0

  for _ in $(seq 1 30); do
    CODE=$(curl "${CURL_COMMON[@]}" -w "%{http_code}" "${TARGET_URL}/login" || echo "000")
    case "${CODE}" in
      200) COUNT_200=$((COUNT_200 + 1)) ;;
      429) COUNT_429=$((COUNT_429 + 1)) ;;
      403) COUNT_403=$((COUNT_403 + 1)) ;;
      *)   COUNT_OTHER=$((COUNT_OTHER + 1)) ;;
    esac
  done

  echo "Hasil Burst 30 Request : HTTP 200=${COUNT_200}, HTTP 429=${COUNT_429}, HTTP 403=${COUNT_403}, Lainnya=${COUNT_OTHER}"
  if [ $((COUNT_429 + COUNT_403)) -gt 0 ]; then
    echo "Mitigasi L7 DoS        : TERPICU (HTTP 429/403 = $((COUNT_429 + COUNT_403)) request ditahan)"
  else
    echo "Mitigasi L7 DoS        : TIDAK TERPICU (cek apakah IP penguji masuk WHITELIST_IP atau rate limit belum terlampaui)"
  fi
fi
