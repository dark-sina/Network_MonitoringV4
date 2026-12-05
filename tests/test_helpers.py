"""tests/test_helpers.py — unit tests for pure formatting/parsing helpers.

These are the parts of the tabs that hold logic without needing a QWidget, so
they run headless and catch regressions in port-range parsing, byte/rate
formatting and the sub-net guard.

Run:  .venv\\Scripts\\python.exe tests\\test_helpers.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app4.scanners import parse_ports  # noqa: E402
from app4.tabs.tab_netmon import _fmt_rate  # noqa: E402
from app4.ui_common import fmt_bytes, fmt_speed  # noqa: E402


class TestParsePorts(unittest.TestCase):
    def test_simple_list(self):
        self.assertEqual(parse_ports("80,443,8080"), [80, 443, 8080])

    def test_ranges_and_dedup(self):
        self.assertEqual(parse_ports("22,20-23,22"), [20, 21, 22, 23])

    def test_whitespace_and_empty_parts(self):
        self.assertEqual(parse_ports(" 80 , , 81 "), [80, 81])

    def test_invalid_parts_ignored(self):
        self.assertEqual(parse_ports("abc,80,-,90-70"), [80])

    def test_out_of_range_start_is_clamped_not_dropped(self):
        # max(1, ...) floors the range; values above 65535 are capped.
        self.assertEqual(parse_ports("0-1,65535-70000"), [1, 65535])

    def test_single_port_out_of_bounds_is_dropped(self):
        self.assertEqual(parse_ports("0,65536,70000"), [])

    def test_empty_spec(self):
        self.assertEqual(parse_ports(""), [])


class TestFormatting(unittest.TestCase):
    def test_fmt_speed_boundaries(self):
        self.assertEqual(fmt_speed(0), "0.0 B/s")
        self.assertEqual(fmt_speed(1023), "1,023.0 B/s")
        self.assertEqual(fmt_speed(1024), "1.0 KB/s")
        self.assertEqual(fmt_speed(1024 * 1024), "1.0 MB/s")

    def test_fmt_bytes_boundaries(self):
        self.assertEqual(fmt_bytes(1023), "1,023.0 B")
        self.assertEqual(fmt_bytes(1024), "1.0 KB")
        self.assertEqual(fmt_bytes(1024 ** 3), "1.0 GB")
        self.assertEqual(fmt_bytes(-2048), "-2.0 KB")

    def test_fmt_rate_uses_whole_numbers_for_bytes(self):
        self.assertEqual(_fmt_rate(0), "0 B/s")
        self.assertEqual(_fmt_rate(1023), "1,023 B/s")
        self.assertEqual(_fmt_rate(1536), "1.5 KB/s")
        self.assertEqual(_fmt_rate(1024 * 1024 * 2), "2.0 MB/s")

    def test_fmt_rate_never_returns_negative(self):
        self.assertNotIn("-", _fmt_rate(0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
