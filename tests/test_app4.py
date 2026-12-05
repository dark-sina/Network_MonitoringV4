"""tests/test_app4.py — smoke tests for the V4 app (no GUI shown).

Run:  ./.venv/Scripts/python.exe tests/test_app4.py
"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app4 import notifier, settings as settings_mod, strings, theme  # noqa: E402


class TestStrings(unittest.TestCase):
    def test_fa_and_en_complete(self):
        for key in strings.STRINGS["fa"]:
            self.assertIn(key, strings.STRINGS["en"], f"missing EN: {key}")

    def test_tr_fallback(self):
        self.assertEqual(strings.tr("de", "dashboard"), strings.tr("fa", "dashboard"))
        self.assertEqual(strings.tr("en", "settings"), "Settings")


class TestTheme(unittest.TestCase):
    def test_qss_builds_both_themes(self):
        for name in ("dark", "light"):
            qss = theme.build_qss(name)
            self.assertIn("QMainWindow", qss)
            self.assertIn("#Nav", qss)
    def test_unknown_theme_falls_back_to_dark(self):
        self.assertEqual(theme.build_qss("nope"), theme.build_qss("dark"))

    def test_palettes_complete(self):
        keys = set(theme._DARK)
        self.assertEqual(keys, set(theme._LIGHT))


class TestSettings(unittest.TestCase):
    """Runs against a throwaway settings path: a test must never write the
    user's real %APPDATA% file (it holds language, PIN hash, channels)."""

    def setUp(self):
        import tempfile
        self._dir = tempfile.mkdtemp()
        self._orig_path = settings_mod._settings_path
        self._orig_legacy = settings_mod._legacy_paths
        settings_mod._settings_path = lambda: os.path.join(
            self._dir, settings_mod.SETTINGS_NAME)
        settings_mod._legacy_paths = lambda: []

    def tearDown(self):
        settings_mod._settings_path = self._orig_path
        settings_mod._legacy_paths = self._orig_legacy

    def test_roundtrip(self):
        data = settings_mod.load_settings()
        data["interval"] = 3.5
        self.assertTrue(settings_mod.save_settings(data))
        self.assertEqual(settings_mod.load_settings()["interval"], 3.5)
        data["interval"] = 2.0
        settings_mod.save_settings(data)

    def test_defaults_merge(self):
        data = settings_mod.load_settings()
        for key in settings_mod.DEFAULTS:
            self.assertIn(key, data)


class TestNotifier(unittest.TestCase):
    """Network calls are mocked; only dispatch/validation is tested."""

    def test_unknown_kind(self):
        with self.assertRaises(notifier.NotifierError):
            notifier.send_text({"kind": "nope"}, "hi")

    def test_missing_fields(self):
        for kind in ("bale", "eitaa", "telegram"):
            with self.assertRaises(notifier.NotifierError):
                notifier.send_text({"kind": kind}, "hi")
        with self.assertRaises(notifier.NotifierError):
            notifier.send_text({"kind": "webhook"}, "hi")
        with self.assertRaises(notifier.NotifierError):
            notifier.send_text({"kind": "email", "smtp_user": "a@b.c"}, "hi")

    def test_bale_dispatch_mocked(self):
        cfg = {"kind": "bale", "token": "123:x", "chat": "555"}
        with mock.patch.object(notifier, "_http_post_json",
                               return_value={"ok": True}) as post:
            notifier.send_text(cfg, "hello")
            url = post.call_args[0][0]
            self.assertTrue(url.startswith("https://tapi.bale.ai/bot123:x/"))
            self.assertEqual(post.call_args[0][1]["chat_id"], "555")

    def test_telegram_proxy_passed(self):
        cfg = {"kind": "telegram", "token": "t", "chat": "c",
               "proxy": "socks5://127.0.0.1:1080"}
        with mock.patch.object(notifier, "_http_post_json",
                               return_value={"ok": True}) as post:
            notifier.send_text(cfg, "hello")
            self.assertEqual(post.call_args[0][2], "socks5://127.0.0.1:1080")

    def test_webhook_mocked(self):
        cfg = {"kind": "webhook", "url": "https://example.com/hook"}
        with mock.patch.object(notifier, "_http_post_json",
                               return_value={"ok": True}) as post:
            notifier.send_text(cfg, "hello")
            self.assertEqual(post.call_args[0][0], "https://example.com/hook")

    def test_send_all_skips_disabled(self):
        chans = [{"kind": "webhook", "url": "https://a", "name": "A",
                  "enabled": False},
                 {"kind": "webhook", "url": "https://b", "name": "B"}]
        with mock.patch.object(notifier, "_http_post_json",
                               return_value={"ok": True}) as post:
            results = notifier.send_all(chans, "msg")
            self.assertEqual(post.call_count, 1)
            self.assertEqual(len(results), 1)
            self.assertTrue(results[0][1])


class TestEngineLogic(unittest.TestCase):
    def test_uptime_format(self):
        from app4.engine import MonitorEngine
        self.assertEqual(MonitorEngine._fmt_uptime(45), "0 دقیقه")
        self.assertIn("دقیقه", MonitorEngine._fmt_uptime(125))
        self.assertIn("ساعت", MonitorEngine._fmt_uptime(7200))
        self.assertIn("روز", MonitorEngine._fmt_uptime(90000))

    def test_host_fqdn(self):
        from app4.engine import host_fqdn
        self.assertTrue(host_fqdn())


