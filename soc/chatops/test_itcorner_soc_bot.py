#!/usr/bin/env python3
"""Unit test untuk soc/chatops/itcorner_soc_bot.py (stdlib unittest)."""

from __future__ import annotations

import os
import sys
import unittest

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import itcorner_soc_bot as bot  # noqa: E402


class FakeTelegramClient:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, int | None]] = []

    def send_message(self, chat_id, html_text, reply_to_message_id=None):
        self.sent.append((str(chat_id), html_text, reply_to_message_id))
        return {"ok": True}


class FakeIndexerClient:
    def __init__(self, configured: bool = True, fail_error: bot.HttpApiError | None = None) -> None:
        self.configured = configured
        self.fail_error = fail_error
        self.last_alert_args: tuple[int, int] | None = None
        self.last_topip_args: tuple[int, int, int] | None = None

    def cluster_health(self):
        if self.fail_error:
            raise self.fail_error
        return {"status": "green", "number_of_nodes": 1, "active_shards": 42}

    def alert_summary_24h(self):
        if self.fail_error:
            raise self.fail_error
        return {"total": 1250, "high_10_plus": 14, "crit_12_plus": 3}

    def recent_alerts(self, limit=5, min_level=10):
        self.last_alert_args = (limit, min_level)
        if self.fail_error:
            raise self.fail_error
        return [
            {
                "timestamp": "2026-12-25T17:43:37.495+0700",
                "rule": {
                    "id": "100133",
                    "level": 12,
                    "description": "Suricata: Unauthorized DB 5432 Probe & <script>alert(1)</script>",
                },
                "predecoder": {"hostname": "fw-internal.itcorner.id"},
                "agent": {"name": "soc-siem"},
                "data": {"src_ip": "10.10.60.2"},
            },
            {
                "timestamp": "2026-12-25T11:30:40Z",
                "rule": {
                    "id": "550",
                    "level": 7,
                    "description": "Integrity checksum changed",
                },
                "agent": {"name": "web-server"},
                "syscheck": {"path": "/etc/nginx/nginx.conf"},
            },
        ][:limit]

    def top_source_ips(self, hours=24, min_level=7, limit=10):
        self.last_topip_args = (hours, min_level, limit)
        if self.fail_error:
            raise self.fail_error
        return [
            {"ip": "10.10.60.2", "count": 66, "max_level": 12},
            {"ip": "10.10.10.2", "count": 6, "max_level": 10},
        ]


class FakeWazuhApiClient:
    def __init__(self, configured: bool = True, fail_error: bot.HttpApiError | None = None) -> None:
        self.configured = configured
        self.fail_error = fail_error

    def agents_summary(self):
        if self.fail_error:
            raise self.fail_error
        return {
            "connection": {
                "active": 8,
                "disconnected": 1,
                "pending": 0,
                "never_connected": 0,
                "total": 9,
            }
        }

    def list_agents(self, limit=50):
        if self.fail_error:
            raise self.fail_error
        return [
            {
                "id": "000",
                "name": "soc-siem",
                "ip": "127.0.0.1",
                "status": "active",
                "os": {"name": "Ubuntu", "version": "24.04.1 LTS"},
                "lastKeepAlive": "2026-12-25T17:50:00Z",
            },
            {
                "id": "008",
                "name": "ubuntu-client",
                "ip": "any",
                "status": "disconnected",
                "os": {"name": "Ubuntu", "version": "24.04"},
                "lastKeepAlive": "2026-12-24T08:00:00Z",
            },
        ]


class FakeTheHiveClient:
    def __init__(self, configured: bool = True, fail_error: bot.HttpApiError | None = None) -> None:
        self.configured = configured
        self.fail_error = fail_error

    def status(self):
        if self.fail_error:
            raise self.fail_error
        return {"versions": {"TheHive": "5.4.11-1"}}

    def list_cases(self, limit=50):
        if self.fail_error:
            raise self.fail_error
        return [
            {
                "number": 4,
                "title": "Honeypot Cowrie SSH Brute Force <test>",
                "severity": 3,
                "stage": "InProgress",
                "status": "New",
                "assignee": "analyst@itcorner.id",
                "_createdAt": 1798041920650,
            },
            {
                "number": 2,
                "title": "[WEB-SEC] Rule 100101 SQLi & XSS <script>alert(1)</script>",
                "severity": 3,
                "stage": "Closed",
                "status": "TruePositive",
                "assignee": "analyst@itcorner.id",
                "_createdAt": 1797959264423,
            },
        ]


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make_config(**overrides) -> bot.BotConfig:
    defaults = {
        "telegram_bot_token": "TEST_BOT_TOKEN_PLACEHOLDER",
        "allowed_chat_ids": frozenset({"-1001234567890"}),
        "allowed_user_ids": frozenset(),
        "cooldown_seconds": 2,
    }
    defaults.update(overrides)
    return bot.BotConfig(**defaults)


