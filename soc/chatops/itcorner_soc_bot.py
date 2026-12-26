#!/usr/bin/env python3
"""
Bot Telegram SOC Interaktif (Read-Only ChatOps) — ITCorner.id
Proyek: PBL-RKS301 - Well-Architected SOC 1 (Politeknik Negeri Batam)
Lokasi target di server soc-siem (10.10.40.2): /opt/itcorner-soc-bot/itcorner_soc_bot.py

Berjalan berdampingan dengan /var/ossec/integrations/custom-telegram memakai
Bot Token yang sama:
  - custom-telegram : outbound sendMessage saja (alert real-time Level >= 10)
  - skrip ini       : satu-satunya consumer Long-Polling getUpdates (read-only)

100% Python standard library (tanpa dependency eksternal).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import html
import json
import logging
import os
import re
import shutil
import signal
import socket
import ssl
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

BULAN_ID = (
    "",
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)
WIB_TZ = timezone(timedelta(hours=7))

TELEGRAM_MAX_MESSAGE_LEN = 3900
WAZUH_LOCAL_SERVICE_PORTS = (
    ("wazuh-manager", 55000),
    ("wazuh-indexer", 9200),
    ("wazuh-dashboard", 443),
)
BOT_COMMANDS = [
    {"command": "help", "description": "Tampilkan daftar perintah SOC bot"},
    {"command": "status", "description": "Status layanan SIEM, Indexer, TheHive & 24h alert"},
    {"command": "agents", "description": "Ringkasan & daftar kesehatan Wazuh agents"},
    {"command": "alerts", "description": "Alert terbaru (/alerts [jumlah] [min_level])"},
    {"command": "topip", "description": "Top IP sumber/penyerang (/topip [jam])"},
    {"command": "cases", "description": "Case TheHive terbaru (/cases [jumlah])"},
]

LOGGER = logging.getLogger("itcorner-soc-bot")


# ---------------------------------------------------------------------------
# Utilitas waktu, teks, redaksi secret, dan parsing perintah
# ---------------------------------------------------------------------------

def now_wib_str() -> str:
    dt = datetime.now(WIB_TZ)
    return f"{dt.day:02d} {BULAN_ID[dt.month]} {dt.year}, {dt:%H:%M:%S} WIB"


def format_timestamp_wib(raw_ts: str | None) -> str:
    """Format timestamp ISO 8601 menjadi format ringkas WIB (mis. 25 Des 2026, 18:30:40 WIB)."""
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


def format_epoch_ms_wib(epoch_ms: int | float | None) -> str:
    """Format epoch milliseconds (TheHive 5) menjadi format ringkas WIB."""
    if epoch_ms is None:
        return "N/A"
    try:
        dt = datetime.fromtimestamp(float(epoch_ms) / 1000.0, tz=timezone.utc).astimezone(WIB_TZ)
        return f"{dt.day:02d} {BULAN_ID[dt.month]} {dt.year}, {dt:%H:%M:%S} WIB"
    except Exception:
        return str(epoch_ms)


def extract_src_ip(alert_doc: dict[str, Any]) -> str:
    """Ambil IP sumber dari berbagai skema log Wazuh (OPNsense, Suricata, BunkerWeb, FIM)."""
    data = alert_doc.get("data", {}) or {}
    if not isinstance(data, dict):
        data = {}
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
    syscheck = alert_doc.get("syscheck", {}) or {}
    if isinstance(syscheck, dict) and syscheck.get("path"):
        return f"Lokal host (FIM: {syscheck['path']})"
    return "Lokal host (event non-jaringan)"


def redact_secret(text: str, secrets: tuple[str, ...]) -> str:
    """Samarkan token/password agar tidak pernah bocor di log journald atau error."""
    result = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            result = result.replace(secret, "***REDACTED***")
    # Redaksi defensif untuk pola token Telegram bot<id>:<token>
    result = re.sub(r"bot\d{6,12}:[A-Za-z0-9_-]{20,}", "bot***REDACTED***", result)
    return result


def truncate_html_lines(lines: list[str], max_len: int = TELEGRAM_MAX_MESSAGE_LEN) -> str:
    """Gabung baris HTML dan potong di batas baris agar tag HTML tidak terpotong."""
    if not lines:
        return ""
    suffix = "\n<i>... (dipotong agar sesuai batas pesan Telegram)</i>"
    output_lines: list[str] = []
    current_len = 0
    truncated = False

    for idx, line in enumerate(lines):
        addition = len(line) + (1 if output_lines else 0)
        reserve = len(suffix) if idx < len(lines) - 1 else 0
        if current_len + addition + reserve > max_len:
            truncated = True
            break
        output_lines.append(line)
        current_len += addition

    if not output_lines and lines:
        # Fallback jika baris pertama sendiri melebihi batas: potong teks aman
        safe_limit = max(0, max_len - len(suffix))
        single = re.sub(r"<[^>]+>", "", lines[0])[:safe_limit]
        return html.escape(single) + suffix

    text = "\n".join(output_lines)
    if truncated:
        text += suffix
    return text


def parse_command(text: str) -> tuple[str, list[str]]:
    """Normalisasi perintah Telegram (contoh: '/status@ITCornerSOCBot arg1' -> ('/status', ['arg1']))."""
    cleaned = (text or "").strip()
    if not cleaned.startswith("/"):
        return "", []
    parts = cleaned.split()
    cmd = parts[0].split("@", 1)[0].lower()
    args = parts[1:]
    return cmd, args


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _parse_int(raw: str | None, default: int, min_val: int, max_val: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        val = int(raw.strip())
    except ValueError:
        return default
    return max(min_val, min(max_val, val))


def _parse_id_set(raw: str | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return frozenset(items)


def _clamp_arg_int(arg: str, default: int, min_val: int, max_val: int) -> int:
    try:
        val = int(arg)
    except ValueError:
        return default
    return max(min_val, min(max_val, val))


def _severity_icon_wazuh(level: int) -> str:
    if level >= 12:
        return "🔴"
    if level >= 10:
        return "🟠"
    if level >= 7:
        return "🟡"
    return "🔵"


def _severity_label_thehive(severity: int | None) -> tuple[str, str]:
    mapping = {
        4: ("🔴", "CRITICAL"),
        3: ("🟠", "HIGH"),
        2: ("🟡", "MEDIUM"),
        1: ("🔵", "LOW"),
    }
    return mapping.get(int(severity or 0), ("⚪", f"S{severity}"))


# ---------------------------------------------------------------------------
# Konfigurasi & SSL helper
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BotConfig:
    telegram_bot_token: str
    allowed_chat_ids: frozenset[str]
    allowed_user_ids: frozenset[str] = frozenset()
    wazuh_indexer_url: str = "https://127.0.0.1:9200"
    wazuh_indexer_user: str = "admin"
    wazuh_indexer_pass: str = ""
    wazuh_api_url: str = "https://127.0.0.1:55000"
    wazuh_api_user: str = "wazuh-wui"
    wazuh_api_pass: str = ""
    wazuh_verify_ssl: bool = False
    wazuh_ca_bundle: str = ""
    thehive_url: str = "http://10.10.40.3:9000"
    thehive_api_key: str = ""
    thehive_verify_ssl: bool = False
    poll_timeout: int = 25
    http_timeout: int = 10
    skip_old_updates: bool = True
    cooldown_seconds: int = 2
    topip_min_level: int = 7
    log_level: str = "INFO"

    def secret_values(self) -> tuple[str, ...]:
        return (
            self.telegram_bot_token,
            self.wazuh_indexer_pass,
            self.wazuh_api_pass,
            self.thehive_api_key,
        )


def load_config_from_env(env: dict[str, str] | os._Environ[str] | None = None) -> BotConfig:
    source = os.environ if env is None else env

    bot_token = (source.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN wajib diisi (fail-closed).")

    allowed_chat_ids = _parse_id_set(source.get("TELEGRAM_ALLOWED_CHAT_IDS"))
    if not allowed_chat_ids:
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS wajib diisi minimal 1 chat ID (fail-closed).")

    return BotConfig(
        telegram_bot_token=bot_token,
        allowed_chat_ids=allowed_chat_ids,
        allowed_user_ids=_parse_id_set(source.get("TELEGRAM_ALLOWED_USER_IDS")),
        wazuh_indexer_url=(source.get("WAZUH_INDEXER_URL") or "https://127.0.0.1:9200").strip().rstrip("/"),
        wazuh_indexer_user=(source.get("WAZUH_INDEXER_USER") or "admin").strip(),
        wazuh_indexer_pass=source.get("WAZUH_INDEXER_PASS") or "",
        wazuh_api_url=(source.get("WAZUH_API_URL") or "https://127.0.0.1:55000").strip().rstrip("/"),
        wazuh_api_user=(source.get("WAZUH_API_USER") or "wazuh-wui").strip(),
        wazuh_api_pass=source.get("WAZUH_API_PASS") or "",
        wazuh_verify_ssl=_parse_bool(source.get("WAZUH_VERIFY_SSL"), default=False),
        wazuh_ca_bundle=(source.get("WAZUH_CA_BUNDLE") or "").strip(),
        thehive_url=(source.get("THEHIVE_URL") or "http://10.10.40.3:9000").strip().rstrip("/"),
        thehive_api_key=(source.get("THEHIVE_API_KEY") or "").strip(),
        thehive_verify_ssl=_parse_bool(source.get("THEHIVE_VERIFY_SSL"), default=False),
        poll_timeout=_parse_int(source.get("POLL_TIMEOUT"), default=25, min_val=5, max_val=50),
        http_timeout=_parse_int(source.get("HTTP_TIMEOUT"), default=10, min_val=3, max_val=30),
        skip_old_updates=_parse_bool(source.get("SKIP_OLD_UPDATES"), default=True),
        cooldown_seconds=_parse_int(source.get("BOT_COOLDOWN_SECONDS"), default=2, min_val=0, max_val=30),
        topip_min_level=_parse_int(source.get("TOPIP_MIN_LEVEL"), default=7, min_val=1, max_val=15),
        log_level=(source.get("LOG_LEVEL") or "INFO").strip().upper(),
    )


def build_ssl_context(verify_ssl: bool, ca_bundle: str = "") -> ssl.SSLContext:
    if verify_ssl:
        if ca_bundle:
            return ssl.create_default_context(cafile=ca_bundle)
        return ssl.create_default_context()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _basic_auth_header(username: str, password: str) -> str:
    raw = f"{username}:{password}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: int = 10,
    ssl_context: ssl.SSLContext | None = None,
    secrets: tuple[str, ...] = (),
) -> Any:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data_bytes: bytes | None = None
    if payload is not None:
        data_bytes = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="replace")
        safe_body = redact_secret(err_body[:300], secrets)
        raise HttpApiError(err.code, f"HTTP {err.code}: {safe_body}") from None
    except urllib.error.URLError as err:
        safe_reason = redact_secret(str(err.reason), secrets)
        raise HttpApiError(0, f"Koneksi gagal: {safe_reason}") from None
    except TimeoutError:
        raise HttpApiError(0, "Koneksi timeout") from None
    except json.JSONDecodeError as err:
        raise HttpApiError(0, f"Respons JSON tidak valid: {err}") from None


class HttpApiError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


# ---------------------------------------------------------------------------
# Klien API: Telegram, Wazuh Indexer, Wazuh Manager API, TheHive 5
# ---------------------------------------------------------------------------

class TelegramClient:
    def __init__(self, bot_token: str, http_timeout: int = 10) -> None:
        self._bot_token = bot_token
        self._base_url = f"https://api.telegram.org/bot{bot_token}"
        self._http_timeout = http_timeout
        self._secrets = (bot_token,)

    def _call(self, method: str, payload: dict[str, Any] | None = None, timeout: int | None = None) -> Any:
        url = f"{self._base_url}/{method}"
        res = _http_json(
            url,
            method="POST" if payload is not None else "GET",
            payload=payload,
            timeout=timeout or self._http_timeout,
            secrets=self._secrets,
        )
        if not isinstance(res, dict) or not res.get("ok"):
            desc = redact_secret(str(res.get("description", "Unknown Telegram error")), self._secrets) if isinstance(res, dict) else "Invalid response"
            raise HttpApiError(0, f"Telegram API error: {desc}")
        return res.get("result")

    def set_my_commands(self, commands: list[dict[str, str]] | None = None) -> Any:
        return self._call("setMyCommands", {"commands": commands or BOT_COMMANDS})

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message"],
        }
        if offset is not None:
            payload["offset"] = offset
        result = self._call("getUpdates", payload, timeout=max(timeout + 10, self._http_timeout))
        return result if isinstance(result, list) else []

    def send_message(self, chat_id: str | int, html_text: str, reply_to_message_id: int | None = None) -> Any:
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "text": html_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_to_message_id is not None:
            payload["reply_to_message_id"] = reply_to_message_id
        return self._call("sendMessage", payload)


class WazuhIndexerClient:
    def __init__(self, config: BotConfig) -> None:
        self._base_url = config.wazuh_indexer_url
        self._user = config.wazuh_indexer_user
        self._password = config.wazuh_indexer_pass
        self._timeout = config.http_timeout
        self._ssl_ctx = build_ssl_context(config.wazuh_verify_ssl, config.wazuh_ca_bundle)
        self._secrets = config.secret_values()

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._user and self._password)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": _basic_auth_header(self._user, self._password)}

    def _request(self, path: str, method: str = "GET", payload: Any = None) -> Any:
        if not self.configured:
            raise HttpApiError(0, "WAZUH_INDEXER_PASS belum dikonfigurasi")
        return _http_json(
            f"{self._base_url}{path}",
            method=method,
            headers=self._headers(),
            payload=payload,
            timeout=self._timeout,
            ssl_context=self._ssl_ctx,
            secrets=self._secrets,
        )

    def cluster_health(self) -> dict[str, Any]:
        return self._request("/_cluster/health", method="GET")

    def alert_summary_24h(self) -> dict[str, int]:
        query = {
            "size": 0,
            "track_total_hits": True,
            "query": {
                "range": {
                    "timestamp": {"gte": "now-24h"},
                }
            },
            "aggs": {
                "high_10_plus": {"filter": {"range": {"rule.level": {"gte": 10}}}},
                "crit_12_plus": {"filter": {"range": {"rule.level": {"gte": 12}}}},
            },
        }
        res = self._request("/wazuh-alerts-*/_search", method="POST", payload=query)
        total_raw = res.get("hits", {}).get("total", 0)
        total = total_raw.get("value", 0) if isinstance(total_raw, dict) else int(total_raw or 0)
        aggs = res.get("aggregations", {}) or {}
        return {
            "total": int(total),
            "high_10_plus": int(aggs.get("high_10_plus", {}).get("doc_count", 0)),
            "crit_12_plus": int(aggs.get("crit_12_plus", {}).get("doc_count", 0)),
        }

    def recent_alerts(self, limit: int = 5, min_level: int = 10) -> list[dict[str, Any]]:
        query = {
            "size": limit,
            "sort": [{"timestamp": {"order": "desc", "unmapped_type": "date"}}],
            "query": {
                "range": {
                    "rule.level": {"gte": min_level},
                }
            },
            "_source": [
                "timestamp",
                "rule.id",
                "rule.level",
                "rule.description",
                "agent.name",
                "agent.ip",
                "predecoder.hostname",
                "location",
                "data.srcip",
                "data.src_ip",
                "data.flow.src_ip",
                "data.src_host",
                "data.client_ip",
                "data.transaction.client_ip",
                "syscheck.path",
            ],
        }
        res = self._request("/wazuh-alerts-*/_search", method="POST", payload=query)
        hits = res.get("hits", {}).get("hits", []) or []
        return [hit.get("_source", {}) for hit in hits if isinstance(hit, dict)]

    def top_source_ips(self, hours: int = 24, min_level: int = 7, limit: int = 10) -> list[dict[str, Any]]:
        base_filter = [
            {"range": {"timestamp": {"gte": f"now-{hours}h"}}},
            {"range": {"rule.level": {"gte": min_level}}},
        ]
        # 3 agregasi non-overlapping untuk menghindari double count pada field IP berbeda
        multi_query = {
            "size": 0,
            "query": {"bool": {"filter": base_filter}},
            "aggs": {
                "srcip_group": {
                    "filter": {"exists": {"field": "data.srcip"}},
                    "aggs": {
                        "ips": {
                            "terms": {"field": "data.srcip", "size": limit},
                            "aggs": {"max_level": {"max": {"field": "rule.level"}}},
                        }
                    },
                },
                "src_ip_group": {
                    "filter": {
                        "bool": {
                            "filter": [{"exists": {"field": "data.src_ip"}}],
                            "must_not": [{"exists": {"field": "data.srcip"}}],
                        }
                    },
                    "aggs": {
                        "ips": {
                            "terms": {"field": "data.src_ip", "size": limit},
                            "aggs": {"max_level": {"max": {"field": "rule.level"}}},
                        }
                    },
                },
                "client_ip_group": {
                    "filter": {
                        "bool": {
                            "filter": [{"exists": {"field": "data.client_ip"}}],
                            "must_not": [
                                {"exists": {"field": "data.srcip"}},
                                {"exists": {"field": "data.src_ip"}},
                            ],
                        }
                    },
                    "aggs": {
                        "ips": {
                            "terms": {"field": "data.client_ip", "size": limit},
                            "aggs": {"max_level": {"max": {"field": "rule.level"}}},
                        }
                    },
                },
            },
        }
        try:
            res = self._request("/wazuh-alerts-*/_search", method="POST", payload=multi_query)
            aggs = res.get("aggregations", {}) or {}
            merged: dict[str, dict[str, int]] = {}
            for group_name in ("srcip_group", "src_ip_group", "client_ip_group"):
                buckets = aggs.get(group_name, {}).get("ips", {}).get("buckets", []) or []
                for bucket in buckets:
                    ip = str(bucket.get("key", ""))
                    if not ip:
                        continue
                    count = int(bucket.get("doc_count", 0))
                    max_lvl = int(bucket.get("max_level", {}).get("value") or 0)
                    if ip in merged:
                        merged[ip]["count"] += count
                        merged[ip]["max_level"] = max(merged[ip]["max_level"], max_lvl)
                    else:
                        merged[ip] = {"count": count, "max_level": max_lvl}
            ranked = sorted(merged.items(), key=lambda kv: (-kv[1]["count"], -kv[1]["max_level"], kv[0]))
            return [
                {"ip": ip, "count": stats["count"], "max_level": stats["max_level"]}
                for ip, stats in ranked[:limit]
            ]
        except HttpApiError as err:
            if err.status_code != 400:
                raise
            # Fallback sederhana jika salah satu field mapping bermasalah
            fallback_query = {
                "size": 0,
                "query": {"bool": {"filter": base_filter}},
                "aggs": {
                    "ips": {
                        "terms": {"field": "data.srcip", "size": limit},
                        "aggs": {"max_level": {"max": {"field": "rule.level"}}},
                    }
                },
            }
            res = self._request("/wazuh-alerts-*/_search", method="POST", payload=fallback_query)
            buckets = res.get("aggregations", {}).get("ips", {}).get("buckets", []) or []
            return [
                {
                    "ip": str(b.get("key", "")),
                    "count": int(b.get("doc_count", 0)),
                    "max_level": int(b.get("max_level", {}).get("value") or 0),
                }
                for b in buckets
                if b.get("key")
            ]


class WazuhApiClient:
    TOKEN_TTL_SECONDS = 600  # Wazuh JWT default 900s; refresh lebih awal

    def __init__(self, config: BotConfig) -> None:
        self._base_url = config.wazuh_api_url
        self._user = config.wazuh_api_user
        self._password = config.wazuh_api_pass
        self._timeout = config.http_timeout
        self._ssl_ctx = build_ssl_context(config.wazuh_verify_ssl, config.wazuh_ca_bundle)
        self._secrets = config.secret_values()
        self._token: str = ""
        self._token_expires_at: float = 0.0

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._user and self._password)

    def _authenticate(self) -> str:
        if not self.configured:
            raise HttpApiError(0, "WAZUH_API_PASS belum dikonfigurasi")
        res = _http_json(
            f"{self._base_url}/security/user/authenticate",
            method="POST",
            headers={"Authorization": _basic_auth_header(self._user, self._password)},
            timeout=self._timeout,
            ssl_context=self._ssl_ctx,
            secrets=self._secrets,
        )
        token = str(res.get("data", {}).get("token", ""))
        if not token:
            raise HttpApiError(0, "Token JWT Wazuh API kosong")
        self._token = token
        self._token_expires_at = time.monotonic() + self.TOKEN_TTL_SECONDS
        return token

    def _get_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires_at:
            return self._token
        return self._authenticate()

    def _get(self, path: str) -> Any:
        token = self._get_token()
        try:
            return _http_json(
                f"{self._base_url}{path}",
                method="GET",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout,
                ssl_context=self._ssl_ctx,
                secrets=self._secrets,
            )
        except HttpApiError as err:
            if err.status_code != 401:
                raise
            # Auto-refresh JWT 1x saat token kadaluarsa
            token = self._authenticate()
            return _http_json(
                f"{self._base_url}{path}",
                method="GET",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout,
                ssl_context=self._ssl_ctx,
                secrets=self._secrets,
            )

    def agents_summary(self) -> dict[str, Any]:
        res = self._get("/agents/summary/status")
        return res.get("data", {}) if isinstance(res, dict) else {}

    def list_agents(self, limit: int = 50) -> list[dict[str, Any]]:
        res = self._get(f"/agents?limit={limit}&sort=id")
        items = res.get("data", {}).get("affected_items", []) if isinstance(res, dict) else []
        return items if isinstance(items, list) else []


class TheHiveClient:
    def __init__(self, config: BotConfig) -> None:
        self._base_url = config.thehive_url
        self._api_key = config.thehive_api_key
        self._timeout = config.http_timeout
        self._ssl_ctx = build_ssl_context(config.thehive_verify_ssl)
        self._secrets = config.secret_values()

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._api_key)

    def status(self) -> dict[str, Any]:
        return _http_json(
            f"{self._base_url}/api/status",
            method="GET",
            timeout=self._timeout,
            ssl_context=self._ssl_ctx,
            secrets=self._secrets,
        )

    def list_cases(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.configured:
            raise HttpApiError(0, "THEHIVE_API_KEY belum dikonfigurasi")
        query = {
            "query": [
                {"_name": "listCase"},
                {"_name": "sort", "_fields": [{"number": "desc"}]},
                {"_name": "page", "from": 0, "to": limit},
            ]
        }
        res = _http_json(
            f"{self._base_url}/api/v1/query",
            method="POST",
            headers={"Authorization": f"Bearer {self._api_key}"},
            payload=query,
            timeout=self._timeout,
            ssl_context=self._ssl_ctx,
            secrets=self._secrets,
        )
        return res if isinstance(res, list) else []


# ---------------------------------------------------------------------------
# System helper (read-only)
# ---------------------------------------------------------------------------

def check_local_services(
    service_ports: tuple[tuple[str, int], ...] = WAZUH_LOCAL_SERVICE_PORTS,
    timeout: float = 2.0,
) -> dict[str, str]:
    """Cek kesehatan layanan lokal via TCP loopback (kompatibel dengan DynamicUser=yes tanpa D-Bus)."""
    statuses: dict[str, str] = {}
    for svc, port in service_ports:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=timeout):
                statuses[svc] = "active"
        except OSError:
            statuses[svc] = "inactive"
    return statuses


def _usage_icon(pct: float) -> str:
    if pct >= 90.0:
        return "🔴"
    if pct >= 75.0:
        return "🟡"
    return "🟢"


def _parse_proc_stat_line(line: str) -> tuple[int, int] | None:
    """Parse baris pertama 'cpu ...' dari /proc/stat menjadi (idle_ticks, total_ticks)."""
    parts = (line or "").strip().split()
    if len(parts) < 5 or parts[0] != "cpu":
        return None
    try:
        values = [int(v) for v in parts[1:]]
    except ValueError:
        return None
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    total = sum(values)
    return idle, total


def _calc_cpu_percent(sample1: tuple[int, int], sample2: tuple[int, int]) -> float | None:
    idle1, total1 = sample1
    idle2, total2 = sample2
    total_delta = total2 - total1
    idle_delta = idle2 - idle1
    if total_delta <= 0:
        return None
    busy = max(0, total_delta - max(0, idle_delta))
    return min(100.0, (busy / total_delta) * 100.0)


def _parse_meminfo_text(text: str) -> dict[str, float] | None:
    """Parse /proc/meminfo menjadi ringkasan used_gib, total_gib, dan percent."""
    fields: dict[str, int] = {}
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        tokens = rest.strip().split()
        if not tokens:
            continue
        try:
            fields[key.strip()] = int(tokens[0])  # dalam KiB
        except ValueError:
            continue
    total_kib = fields.get("MemTotal", 0)
    if total_kib <= 0:
        return None
    if "MemAvailable" in fields:
        avail_kib = fields["MemAvailable"]
    else:
        avail_kib = (
            fields.get("MemFree", 0)
            + fields.get("Buffers", 0)
            + fields.get("Cached", 0)
        )
    used_kib = max(0, total_kib - max(0, avail_kib))
    gib = 1024.0 * 1024.0
    return {
        "used_gib": used_kib / gib,
        "total_gib": total_kib / gib,
        "percent": min(100.0, (used_kib / total_kib) * 100.0),
    }


def get_cpu_usage_percent(sample_interval: float = 0.2) -> float | None:
    try:
        with open("/proc/stat", "r", encoding="utf-8") as f:
            s1 = _parse_proc_stat_line(f.readline())
        if s1 is None:
            return None
        time.sleep(max(0.05, sample_interval))
        with open("/proc/stat", "r", encoding="utf-8") as f:
            s2 = _parse_proc_stat_line(f.readline())
        if s2 is None:
            return None
        return _calc_cpu_percent(s1, s2)
    except OSError:
        return None


def get_memory_usage() -> dict[str, float] | None:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            return _parse_meminfo_text(f.read())
    except OSError:
        return None


def get_disk_usage(path: str = "/") -> dict[str, float] | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    if usage.total <= 0:
        return None
    gib = float(1024 ** 3)
    return {
        "used_gib": usage.used / gib,
        "total_gib": usage.total / gib,
        "percent": min(100.0, (usage.used / usage.total) * 100.0),
    }


def get_system_load_summary() -> str:
    try:
        load1, load5, load15 = os.getloadavg()
        return f"{load1:.2f} / {load5:.2f} / {load15:.2f}"
    except (AttributeError, OSError):
        return "N/A"


def get_system_resources() -> dict[str, Any]:
    return {
        "cpu_pct": get_cpu_usage_percent(),
        "load": get_system_load_summary(),
        "ram": get_memory_usage(),
        "disk": get_disk_usage("/"),
    }


# ---------------------------------------------------------------------------
# Handler Perintah & Otorisasi
# ---------------------------------------------------------------------------

class SOCBotHandler:
    def __init__(
        self,
        config: BotConfig,
        telegram: TelegramClient,
        indexer: WazuhIndexerClient,
        wazuh_api: WazuhApiClient,
        thehive: TheHiveClient,
        service_checker=check_local_services,
        resource_getter=get_system_resources,
        load_getter=None,
        clock=time.monotonic,
    ) -> None:
        self.config = config
        self.telegram = telegram
        self.indexer = indexer
        self.wazuh_api = wazuh_api
        self.thehive = thehive
        self._service_checker = service_checker
        self._resource_getter = resource_getter
        self._load_getter = load_getter
        self._clock = clock
        self._last_cmd_ts: dict[str, float] = {}

    def is_authorized(self, chat_id: str, user_id: str) -> bool:
        if chat_id not in self.config.allowed_chat_ids:
            return False
        if self.config.allowed_user_ids and user_id not in self.config.allowed_user_ids:
            return False
        return True

    def handle_update(self, update: dict[str, Any]) -> bool:
        """Proses 1 update Telegram. Return True jika perintah diproses."""
        message = update.get("message")
        if not isinstance(message, dict):
            return False

        text = message.get("text")
        if not isinstance(text, str) or not text.strip().startswith("/"):
            return False

        chat = message.get("chat") or {}
        from_user = message.get("from") or {}
        chat_id = str(chat.get("id", "")).strip()
        user_id = str(from_user.get("id", "")).strip()
        msg_id = message.get("message_id")
        chat_type = str(chat.get("type", ""))

        if not self.is_authorized(chat_id, user_id):
            LOGGER.warning("Akses ditolak (di luar allowlist): chat_id=%s user_id=%s", chat_id, user_id)
            return False

        cmd, args = parse_command(text)
        if not cmd:
            return False

        # Cooldown per chat_id untuk mencegah flood API lokal
        now = self._clock()
        last = self._last_cmd_ts.get(chat_id)
        if self.config.cooldown_seconds > 0 and last is not None and (now - last) < self.config.cooldown_seconds:
            LOGGER.debug("Cooldown aktif untuk chat_id=%s cmd=%s", chat_id, cmd)
            return False
        self._last_cmd_ts[chat_id] = now

        LOGGER.info("Perintah diterima: chat_id=%s user_id=%s cmd=%s args=%s", chat_id, user_id, cmd, args)

        reply = self.dispatch_command(cmd, args, is_group=(chat_type in ("group", "supergroup")))
        if reply:
            self.telegram.send_message(chat_id, reply, reply_to_message_id=msg_id)
        return True

    def dispatch_command(self, cmd: str, args: list[str], *, is_group: bool = False) -> str | None:
        if cmd in ("/help", "/start"):
            return self.cmd_help()
        if cmd == "/status":
            return self.cmd_status()
        if cmd == "/agents":
            return self.cmd_agents()
        if cmd == "/alerts":
            return self.cmd_alerts(args)
        if cmd == "/topip":
            return self.cmd_topip(args)
        if cmd == "/cases":
            return self.cmd_cases(args)
        if is_group:
            # Di grup, diam saja untuk command asing yang mungkin milik bot lain
            return None
        return (
            f"❓ Perintah <code>{html.escape(cmd)}</code> tidak dikenali.\n"
            "Ketik /help untuk melihat daftar perintah yang tersedia."
        )

    def cmd_help(self) -> str:
        return (
            "🤖 <b>ITCORNER.ID SOC BOT (Read-Only ChatOps)</b>\n\n"
            "Perintah yang tersedia:\n"
            "• /help — Tampilkan panduan ini\n"
            "• /status — Kesehatan layanan Wazuh, Indexer, TheHive &amp; ringkasan alert 24 jam\n"
            "• /agents — Ringkasan &amp; status konektivitas Wazuh agents\n"
            "• /alerts <code>[jumlah] [min_level]</code> — Alert terbaru (default: <code>5 10</code>, maks 15)\n"
            "• /topip <code>[jam]</code> — Top 10 IP sumber/penyerang (default: <code>24</code> jam, maks 168)\n"
            "• /cases <code>[jumlah]</code> — Case TheHive 5 terbaru (default: <code>5</code>, maks 15)\n\n"
            "<i>Mode: strictly read-only • Zona waktu: WIB (Asia/Jakarta)</i>"
        )

    def cmd_status(self) -> str:
        lines = [
            "🩺 <b>STATUS INFRASTRUKTUR SOC — ITCORNER.ID</b>",
            f"<i>Diperbarui: {html.escape(now_wib_str())}</i>",
            "",
            "<b>Layanan soc-siem (<code>10.10.40.2</code>):</b>",
        ]
        services = self._service_checker()
        for svc, state in services.items():
            icon = "🟢" if state == "active" else ("🔴" if state in ("failed", "inactive", "dead") else "⚪")
            lines.append(f"• {icon} <code>{html.escape(svc)}</code>: <code>{html.escape(state)}</code>")
        resources = self._resource_getter() if self._resource_getter else {}
        load_str = str(resources.get("load") or (self._load_getter() if self._load_getter else "N/A"))
        cpu_pct = resources.get("cpu_pct")
        if isinstance(cpu_pct, (int, float)):
            lines.append(
                f"• {_usage_icon(float(cpu_pct))} CPU: <code>{float(cpu_pct):.1f}%</code> "
                f"(Load: <code>{html.escape(load_str)}</code>)"
            )
        else:
            lines.append(f"• ⚪ CPU: <code>N/A</code> (Load: <code>{html.escape(load_str)}</code>)")

        ram = resources.get("ram")
        if isinstance(ram, dict):
            ram_pct = float(ram["percent"])
            lines.append(
                f"• {_usage_icon(ram_pct)} RAM: <code>{float(ram['used_gib']):.1f} / "
                f"{float(ram['total_gib']):.1f} GiB ({ram_pct:.1f}%)</code>"
            )
        else:
            lines.append("• ⚪ RAM: <code>N/A</code>")

        disk = resources.get("disk")
        if isinstance(disk, dict):
            disk_pct = float(disk["percent"])
            lines.append(
                f"• {_usage_icon(disk_pct)} Disk (/): <code>{float(disk['used_gib']):.1f} / "
                f"{float(disk['total_gib']):.1f} GiB ({disk_pct:.1f}%)</code>"
            )
        else:
            lines.append("• ⚪ Disk (/): <code>N/A</code>")

        lines.append("")
        lines.append("<b>Wazuh Indexer &amp; Alert 24 Jam:</b>")
        if self.indexer.configured:
            try:
                health = self.indexer.cluster_health()
                c_status = str(health.get("status", "unknown")).lower()
                c_icon = "🟢" if c_status == "green" else ("🟡" if c_status == "yellow" else "🔴")
                shards = health.get("active_shards", "?")
                nodes = health.get("number_of_nodes", "?")
                lines.append(
                    f"• {c_icon} Cluster: <code>{html.escape(c_status.upper())}</code> "
                    f"(nodes: <code>{html.escape(str(nodes))}</code>, shards: <code>{html.escape(str(shards))}</code>)"
                )
            except HttpApiError as err:
                if err.status_code == 403:
                    lines.append("• 🟢 Online (RBAC read-only — detail cluster dibatasi)")
                else:
                    lines.append(f"• ⚠️ Cluster health gagal: <code>{html.escape(err.message)}</code>")

            try:
                summary = self.indexer.alert_summary_24h()
                lines.append(
                    f"• Total Alert (24j): <code>{summary['total']}</code> | "
                    f"Lvl≥10: <code>{summary['high_10_plus']}</code> | "
                    f"Lvl≥12: <code>{summary['crit_12_plus']}</code>"
                )
            except HttpApiError as err:
                lines.append(f"• ⚠️ Hitung alert 24j gagal: <code>{html.escape(err.message)}</code>")
        else:
            lines.append("• ⚪ Belum dikonfigurasi (<code>WAZUH_INDEXER_PASS</code> kosong)")

        lines.append("")
        lines.append("<b>Wazuh Agents (Manager API):</b>")
        if self.wazuh_api.configured:
            try:
                summary = self.wazuh_api.agents_summary()
                conn = summary.get("connection", {}) if isinstance(summary, dict) else {}
                active = conn.get("active", 0)
                total = conn.get("total", 0)
                disc = conn.get("disconnected", 0)
                pending = conn.get("pending", 0)
                never = conn.get("never_connected", 0)
                a_icon = "🟢" if disc == 0 and total > 0 else "🟡"
                lines.append(
                    f"• {a_icon} Active: <code>{active}/{total}</code> | "
                    f"Disc: <code>{disc}</code> | Pending: <code>{pending}</code> | Never: <code>{never}</code>"
                )
            except HttpApiError as err:
                lines.append(f"• ⚠️ Manager API gagal: <code>{html.escape(err.message)}</code>")
        else:
            lines.append("• ⚪ Belum dikonfigurasi (<code>WAZUH_API_PASS</code> kosong)")

        lines.append("")
        lines.append("<b>TheHive 5 (soc-ir):</b>")
        try:
            th = self.thehive.status()
            versions = th.get("versions", {}) if isinstance(th, dict) else {}
            th_ver = versions.get("TheHive") or th.get("version") or "OK"
            lines.append(f"• 🟢 Online (<code>{html.escape(str(th_ver))}</code>)")
        except HttpApiError as err:
            lines.append(f"• 🔴 Tidak terjangkau: <code>{html.escape(err.message)}</code>")

        return truncate_html_lines(lines)

    def cmd_agents(self) -> str:
        if not self.wazuh_api.configured:
            return (
                "⚪ <b>Wazuh Manager API belum dikonfigurasi</b>.\n"
                "Set <code>WAZUH_API_USER</code> dan <code>WAZUH_API_PASS</code> di "
                "<code>/etc/default/itcorner-soc-bot</code>."
            )
        try:
            agents = self.wazuh_api.list_agents(limit=50)
        except HttpApiError as err:
            return f"⚠️ Gagal mengambil daftar agent dari Wazuh API: <code>{html.escape(err.message)}</code>"

        if not agents:
            return "ℹ️ Tidak ada agent terdaftar di Wazuh Manager."

        counts = {"active": 0, "disconnected": 0, "pending": 0, "never_connected": 0}
        for agent in agents:
            st = str(agent.get("status", "unknown")).lower()
            if st in counts:
                counts[st] += 1

        lines = [
            "🖥️ <b>DAFTAR KESEHATAN WAZUH AGENTS</b>",
            f"Active: <code>{counts['active']}</code> | "
            f"Disc: <code>{counts['disconnected']}</code> | "
            f"Pending: <code>{counts['pending']}</code> | "
            f"Never: <code>{counts['never_connected']}</code>",
            "",
        ]
        for agent in agents:
            aid = html.escape(str(agent.get("id", "???")))
            name = html.escape(str(agent.get("name", "unknown")))
            ip = html.escape(str(agent.get("ip", "any")))
            status = str(agent.get("status", "unknown")).lower()
            icon = (
                "🟢" if status == "active"
                else "🔴" if status == "disconnected"
                else "🟡" if status == "pending"
                else "⚪"
            )
            os_info = agent.get("os") or {}
            os_name = os_info.get("name") or os_info.get("platform") or ""
            os_ver = os_info.get("version") or ""
            os_label = html.escape(f"{os_name} {os_ver}".strip() or "N/A")
            keepalive = html.escape(format_timestamp_wib(agent.get("lastKeepAlive")))
            lines.append(
                f"{icon} <b>[{aid}] {name}</b> ({ip}) — <code>{html.escape(status)}</code>\n"
                f"   OS: {os_label} • KeepAlive: <code>{keepalive}</code>"
            )
        return truncate_html_lines(lines)

    def cmd_alerts(self, args: list[str]) -> str:
        limit = _clamp_arg_int(args[0], 5, 1, 15) if len(args) >= 1 else 5
        min_level = _clamp_arg_int(args[1], 10, 1, 15) if len(args) >= 2 else 10

        if not self.indexer.configured:
            return (
                "⚪ <b>Wazuh Indexer belum dikonfigurasi</b>.\n"
                "Set <code>WAZUH_INDEXER_USER</code> dan <code>WAZUH_INDEXER_PASS</code> di "
                "<code>/etc/default/itcorner-soc-bot</code>."
            )
        try:
            alerts = self.indexer.recent_alerts(limit=limit, min_level=min_level)
        except HttpApiError as err:
            return f"⚠️ Gagal mengambil alert dari Wazuh Indexer: <code>{html.escape(err.message)}</code>"

        if not alerts:
            return f"ℹ️ Tidak ada alert ditemukan dengan <code>rule.level &gt;= {min_level}</code>."

        lines = [
            f"🚨 <b>{len(alerts)} ALERT TERBARU (Level ≥ {min_level})</b>",
            "",
        ]
        for idx, doc in enumerate(alerts, start=1):
            rule = doc.get("rule", {}) or {}
            agent = doc.get("agent", {}) or {}
            predecoder = doc.get("predecoder", {}) or {}
            level_raw = int(rule.get("level") or 0)
            icon = _severity_icon_wazuh(level_raw)
            rule_id = html.escape(str(rule.get("id", "N/A")))
            desc = html.escape(str(rule.get("description", "Tanpa deskripsi")))
            sensor = html.escape(str(predecoder.get("hostname") or agent.get("name", "unknown")))
            src_ip = html.escape(extract_src_ip(doc))
            ts = html.escape(format_timestamp_wib(doc.get("timestamp")))
            lines.append(
                f"{idx}. {icon} <b>Rule {rule_id}</b> (Lvl <code>{level_raw}</code>) — {sensor}\n"
                f"   Src: <code>{src_ip}</code> • <code>{ts}</code>\n"
                f"   {desc}"
            )
        return truncate_html_lines(lines)

    def cmd_topip(self, args: list[str]) -> str:
        hours = _clamp_arg_int(args[0], 24, 1, 168) if len(args) >= 1 else 24
        min_level = self.config.topip_min_level

        if not self.indexer.configured:
            return (
                "⚪ <b>Wazuh Indexer belum dikonfigurasi</b>.\n"
                "Set <code>WAZUH_INDEXER_USER</code> dan <code>WAZUH_INDEXER_PASS</code> di "
                "<code>/etc/default/itcorner-soc-bot</code>."
            )
        try:
            top_ips = self.indexer.top_source_ips(hours=hours, min_level=min_level, limit=10)
        except HttpApiError as err:
            return f"⚠️ Gagal agregasi Top IP dari Wazuh Indexer: <code>{html.escape(err.message)}</code>"

        if not top_ips:
            return (
                f"ℹ️ Tidak ada data IP sumber dalam <b>{hours} jam</b> terakhir "
                f"(<code>rule.level &gt;= {min_level}</code>)."
            )

        lines = [
            f"🌐 <b>TOP {len(top_ips)} IP SUMBER ({hours} jam, Level ≥ {min_level})</b>",
            "",
        ]
        for idx, item in enumerate(top_ips, start=1):
            ip = html.escape(str(item["ip"]))
            count = int(item["count"])
            max_lvl = int(item["max_level"])
            icon = _severity_icon_wazuh(max_lvl)
            lines.append(
                f"{idx}. {icon} <code>{ip}</code> — <b>{count}</b> event (max Lvl <code>{max_lvl}</code>)"
            )
        return truncate_html_lines(lines)

    def cmd_cases(self, args: list[str]) -> str:
        limit = _clamp_arg_int(args[0], 5, 1, 15) if len(args) >= 1 else 5

        if not self.thehive.configured:
            return (
                "⚪ <b>TheHive API belum dikonfigurasi</b>.\n"
                "Set <code>THEHIVE_API_KEY</code> (disarankan akun read-only) di "
                "<code>/etc/default/itcorner-soc-bot</code>."
            )
        try:
            cases = self.thehive.list_cases(limit=50)
        except HttpApiError as err:
            return f"⚠️ Gagal mengambil case dari TheHive 5: <code>{html.escape(err.message)}</code>"

        if not cases:
            return "ℹ️ Belum ada case tercatat di TheHive 5."

        open_count = 0
        closed_count = 0
        for case in cases:
            stage = str(case.get("stage", "")).lower()
            if stage == "closed":
                closed_count += 1
            else:
                open_count += 1

        lines = [
            f"📁 <b>THEHIVE 5 CASES (Terbaru {min(limit, len(cases))} dari {len(cases)})</b>",
            f"Open/InProgress: <code>{open_count}</code> | Closed: <code>{closed_count}</code>",
            "",
        ]
        for case in cases[:limit]:
            num = html.escape(str(case.get("number", "?")))
            title = html.escape(str(case.get("title", "Tanpa judul")))
            sev_icon, sev_label = _severity_label_thehive(case.get("severity"))
            stage = html.escape(str(case.get("stage", "N/A")))
            status = html.escape(str(case.get("status", "N/A")))
            assignee = html.escape(str(case.get("assignee") or "unassigned"))
            created_at = html.escape(format_epoch_ms_wib(case.get("_createdAt") or case.get("startDate")))
            lines.append(
                f"{sev_icon} <b>Case #{num}</b> [{sev_label}] — <code>{stage}/{status}</code>\n"
                f"   Assignee: <code>{assignee}</code> • <code>{created_at}</code>\n"
                f"   {title}"
            )
        return truncate_html_lines(lines)


# ---------------------------------------------------------------------------
# Main Loop Long-Polling & Signal Handling
# ---------------------------------------------------------------------------

def run_bot(config: BotConfig) -> int:
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: Any) -> None:
        LOGGER.info("Menerima sinyal %s, menghentikan bot dengan bersih...", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    telegram = TelegramClient(config.telegram_bot_token, http_timeout=config.http_timeout)
    indexer = WazuhIndexerClient(config)
    wazuh_api = WazuhApiClient(config)
    thehive = TheHiveClient(config)
    handler = SOCBotHandler(config, telegram, indexer, wazuh_api, thehive)

    try:
        telegram.set_my_commands(BOT_COMMANDS)
        LOGGER.info("Daftar menu perintah Telegram berhasil didaftarkan via setMyCommands.")
    except HttpApiError as err:
        LOGGER.warning("Gagal mendaftarkan setMyCommands saat startup (dilanjutkan): %s", err.message)

    offset: int | None = None
    if config.skip_old_updates:
        try:
            old_updates = telegram.get_updates(offset=-1, timeout=0)
            if old_updates:
                offset = int(old_updates[-1]["update_id"]) + 1
                LOGGER.info("Melewati update lama; offset awal di-set ke %s.", offset)
        except HttpApiError as err:
            LOGGER.warning("Gagal drain update lama saat startup: %s", err.message)

    LOGGER.info(
        "ITCorner SOC Bot aktif (read-only). Allowed chats=%d, allowed users=%d, poll_timeout=%ds.",
        len(config.allowed_chat_ids),
        len(config.allowed_user_ids),
        config.poll_timeout,
    )

    backoff_sec = 2
    while not stop_event.is_set():
        try:
            updates = telegram.get_updates(offset=offset, timeout=config.poll_timeout)
            backoff_sec = 2
            for update in updates:
                if stop_event.is_set():
                    break
                update_id = update.get("update_id")
                if update_id is not None:
                    offset = int(update_id) + 1
                try:
                    handler.handle_update(update)
                except HttpApiError as err:
                    LOGGER.error("Gagal membalas perintah Telegram: %s", err.message)
                except Exception as exc:
                    LOGGER.exception("Error tidak terduga saat memproses update: %s", redact_secret(str(exc), config.secret_values()))
        except HttpApiError as err:
            if err.status_code == 409:
                LOGGER.error(
                    "HTTP 409 Conflict pada getUpdates — pastikan tidak ada proses lain atau webhook aktif untuk bot token ini!"
                )
            else:
                LOGGER.warning("Polling error: %s (retry dalam %ds)", err.message, backoff_sec)
            stop_event.wait(backoff_sec)
            backoff_sec = min(backoff_sec * 2, 30)
        except Exception as exc:
            LOGGER.exception("Loop error tak terduga: %s (retry dalam %ds)", redact_secret(str(exc), config.secret_values()), backoff_sec)
            stop_event.wait(backoff_sec)
            backoff_sec = min(backoff_sec * 2, 30)

    LOGGER.info("ITCorner SOC Bot berhenti dengan bersih.")
    return 0


def main() -> int:
    try:
        config = load_config_from_env()
    except ValueError as err:
        sys.stderr.write(f"[FATAL] Konfigurasi tidak valid: {err}\n")
        return 1
    return run_bot(config)


if __name__ == "__main__":
    sys.exit(main())
