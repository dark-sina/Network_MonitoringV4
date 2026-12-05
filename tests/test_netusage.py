"""tests/test_netusage.py — per-process traffic attribution (no real network).

Feeds the sampler synthetic NIC counters, sockets and process IO through a
fake psutil, then checks the accounting: each NIC's rate must be split across
its processes and the rows must add up to the reported total.

Run:  .venv\\Scripts\\python.exe tests\\test_netusage.py
"""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app4 import netusage  # noqa: E402


def _addr(ip):
    return types.SimpleNamespace(family=2, address=ip)


def _conn(pid, ip, status="ESTABLISHED", port=5000):
    return types.SimpleNamespace(pid=pid, status=status,
                                 laddr=types.SimpleNamespace(ip=ip, port=port))


class _FakeProc:
    def __init__(self, pid, name, io):
        self.info = {"pid": pid, "name": name, "io_counters": io}


def _io(recv, sent):
    return types.SimpleNamespace(recv_bytes=recv, send_bytes=sent)


class _Clock:
    """Monotonic stand-in for the ``time`` module inside netusage."""

    def __init__(self, start=1000.0, step=1.0):
        self.now = start
        self.step = step

    def time(self):
        self.now += self.step
        return self.now


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self._real_psutil = netusage.psutil
        self._real_time = netusage.time
        self.clock = _Clock()
        self.counters = [  # two polls → a 1 s window with 100 KB down / 10 KB up
            {"Eth": types.SimpleNamespace(bytes_recv=0, bytes_sent=0)},
            {"Eth": types.SimpleNamespace(bytes_recv=100_000, bytes_sent=10_000)},
        ]
        self.conns = [_conn(100, "10.0.0.2"), _conn(200, "10.0.0.2"),
                      _conn(300, "10.0.0.2"),
                      _conn(999, "10.0.0.2", status="LISTEN")]
        self.procs = [_FakeProc(100, "heavy.exe", _io(900_000, 100_000)),
                      _FakeProc(200, "light.exe", _io(10_000, 1_000)),
                      _FakeProc(300, "idle.exe", None)]
        # Each poll must see the next counter snapshot, like real psutil does.
        self._poll_index = 0

        def _next_counters(pernic=False):
            i = min(self._poll_index, len(self.counters) - 1)
            return self.counters[i]

        netusage.psutil = types.SimpleNamespace(
            net_io_counters=_next_counters,
            net_if_addrs=lambda: {"Eth": [_addr("10.0.0.2")]},
            net_connections=lambda kind="inet": self.conns,
            process_iter=lambda attrs=None: list(self.procs),
        )
        netusage.time = self.clock
        self.sampler = netusage.NetUsageSampler(interval=1.0)
        self.sampler._poll()          # seeds the baseline
        self._poll_index = 1
        self.sampler._poll()          # measures the delta

    def tearDown(self):
        netusage.psutil = self._real_psutil
        netusage.time = self._real_time

    def test_rows_sum_to_nic_total(self):
        rows = self.sampler.snapshot()
        total = self.sampler.total_rates()
        self.assertGreaterEqual(len(rows), 2)
        row_sum = sum(r["down_bps"] + r["up_bps"] for r in rows)
        nic_sum = total["down_bps"] + total["up_bps"]
        self.assertAlmostEqual(row_sum, nic_sum, delta=nic_sum * 0.02,
                               msg="rows must add up to the NIC total")

    def test_heavier_process_gets_the_bigger_share(self):
        rows = {r["pid"]: r for r in self.sampler.snapshot()}
        self.assertIn(100, rows)
        self.assertIn(200, rows)
        self.assertGreater(rows[100]["down_bps"], rows[200]["down_bps"])

    def test_unreadable_counters_are_marked_estimated(self):
        # The UI shows "~" for these: their rate is the equal-split fallback,
        # not a measurement. Rows with readable counters must stay unmarked.
        rows = {r["pid"]: r for r in self.sampler.snapshot()}
        self.assertTrue(rows[300]["estimated"])
        self.assertFalse(rows[100]["estimated"])

    def test_processes_without_io_counters_still_get_a_row(self):
        # pid 300 has an active socket but psutil cannot read its IO counters
        # (common without admin): it must not disappear from the table.
        self.assertIn(300, {r["pid"] for r in self.sampler.snapshot()})

    def test_listening_sockets_are_not_rows(self):
        self.assertNotIn(999, {r["pid"] for r in self.sampler.snapshot()})

    def test_counter_reset_is_clamped(self):
        self.counters.append({"Eth": types.SimpleNamespace(bytes_recv=10,
                                                          bytes_sent=5)})
        self._poll_index = len(self.counters) - 1
        self.sampler._poll()
        for r in self.sampler.snapshot():
            self.assertGreaterEqual(r["down_bps"], 0)
            self.assertGreaterEqual(r["up_bps"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