def make_update(text: str, chat_id: str = "-1001234567890", user_id: str = "111222", msg_id: int = 10, chat_type: str = "supergroup"):
    return {
        "update_id": 1,
        "message": {
            "message_id": msg_id,
            "text": text,
            "chat": {"id": int(chat_id), "type": chat_type},
            "from": {"id": int(user_id)},
        },
    }


class TestConfigAndUtils(unittest.TestCase):
    def test_load_config_fail_closed_missing_token(self):
        with self.assertRaises(ValueError):
            bot.load_config_from_env({"TELEGRAM_ALLOWED_CHAT_IDS": "-100123"})

    def test_load_config_fail_closed_missing_chat_ids(self):
        with self.assertRaises(ValueError):
            bot.load_config_from_env({"TELEGRAM_BOT_TOKEN": "dummy-token"})

    def test_load_config_parses_multiple_ids(self):
        cfg = bot.load_config_from_env({
            "TELEGRAM_BOT_TOKEN": "dummy-token",
            "TELEGRAM_ALLOWED_CHAT_IDS": " -1001 , -1002 , ",
            "TELEGRAM_ALLOWED_USER_IDS": "10, 20",
            "POLL_TIMEOUT": "999",
            "WAZUH_VERIFY_SSL": "true",
        })
        self.assertEqual(cfg.allowed_chat_ids, frozenset({"-1001", "-1002"}))
        self.assertEqual(cfg.allowed_user_ids, frozenset({"10", "20"}))
        self.assertEqual(cfg.poll_timeout, 50)
        self.assertTrue(cfg.wazuh_verify_ssl)

    def test_parse_command(self):
        self.assertEqual(bot.parse_command("/status@ITCornerSOCBot"), ("/status", []))
        self.assertEqual(bot.parse_command("/alerts@ITCornerSOCBot 3 12"), ("/alerts", ["3", "12"]))
        self.assertEqual(bot.parse_command("halo"), ("", []))

    def test_format_timestamps_wib(self):
        self.assertEqual(bot.format_timestamp_wib("2026-12-25T18:30:40+0700"), "25 Des 2026, 18:30:40 WIB")
        self.assertEqual(bot.format_timestamp_wib("2026-12-25T11:30:40Z"), "25 Des 2026, 18:30:40 WIB")
        self.assertEqual(bot.format_timestamp_wib("N/A"), "N/A")
        self.assertTrue(bot.format_epoch_ms_wib(1797959264423).endswith("WIB"))
        self.assertEqual(bot.format_epoch_ms_wib(None), "N/A")

    def test_extract_src_ip_variants(self):
        self.assertEqual(bot.extract_src_ip({"data": {"srcip": "10.10.60.2"}}), "10.10.60.2")
        self.assertEqual(bot.extract_src_ip({"data": {"src_ip": "10.10.60.3"}}), "10.10.60.3")
        self.assertEqual(bot.extract_src_ip({"data": {"flow": {"src_ip": "10.10.60.4"}}}), "10.10.60.4")
        self.assertEqual(bot.extract_src_ip({"data": {"client_ip": "10.10.60.5"}}), "10.10.60.5")
        self.assertEqual(bot.extract_src_ip({"data": {"transaction": {"client_ip": "10.10.60.6"}}}), "10.10.60.6")
        self.assertEqual(
            bot.extract_src_ip({"syscheck": {"path": "/etc/passwd"}}),
            "Lokal host (FIM: /etc/passwd)",
        )
        self.assertEqual(bot.extract_src_ip({}), "Lokal host (event non-jaringan)")

    def test_truncate_html_lines_preserves_tags(self):
        lines = [f"<b>Item {i}</b>: <code>{'x' * 60}</code>" for i in range(100)]
        out = bot.truncate_html_lines(lines, max_len=500)
        self.assertLessEqual(len(out), 500)
        self.assertIn("dipotong", out)
        # Tidak boleh memotong di tengah tag
        self.assertEqual(out.count("<b>"), out.count("</b>"))
        self.assertEqual(out.count("<code>"), out.count("</code>"))

    def test_redact_secret(self):
        fake_secret = "SUPER_SECRET_VALUE_12345"
        raw = f"Gagal koneksi ke https://api.telegram.org/bot{fake_secret}/getUpdates"
        redacted = bot.redact_secret(raw, (fake_secret,))
        self.assertNotIn(fake_secret, redacted)
        self.assertIn("***REDACTED***", redacted)

    def test_parse_proc_stat_and_calc_cpu_percent(self):
        s1 = bot._parse_proc_stat_line("cpu  100 0 50 850 0 0 0 0 0 0")
        s2 = bot._parse_proc_stat_line("cpu  130 0 70 900 0 0 0 0 0 0")
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        # total delta = 100, idle delta = 50 -> 50.0%
        self.assertAlmostEqual(bot._calc_cpu_percent(s1, s2), 50.0, places=2)
        # zero delta edge case
        self.assertIsNone(bot._calc_cpu_percent(s1, s1))
        self.assertIsNone(bot._parse_proc_stat_line("cpu0 1 2 3 4"))

    def test_parse_meminfo_text_with_and_without_available(self):
        sample_avail = (
            "MemTotal:        8192000 kB\n"
            "MemFree:         1024000 kB\n"
            "MemAvailable:    4096000 kB\n"
        )
        ram = bot._parse_meminfo_text(sample_avail)
        self.assertIsNotNone(ram)
        self.assertAlmostEqual(ram["percent"], 50.0, places=1)
        self.assertAlmostEqual(ram["total_gib"], 8192000 / (1024.0 * 1024.0), places=2)

        sample_fallback = (
            "MemTotal:        4000000 kB\n"
            "MemFree:         1000000 kB\n"
            "Buffers:          500000 kB\n"
            "Cached:          1500000 kB\n"
        )
        ram_fb = bot._parse_meminfo_text(sample_fallback)
        self.assertIsNotNone(ram_fb)
        self.assertAlmostEqual(ram_fb["percent"], 25.0, places=1)
        self.assertIsNone(bot._parse_meminfo_text("Invalid: 0 kB\n"))

    def test_get_disk_usage_valid(self):
        disk = bot.get_disk_usage(os.getcwd())
        self.assertIsNotNone(disk)
        self.assertGreater(disk["total_gib"], 0.0)
        self.assertGreaterEqual(disk["percent"], 0.0)
        self.assertLessEqual(disk["percent"], 100.0)


