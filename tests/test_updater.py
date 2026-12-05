"""Tests for netmon.updater — run with:  python tests/test_updater.py

Pure-function tests always run. The live GitHub API test is skipped
automatically when the machine is offline.
"""
import json
import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")

from netmon.updater import (  # noqa: E402
    UpdateError,
    _pick_asset,
    fetch_latest_release,
    is_newer,
    parse_version,
)


class VersionTests(unittest.TestCase):
    def test_parse_version_basic(self):
        self.assertEqual(parse_version("3.4.4"), (3, 4, 4))
        self.assertEqual(parse_version("v3.4.4"), (3, 4, 4))
        self.assertEqual(parse_version("V10.2"), (10, 2))

    def test_parse_version_junk(self):
        self.assertEqual(parse_version(""), (0,))
        self.assertEqual(parse_version("garbage"), (0,))
        self.assertEqual(parse_version("3.4.10-beta2"), (3, 4, 10))

    def test_parse_version_embedded_in_tag(self):
        # The real-world tag convention of dark-sina/network_monitoring.
        self.assertEqual(parse_version("Network_Monitor_V3.4.4"), (3, 4, 4))
        self.assertTrue(is_newer("Network_Monitor_V3.4.5", "3.4.4"))
        self.assertFalse(is_newer("Network_Monitor_V3.4.4", "3.4.4"))

    def test_is_newer(self):
        self.assertTrue(is_newer("v3.4.5", "3.4.4"))
        self.assertTrue(is_newer("3.4.10", "3.4.9"))  # component-wise, not string
        self.assertTrue(is_newer("4.0", "3.9.9"))
        self.assertFalse(is_newer("3.4.4", "3.4.4"))
        self.assertFalse(is_newer("v3.4.3", "3.4.4"))


class AssetTests(unittest.TestCase):
    def test_prefers_setup_exe(self):
        release = {"assets": [
            {"name": "NetworkMonitor-3.4.5-portable.zip", "size": 10},
            {"name": "NetworkMonitor-Setup-3.4.5.exe", "size": 20},
            {"name": "other.exe", "size": 5},
        ]}
        self.assertEqual(_pick_asset(release)["name"], "NetworkMonitor-Setup-3.4.5.exe")

    def test_falls_back_to_any_exe_then_zip(self):
        self.assertEqual(_pick_asset({"assets": [{"name": "app.exe"}]})["name"], "app.exe")
        self.assertEqual(_pick_asset({"assets": [{"name": "p.zip"}]})["name"], "p.zip")
        self.assertIsNone(_pick_asset({"assets": []}))

    def test_fetch_rejects_bad_repo(self):
        with self.assertRaises(UpdateError):
            fetch_latest_release("not-a-repo")
        with self.assertRaises(UpdateError):
            fetch_latest_release("")


class FetchTests(unittest.TestCase):
    RELEASE = {
        "tag_name": "v3.5.0",
        "name": "Network Monitor 3.5.0",
        "html_url": "https://github.com/acme/NetworkMonitor/releases/tag/v3.5.0",
        "assets": [
            {"name": "NetworkMonitor-Setup-3.5.0.exe", "size": 69_521_151,
             "browser_download_url": "https://example.com/setup.exe"},
        ],
    }

    def _patch_urlopen(self, payload: bytes):
        ctx = mock.MagicMock()
        ctx.__enter__ = mock.MagicMock(return_value=mock.MagicMock(read=lambda: payload))
        ctx.__exit__ = mock.MagicMock(return_value=False)
        return mock.patch("netmon.updater.urllib.request.urlopen", return_value=ctx)

    def test_fetch_parses_release(self):
        with self._patch_urlopen(json.dumps(self.RELEASE).encode()):
            info = fetch_latest_release("acme/NetworkMonitor")
        self.assertEqual(info["tag"], "v3.5.0")
        self.assertEqual(info["asset_name"], "NetworkMonitor-Setup-3.5.0.exe")
        self.assertEqual(info["asset_kind"], "setup")
        self.assertTrue(is_newer(info["tag"], "3.4.4"))

    def test_fetch_404_maps_to_friendly_error(self):
        import urllib.error

        err = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch(
            "netmon.updater.urllib.request.urlopen", side_effect=err
        ):
            with self.assertRaises(UpdateError) as cm:
                fetch_latest_release("acme/missing")
        self.assertIn("404", str(cm.exception))


class LiveApiTests(unittest.TestCase):
    def test_real_repo_release(self):
        """Hits the real API — skipped when offline."""
        try:
            info = fetch_latest_release("microsoft/vscode", timeout=10)
        except UpdateError as exc:
            self.skipTest(f"offline or rate-limited: {exc}")
        self.assertTrue(info["tag"])
        self.assertTrue(info["html_url"].startswith("https://"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
