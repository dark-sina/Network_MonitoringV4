"""tests/test_regressions.py — pinned behaviour for the 4.0.6 bug-fix pass.

Every test here exists because the code silently did the wrong thing before;
none of them touch the user's settings, network or system state.

Run:  ./.venv/Scripts/python.exe tests/test_regressions.py
"""

import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

NETSH_INTERFACES = """\r
There is 1 interface on the system: \r
\r
    Name                   : Wi-Fi\r
    Description            : MediaTek Wi-Fi 7 MT7925 Wireless LAN Card\r
    GUID                   : 6273ddad-cb2e-464d-8729-3218bb7415f5\r
    Physical address       : 60:ff:9e:46:d0:c2\r
    State                  : connected\r
    SSID                   : HomeNet\r
    BSSID                  : aa:bb:cc:dd:ee:ff\r
    Radio type             : 802.11ax\r
    Authentication         : WPA2-Personal\r
    Cipher                 : CCMP\r
    Channel                : 36\r
    Receive rate (Mbps)    : 1200\r
    Transmit rate (Mbps)   : 1200\r
    Signal                 : 92%\r
"""


class TestWifiInterfaceParser(unittest.TestCase):
    """The old parser looked for startswith("Name:") and netsh pads the label,
    so the adapter table and profile export were always empty."""

    def test_padded_labels_are_parsed(self):
        from app4 import wifi_manager as wm
        with mock.patch.object(wm, "_run", return_value=(True, NETSH_INTERFACES)):
            rows = wm.interfaces()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["name"], "Wi-Fi")
        self.assertEqual(row["state"], "connected")
        self.assertEqual(row["ssid"], "HomeNet")
        self.assertEqual(row["bssid"], "aa:bb:cc:dd:ee:ff")
        self.assertEqual(row["channel"], 36)
        self.assertEqual(row["signal_pct"], 92)
        self.assertEqual(row["auth"], "WPA2-Personal")

    def test_failed_netsh_returns_empty(self):
        from app4 import wifi_manager as wm
        with mock.patch.object(wm, "_run", return_value=(False, "boom")):
            self.assertEqual(wm.interfaces(), [])


class TestHostRangeParser(unittest.TestCase):
    """`192.168.1.1-50` was documented in the placeholder but raised
    ValueError from ipaddress."""

    def test_short_and_full_ranges(self):
        from app4 import scanners
        self.assertEqual(scanners._parse_host_range("127.0.0.1-3"),
                         ["127.0.0.1", "127.0.0.2", "127.0.0.3"])
        self.assertEqual(scanners._parse_host_range("10.0.0.9-10.0.0.11"),
                         ["10.0.0.9", "10.0.0.10", "10.0.0.11"])

    def test_not_a_range_falls_through_to_cidr(self):
        from app4 import scanners
        self.assertEqual(scanners._parse_host_range("192.168.1.0/24"), [])
        self.assertEqual(scanners._parse_host_range("not-a-range"), [])

    def test_bad_octet_is_rejected(self):
        from app4 import scanners
        with self.assertRaises(ValueError):
            scanners._parse_host_range("192.168.1.1-999")

    def test_subnet_scan_accepts_a_range(self):
        from app4 import scanners
        with mock.patch.object(scanners, "_tcp_probe", return_value=None), \
                mock.patch.object(scanners, "_icmp_probe", return_value=1.0):
            rows = [ev["row"] for ev in scanners.subnet_scan("127.0.0.1-2")
                    if "row" in ev]
        self.assertEqual([r["ip"] for r in rows], ["127.0.0.1", "127.0.0.2"])
        self.assertTrue(all(r["online"] for r in rows))


class TestFirewallActionWorker(unittest.TestCase):
    """`_run_action` dropped its kwargs, so add_rule never saw the port,
    executable, direction or action the user picked."""

    def test_kwargs_reach_the_action(self):
        from app4.tabs.tab_firewall import FwActionWorker
        seen = {}

        def fake_add(name, **kwargs):
            seen.update({"name": name, **kwargs})
            return True, "ok"

        worker = FwActionWorker(fake_add, ("Probe",),
                                {"port": "8080", "action": "allow"})
        worker.run()                      # synchronous: no event loop needed
        self.assertEqual(seen, {"name": "Probe", "port": "8080",
                                "action": "allow"})

    def test_failed_action_does_not_raise(self):
        from app4.tabs.tab_firewall import FwActionWorker

        def boom(*_a, **_k):
            raise RuntimeError("netsh exploded")

        worker = FwActionWorker(boom, ())
        worker.run()                      # must swallow and report