class TestSOCBotHandler(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegramClient()
        self.indexer = FakeIndexerClient()
        self.wazuh_api = FakeWazuhApiClient()
        self.thehive = FakeTheHiveClient()
        self.clock = FakeClock()
        self.handler = bot.SOCBotHandler(
            make_config(),
            self.tg,
            self.indexer,
            self.wazuh_api,
            self.thehive,
            service_checker=lambda: {
                "wazuh-manager": "active",
                "wazuh-indexer": "active",
                "wazuh-dashboard": "active",
            },
            resource_getter=lambda: {
                "cpu_pct": 12.5,
                "load": "0.42 / 0.38 / 0.35",
                "ram": {"used_gib": 4.2, "total_gib": 7.8, "percent": 53.8},
                "disk": {"used_gib": 48.0, "total_gib": 60.0, "percent": 80.0},
            },
            clock=self.clock,
        )

    def test_rejects_unauthorized_chat_id(self):
        handled = self.handler.handle_update(make_update("/status", chat_id="-1009999999999"))
        self.assertFalse(handled)
        self.assertEqual(self.tg.sent, [])

    def test_rejects_unauthorized_user_id_when_configured(self):
        self.handler.config = make_config(allowed_user_ids=frozenset({"999999"}))
        handled = self.handler.handle_update(make_update("/status", user_id="111222"))
        self.assertFalse(handled)
        self.assertEqual(self.tg.sent, [])

    def test_cooldown_rate_limiting(self):
        self.assertTrue(self.handler.handle_update(make_update("/help")))
        self.assertFalse(self.handler.handle_update(make_update("/status")))
        self.clock.advance(2.5)
        self.assertTrue(self.handler.handle_update(make_update("/status")))
        self.assertEqual(len(self.tg.sent), 2)

    def test_cmd_help(self):
        self.assertTrue(self.handler.handle_update(make_update("/help")))
        _, text, reply_id = self.tg.sent[0]
        self.assertEqual(reply_id, 10)
        for cmd in ("/help", "/status", "/agents", "/alerts", "/topip", "/cases"):
            self.assertIn(cmd, text)

    def test_cmd_status(self):
        self.assertTrue(self.handler.handle_update(make_update("/status")))
        _, text, _ = self.tg.sent[0]
        self.assertIn("wazuh-manager", text)
        self.assertIn("🟢 CPU: <code>12.5%</code> (Load: <code>0.42 / 0.38 / 0.35</code>)", text)
        self.assertIn("🟢 RAM: <code>4.2 / 7.8 GiB (53.8%)</code>", text)
        self.assertIn("🟡 Disk (/): <code>48.0 / 60.0 GiB (80.0%)</code>", text)
        self.assertIn("GREEN", text)
        self.assertIn("1250", text)
        self.assertIn("8/9", text)
        self.assertIn("5.4.11-1", text)

    def test_cmd_agents(self):
        self.assertTrue(self.handler.handle_update(make_update("/agents")))
        _, text, _ = self.tg.sent[0]
        self.assertIn("Active: <code>1</code>", text)
        self.assertIn("Disc: <code>1</code>", text)
        self.assertIn("soc-siem", text)
        self.assertIn("ubuntu-client", text)

    def test_cmd_alerts_escapes_html_and_clamps_args(self):
        self.assertTrue(self.handler.handle_update(make_update("/alerts 3 10")))
        self.assertEqual(self.indexer.last_alert_args, (3, 10))
        _, text, _ = self.tg.sent[0]
        self.assertIn("Rule 100133", text)
        self.assertIn("fw-internal.itcorner.id", text)
        self.assertIn("10.10.60.2", text)
        self.assertIn("Lokal host (FIM: /etc/nginx/nginx.conf)", text)
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)

    def test_cmd_topip(self):
        self.assertTrue(self.handler.handle_update(make_update("/topip 48")))
        self.assertEqual(self.indexer.last_topip_args, (48, 7, 10))
        _, text, _ = self.tg.sent[0]
        self.assertIn("48 jam", text)
        self.assertIn("10.10.60.2", text)
        self.assertIn("66", text)

    def test_cmd_cases_escapes_html(self):
        self.assertTrue(self.handler.handle_update(make_update("/cases 4")))
        _, text, _ = self.tg.sent[0]
        self.assertIn("Open/InProgress: <code>1</code>", text)
        self.assertIn("Closed: <code>1</code>", text)
        self.assertIn("Case #4", text)
        self.assertIn("Case #2", text)
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)

    def test_graceful_degradation_when_backends_down_or_unconfigured(self):
        handler = bot.SOCBotHandler(
            make_config(),
            self.tg,
            FakeIndexerClient(configured=False),
            FakeWazuhApiClient(configured=False),
            FakeTheHiveClient(fail_error=bot.HttpApiError(0, "Koneksi timeout")),
            service_checker=lambda: {"wazuh-manager": "active"},
            load_getter=lambda: "0.10 / 0.10 / 0.10",
            clock=self.clock,
        )
        self.assertTrue(handler.handle_update(make_update("/status")))
        _, text, _ = self.tg.sent[-1]
        self.assertIn("WAZUH_INDEXER_PASS", text)
        self.assertIn("WAZUH_API_PASS", text)
        self.assertIn("Koneksi timeout", text)

    def test_cmd_status_handles_cluster_health_403_rbac_gracefully(self):
        class IndexerCluster403(FakeIndexerClient):
            def cluster_health(self):
                raise bot.HttpApiError(403, "no permissions for [cluster:monitor/health]")

        handler = bot.SOCBotHandler(
            make_config(),
            self.tg,
            IndexerCluster403(),
            self.wazuh_api,
            self.thehive,
            service_checker=lambda: {
                "wazuh-manager": "active",
                "wazuh-indexer": "active",
                "wazuh-dashboard": "active",
            },
            resource_getter=lambda: {
                "cpu_pct": 92.3,
                "load": "0.02 / 0.02 / 0.00",
                "ram": {"used_gib": 3.9, "total_gib": 7.8, "percent": 50.0},
                "disk": {"used_gib": 20.0, "total_gib": 60.0, "percent": 33.3},
            },
            clock=self.clock,
        )
        self.assertTrue(handler.handle_update(make_update("/status")))
        _, text, _ = self.tg.sent[-1]
        self.assertIn("🔴 CPU: <code>92.3%</code>", text)
        self.assertIn("RBAC read-only", text)
        self.assertNotIn("security_exception", text)
        self.assertIn("1250", text)
        self.assertIn("<code>10.10.40.2</code>", text)

    def test_wazuh_api_list_agents_uses_valid_sort_id(self):
        client = bot.WazuhApiClient(make_config(wazuh_api_pass="dummy"))
        called_paths: list[str] = []

        def fake_get(path: str):
            called_paths.append(path)
            return {"data": {"affected_items": []}}

        client._get = fake_get
        result = client.list_agents(limit=50)
        self.assertEqual(result, [])
        self.assertEqual(called_paths, ["/agents?limit=50&sort=id"])


if __name__ == "__main__":
    unittest.main()