class TestWebRemote(unittest.TestCase):
    """Real HTTP server on an ephemeral loopback port — auth + API contract."""

    @classmethod
    def setUpClass(cls):
        from app4 import webremote
        cls.wr = webremote
        salt, phash = webremote.hash_pin("1234")
        cls.settings = {"remote": {"enabled": True, "port": 0,
                                   "pin_salt": salt, "pin_hash": phash}}
        webremote.set_hooks({})              # no GUI in unit tests
        webremote.set_gui_executor(None)
        port = webremote.start(0, cls.settings, bind="127.0.0.1")
        cls.base = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls):
        cls.wr.stop()

    # -- tiny HTTP helper (http.client so Host header is controllable)
    def _req(self, path, body=None, cookie=None, host_hdr=None, method=None):
        import http.client
        from urllib.parse import urlparse
        u = urlparse(self.base)
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
        headers = {}
        if host_hdr:
            headers["Host"] = host_hdr
        if cookie:
            headers["Cookie"] = cookie
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
            headers["X-NM4"] = "1"
        conn.request(method or ("POST" if body is not None else "GET"),
                     path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        setc = resp.getheader("Set-Cookie") or ""
        conn.close()
        try:
            parsed = json.loads(raw or "{}")
        except Exception:
            parsed = {}
        return resp.status, parsed, setc

    def test_a_pin_hashing(self):
        salt, h = self.wr.hash_pin("hello")
        self.assertNotEqual(salt, self.wr.hash_pin("hello")[0])  # unique salt
        self.assertTrue(self.wr.verify_pin("hello", salt, h))
        self.assertFalse(self.wr.verify_pin("hello2", salt, h))
        self.assertFalse(self.wr.verify_pin("hello", "ff", "ff"))

    def test_b_login_and_session(self):
        st, body, _ = self._req("/api/overview")
        self.assertEqual(st, 401)                       # no cookie yet
        st, body, setc = self._req("/api/login", {"pin": "1234"})
        self.assertEqual(st, 200)
        self.assertIn("nm4s=", setc)
        cookie = setc.split(";")[0]
        st, body, _ = self._req("/api/session", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertTrue(body["auth"])
        st, body, _ = self._req("/api/overview", cookie=cookie)
        self.assertEqual(st, 200)
        for key in ("cpu", "ram", "dl", "ul", "uptime_s", "engine_running"):
            self.assertIn(key, body)
        st, body, _ = self._req("/api/system", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertIn("hostname", body)
        st, body, _ = self._req("/api/logout", body={}, cookie=cookie)
        self.assertEqual(st, 200)
        st, body, _ = self._req("/api/overview", cookie=cookie)
        self.assertEqual(st, 401)                       # session dropped

    def test_c_wrong_pin_then_lockout(self):
        for _ in range(5):
            st, body, _ = self._req("/api/login", {"pin": "0000"})
            self.assertEqual(st, 401)
        st, body, _ = self._req("/api/login", {"pin": "1234"})
        self.assertEqual(st, 429)                       # locked (even correct)

    def test_d_post_requires_nm4_header(self):
        import http.client
        from urllib.parse import urlparse
        u = urlparse(self.base)
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
        conn.request("POST", "/api/power",
                     body=json.dumps({"action": "lock"}).encode(),
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        code = resp.status
        resp.read()
        conn.close()
        self.assertEqual(code, 403)                     # CSRF guard

    def test_e_bad_host_header_rejected(self):
        st, body, _ = self._req("/api/session", host_hdr="evil.example.com")
        self.assertEqual(st, 403)                       # DNS-rebinding guard

    def test_f2_logout_clears_the_cookie(self):
        # Login may be rate-limited by an earlier test, so build the session
        # directly and exercise the logout response itself.
        token = self.wr._state.new_session()
        st, body, setc = self._req("/api/logout", body={},
                                   cookie=f"nm4s={token}")
        self.assertEqual(st, 200)
        self.assertIn("nm4s=", setc)
        self.assertIn("Max-Age=0", setc)
        self.assertFalse(self.wr._state.has_session(token))

    def test_f3_panel_is_loopback_by_default(self):
        # Exposing the panel to the LAN must stay an explicit opt-in.
        from app4.settings import DEFAULTS
        self.assertEqual(self.wr.DEFAULT_BIND, "127.0.0.1")
        self.assertFalse(DEFAULTS["remote"]["allow_lan"])
        # The test server was started on loopback: no LAN URLs advertised.
        self.assertEqual(self.wr.urls(),
                         [f"http://127.0.0.1:{self.wr.bound_port()}"])

    def test_f4_existing_enabled_panel_keeps_lan_access(self):
        """A config from before allow_lan existed must not lose phone access."""
        import json as _json
        import tempfile
        old = settings_mod._settings_path()
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "netmon_settings4.json")
        with open(path, "w", encoding="utf-8") as fh:
            _json.dump({"remote": {"enabled": True, "port": 8989}}, fh)
        try:
            settings_mod._settings_path = lambda: path
            cfg = settings_mod.load_settings()
            self.assertTrue(cfg["remote"]["allow_lan"])
        finally:
            settings_mod._settings_path = old

    def test_f_pin_not_set(self):
        old = self.wr._state.settings
        try:
            self.wr._state.settings = {"remote": {}}
            st, body, _ = self._req("/api/login", {"pin": "1234"})
            self.assertEqual(st, 400)
            self.assertEqual(body["error"], "pin_not_set")
        finally:
            self.wr._state.settings = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