class TestPcapExport(unittest.TestCase):
    """The PCAP button used to open a 'next build' dialog."""

    def test_header_and_records(self):
        from app4.tabs.tab_capture import CaptureTab
        frames = [(1_700_000_000.25, b"\x45" + b"\x00" * 27, 101),
                  (1_700_000_001.5, b"\x45" + b"\x01" * 27, 101)]
        path = os.path.join(tempfile.gettempdir(), "nm4_test_regression.pcap")
        try:
            CaptureTab._write_pcap(path, frames)
            with open(path, "rb") as fh:
                blob = fh.read()
        finally:
            if os.path.exists(path):
                os.remove(path)

        magic, vmaj, _vmin, _tz, _sig, snap, link = struct.unpack(
            "<IHHiIII", blob[:24])
        self.assertEqual(magic, 0xA1B2C3D4)
        self.assertEqual(vmaj, 2)
        self.assertEqual(snap, 65535)
        self.assertEqual(link, 101)        # LINKTYPE_RAW: Windows RCVALL
        self.assertEqual(len(blob), 24 + 2 * (16 + 28))

        sec, usec, incl, orig = struct.unpack("<IIII", blob[24:40])
        self.assertEqual(sec, 1_700_000_000)
        self.assertEqual(usec, 250_000)
        self.assertEqual((incl, orig), (28, 28))


class TestSecurityAuditCards(unittest.TestCase):
    """Re-running the anomaly audit stacked duplicate finding cards."""

    def test_audit_replaces_previous_findings(self):
        try:
            from PySide6.QtWidgets import QApplication
        except Exception:                 # Qt missing: nothing to assert
            self.skipTest("PySide6 is not installed")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])  # noqa: F841

        from app4.tabs.tab_security import SecurityTab

        class _Main:
            lang = "fa"
            settings: dict = {}

        tab = SecurityTab(_Main())
        finding = {"severity": "low", "title": "probe", "detail": "d",
                   "mitigation": "m"}
        tab._audit_done([finding])
        first = tab.results_lay.count()
        tab._audit_done([finding, finding])
        second = tab.results_lay.count()
        self.assertEqual((first, second), (1, 2))


class TestWebPanelInputValidation(unittest.TestCase):
    """`/api/geoip` pasted the raw query value into provider URLs."""

    def test_host_must_look_like_an_ip(self):
        from app4 import webremote
        self.assertEqual(webremote.api_geoip("8.8.8.8/x?y=1"),
                         {"error": "invalid IP address"})
        self.assertEqual(webremote.api_geoip("1.1.1.1'\" "),
                         {"error": "invalid IP address"})


class TestUptimeStore(unittest.TestCase):
    """Per-minute buckets back the 24h/30d uptime %, the strip and outages."""

    def setUp(self):
        from app4.uptime import UptimeStore
        self.path = os.path.join(tempfile.gettempdir(),
                                 f"nm4_uptime_test_{os.getpid()}.db")
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(self.path + suffix)
            except OSError:
                pass
        self.store = UptimeStore(self.path)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(self.path + suffix)
            except OSError:
                pass

    def test_samples_fold_into_one_minute_bucket(self):
        base = 1_700_000_010.0
        for rtt in (10.0, 20.0, None):
            self.store.add("dns", base, rtt is not None, rtt)
        self.store.add("dns", base + 50, True, 30.0)   # same minute
        self.store.add("dns", base + 61, False, None)  # next minute

        s = self.store.summary("dns", 24, now=base + 120)
        self.assertEqual(s["ok"], 3)
        self.assertEqual(s["fail"], 2)
        self.assertAlmostEqual(s["uptime"], 60.0)
        self.assertAlmostEqual(s["avg_rtt"], 20.0)     # (10+20+30)/3
        self.assertEqual(len(self.store.series("dns", 24, now=base + 120)), 2)

    def test_consecutive_failed_minutes_become_one_outage(self):
        base = 1_700_000_000 - 1_700_000_000 % 60
        for minute in (0, 1, 2):
            for _ in range(2):
                self.store.add("gw", base + minute * 60, False, None)
        for _ in range(2):
            self.store.add("gw", base + 10 * 60, False, None)   # gap

        out = self.store.outages("gw", 24, now=base + 700, min_fail=2)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["start"], base + 600)           # newest first
        self.assertEqual(out[0]["seconds"], 60)
        self.assertEqual(out[1]["start"], base)
        self.assertEqual(out[1]["seconds"], 180)

    def test_purge_drops_only_old_buckets(self):
        now = 1_700_000_000
        self.store.add("gw", now - 40 * 86400, True, 5.0)
        self.store.add("gw", now, True, 5.0)
        self.store.purge(now)
        self.assertEqual(self.store.summary("gw", 24 * 40, now=now)["samples"], 1)


