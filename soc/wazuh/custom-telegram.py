#!/usr/bin/env python3
"""
Skrip Integrasi Real-Time Alerting Wazuh SIEM ke Telegram Bot API
Proyek: PBL-RKS301 - Well-Architected SOC 1 (ITCorner.id)
Lokasi di Server Wazuh (10.10.40.2): /var/ossec/integrations/custom-telegram
"""

from datetime import datetime, timedelta, timezone
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request

BULAN_ID = (
    "",
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)
WIB_TZ = timezone(timedelta(hours=7))


def format_timestamp_wib(raw_ts: str) -> str:
    """Format timestamp ISO 8601 Wazuh menjadi format ringkas WIB (mis. 25 Des 2026, 18:30:40 WIB)."""
    if not raw_ts or raw_ts == "N/A":
        return raw_ts or "N/A"
    try:
        normalized = str(raw_ts).strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
        dt = datetime.fromisoformat(normalized).astimezone(WIB_TZ)
        return f"{dt.day:02d} {BULAN_ID[dt.month]} {dt.year}, {dt:%H:%M:%S} WIB"
    except Exception:
        return str(raw_ts)


def extract_src_ip(alert_json: dict) -> str:
    data = alert_json.get("data", {}) or {}
    transaction = data.get("transaction", {}) if isinstance(data.get("transaction"), dict) else {}
    flow = data.get("flow", {}) if isinstance(data.get("flow"), dict) else {}
    ip = (
        data.get("srcip")
        or data.get("src_ip")
        or flow.get("src_ip")
        or data.get("src_host")
        or data.get("client_ip")
        or transaction.get("client_ip")
    )
    if ip:
        return str(ip)
    syscheck = alert_json.get("syscheck", {}) or {}
    if isinstance(syscheck, dict) and syscheck.get("path"):
        return f"Lokal host (FIM: {syscheck['path']})"
    return "Lokal host (event non-jaringan)"


def send_telegram_notification(alert_file_path: str, api_key: str, hook_url: str = "") -> None:
    with open(alert_file_path, "r", encoding="utf-8") as alert_file:
        alert_json = json.load(alert_file)

    rule = alert_json.get("rule", {}) or {}
    if "vulnerability-detector" in set(rule.get("groups", []) or []) or str(rule.get("id", "")) in {"23502", "23503", "23504", "23505", "23506"}:
        return
    agent = alert_json.get("agent", {}) or {}
    predecoder = alert_json.get("predecoder", {}) or {}

    rule_id = html.escape(str(rule.get("id", "N/A")))
    severity_level = html.escape(str(rule.get("level", "N/A")))
    description = html.escape(str(rule.get("description", "Tidak ada deskripsi")))
    agent_name = html.escape(str(predecoder.get("hostname") or agent.get("name", "Unknown Host")))
    agent_ip = html.escape(str(agent.get("ip") or alert_json.get("location", "10.10.40.2")))
    src_ip = html.escape(str(extract_src_ip(alert_json)))
    timestamp = html.escape(format_timestamp_wib(str(alert_json.get("timestamp", "N/A"))))

    if "|" in api_key:
        bot_token, chat_id = api_key.split("|", 1)
    else:
        bot_token = api_key
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    bot_token = bot_token.strip()
    chat_id = chat_id.strip()

    if not bot_token or not chat_id:
        sys.stderr.write("[ERROR] BOT_TOKEN atau CHAT_ID Telegram kosong.\n")
        sys.exit(1)

    telegram_endpoint = (
        hook_url.strip()
        if hook_url.strip().startswith("https://api.telegram.org/")
        else f"https://api.telegram.org/bot{bot_token}/sendMessage"
    )

    message_text = (
        "🚨 <b>ITCORNER.ID SOC SECURITY ALERT</b> 🚨\n\n"
        f"• <b>Rule ID:</b> <code>{rule_id}</code>\n"
        f"• <b>Tingkat Keparahan (Level):</b> <code>{severity_level}</code>\n"
        f"• <b>Sumber Kejadian (Sensor):</b> <code>{agent_name} ({agent_ip})</code>\n"
        f"• <b>IP Penyerang / Sumber:</b> <code>{src_ip}</code>\n"
        f"• <b>Waktu Kejadian:</b> <code>{timestamp}</code>\n"
        f"• <b>Ringkasan Event:</b> {description}\n\n"
        "<i>Segera lakukan triase pada Wazuh Dashboard (10.10.40.2) &amp; eskalasi Case ke TheHive (10.10.40.3).</i>"
    )

    payload = json.dumps({
        "chat_id": chat_id,
        "text": message_text,
        "parse_mode": "HTML",
    }).encode("utf-8")

    req = urllib.request.Request(
        telegram_endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            response.read()
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="replace")
        sys.stderr.write(f"[ERROR] Telegram API HTTP {err.code}: {err_body}\n")
        sys.exit(1)
    except urllib.error.URLError as err:
        sys.stderr.write(f"[ERROR] Gagal mengirim alert ke Telegram: {err}\n")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.stderr.write("Usage: custom-telegram <alert_file> <BOT_TOKEN|CHAT_ID> [hook_url]\n")
        sys.exit(1)

    send_telegram_notification(
        alert_file_path=sys.argv[1],
        api_key=sys.argv[2],
        hook_url=sys.argv[3] if len(sys.argv) > 3 else "",
    )
