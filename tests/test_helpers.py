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

import json
import os
import tempfile
from unittest import mock  # noqa: E402

from app4 import settings as settings_mod  # noqa: E402
from app4.scanners import parse_ports  # noqa: E402
from app4.tabs.tab_netmon import _fmt_rate, quality_for  # noqa: E402
from app4.tabs.tab_processes import _NumItem  # noqa: E402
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


class TestQualityThresholds(unittest.TestCase):
    """The saturation banner used to be inline in the tab's _refresh()."""

    THR = 2048 * 1024        # the tab's default: 2048 KB/s

    def test_below_threshold_is_ok(self):
        self.assertEqual(quality_for(self.THR * 0.5, self.THR), "ok")

    def test_exactly_threshold_is_still_ok(self):
        self.assertEqual(quality_for(self.THR, self.THR), "ok")

    def test_above_threshold_warns(self):
        self.assertEqual(quality_for(self.THR * 1.5, self.THR), "warn")

    def test_above_double_is_bad(self):
        self.assertEqual(quality_for(self.THR * 3, self.THR), "bad")

    def test_zero_threshold_never_divides_by_zero(self):
        self.assertEqual(quality_for(10_000, 0), "ok")


class TestNumericSortItem(unittest.TestCase):
    """Process table sorted "1,024 MB" before "999 MB" as plain text."""

    def test_sorts_by_number_not_label(self):
        small = _NumItem("999 MB", 999)
        big = _NumItem("1,024 MB", 1024)
        self.assertLess(small, big)
        self.assertFalse(big < small)

    def test_text_sorting_would_have_been_wrong(self):
        # Documents the bug this class fixes.
        self.assertLess("1,024 MB", "999 MB")


class TestFrozenSettingsMigration(unittest.TestCase):
    """A frozen build must migrate netmon_settings4.json from beside the exe."""

    def test_legacy_paths_include_the_exe_directory(self):
        exe_dir = tempfile.mkdtemp()
        exe = os.path.join(exe_dir, "NetworkMonitor4.exe")
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", exe):
            paths = settings_mod._legacy_paths()
        self.assertIn(os.path.join(exe_dir, settings_mod.SETTINGS_NAME), paths)

    def test_migration_copies_the_old_file(self):
        exe_dir = tempfile.mkdtemp()
        exe = os.path.join(exe_dir, "NetworkMonitor4.exe")
        old = os.path.join(exe_dir, settings_mod.SETTINGS_NAME)
        with open(old, "w", encoding="utf-8") as fh:
            json.dump({"language": "en", "remote_pin": "x"}, fh)
        target = os.path.join(tempfile.mkdtemp(), settings_mod.SETTINGS_NAME)
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", exe):
            settings_mod._migrate_if_needed(target)
        with open(target, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["language"], "en")

    def test_existing_target_is_never_overwritten(self):
        exe_dir = tempfile.mkdtemp()
        exe = os.path.join(exe_dir, "NetworkMonitor4.exe")
        with open(os.path.join(exe_dir, settings_mod.SETTINGS_NAME), "w",
                  encoding="utf-8") as fh:
            json.dump({"language": "en"}, fh)
        target = os.path.join(tempfile.mkdtemp(), settings_mod.SETTINGS_NAME)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({"language": "fa"}, fh)
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", exe):
            settings_mod._migrate_if_needed(target)
        with open(target, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["language"], "fa")


if __name__ == "__main__":
    unittest.main(verbosity=2)