class TestVpnCheck(unittest.TestCase):
    """Tunnel names, exit-IP parsing, leak verdict and the IP-change alert."""

    def test_tunnel_adapter_names(self):
        from app4.vpn_check import is_tunnel_name
        for name in ("WireGuard Tunnel", "TAP-Windows Adapter V9",
                     "wintun", "Tailscale", "Hiddify", "ProtonVPN TUN"):
            self.assertTrue(is_tunnel_name(name), name)
        for name in ("Ethernet", "Wi-Fi", "Ethernet 2", "Local Area Connection"):
            self.assertFalse(is_tunnel_name(name), name)

    def test_ip_consensus_beats_a_single_misrouted_source(self):
        """api.ipify.org reached this machine through a German relay while
        every other echo service saw the Iranian address; one provider must
        never decide the answer alone."""
        from app4 import vpn_check
        with mock.patch.object(vpn_check, "public_ip_votes", return_value={
                "2.188.38.113": 5, "104.167.27.234": 1}):
            ip, votes = vpn_check.consensus_public_ip()
        self.assertEqual(ip, "2.188.38.113")
        self.assertEqual(votes["2.188.38.113"], 5)

    def test_exit_ip_parsing_and_fallback(self):
        from app4 import vpn_check
        with mock.patch.object(vpn_check, "consensus_public_ip",
                               return_value=(None, {})):
            self.assertIsNone(vpn_check.external_ip())
        geo = {"ip": "1.2.3.4", "country": "Netherlands",
               "country_code": "nl", "city": "Amsterdam",
               "connection": {"isp": "Example Hosting"}}
        with mock.patch.object(vpn_check, "consensus_public_ip",
                               return_value=("1.2.3.4", {"1.2.3.4": 3})), \
                mock.patch.object(vpn_check, "_http_json", return_value=geo):
            info = vpn_check.external_ip()
        self.assertEqual(info["ip"], "1.2.3.4")
        self.assertEqual(info["country_code"], "NL")
        self.assertEqual(info["isp"], "Example Hosting")
        self.assertEqual(info["votes"], {"1.2.3.4": 3})

    def test_dns_leak_verdict_compares_countries(self):
        from app4 import vpn_check
        reply = [{"ip": "9.9.9.9", "type": "dns", "country_code": "NL",
                  "country_name": "Netherlands", "asn": "AS1"},
                 {"ip": "5.5.5.5", "type": "ip", "country_code": "IR"}]
        with mock.patch.object(vpn_check.socket, "getaddrinfo",
                               side_effect=OSError), \
                mock.patch.object(vpn_check, "_http_json", return_value=reply):
            same = vpn_check.dns_leak_test(exit_country="NL")
            other = vpn_check.dns_leak_test(exit_country="DE")
        self.assertFalse(same["leak"])
        self.assertEqual([s["ip"] for s in same["servers"]], ["9.9.9.9"])
        self.assertTrue(other["leak"])

    def test_local_dns_verdict_uses_resolver_kind(self):
        from app4.vpn_check import local_dns_verdict
        self.assertIsNone(local_dns_verdict(False, ["10.0.0.1"]))
        self.assertTrue(local_dns_verdict(True, ["10.0.0.1", "1.1.1.1"]))
        self.assertTrue(local_dns_verdict(True, ["192.168.1.1"]))
        self.assertFalse(local_dns_verdict(True, ["1.1.1.1", "9.9.9.9"]))

    def test_engine_flags_ip_change_once(self):
        from app4.vpn_check import VpnEngine
        ips = iter(["1.1.1.1", "1.1.1.1", "2.2.2.2"])

        def checker(do_leak=True):
            return {"tunnels": ["wg0"], "tunnel": True,
                    "exit": {"ip": next(ips), "country_code": "NL"},
                    "dns": [],
                    "leak": {"servers": [], "leak": False} if do_leak else None}

        engine = VpnEngine(leak_every=3600, checker=checker)
        first = engine.step(now=1000)
        self.assertIsNone(first["ip_changed"])
        self.assertIsNone(engine.step(now=1001)["ip_changed"])
        third = engine.step(now=1002)
        self.assertEqual(third["ip_changed"], {"old": "1.1.1.1", "new": "2.2.2.2"})
        self.assertIsNotNone(third["last_change"])
        self.assertFalse(third["leak_appeared"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
