"""Tests for netmon.tabs.security_audit scoring — python tests/test_security_audit.py"""
import datetime
import sys
import unittest

sys.path.insert(0, ".")


def _days_ago(days: int) -> str:
    """ISO date N days before today — fixtures must not age out."""
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

from netmon.tabs.security_audit import (  # noqa: E402
    CHECKS,
    compute_score,
    evaluate_checks,
)


def good_raw():
    """A fully hardened, fully readable machine."""
    return {
        "isAdmin": True,
        "defender": {
            "avEnabled": True, "rtEnabled": True, "behavior": True,
            "ioav": True, "nis": True, "tamper": True,
            "sigAgeDays": 1, "quickAge": 1, "engine": "1.1.1",
        },
        "defenderPrefs": {"cfa": 1, "exclusions": 0},
        "avProducts": [{"name": "Windows Defender", "state": 397568}],
        "firewall": [
            {"name": "Domain", "enabled": True, "inbound": "Block"},
            {"name": "Private", "enabled": True, "inbound": "Block"},
            {"name": "Public", "enabled": True, "inbound": "Block"},
        ],
        "wuService": {"status": "Running", "startType": "Manual"},
        # Relative to today: a recently patched machine must stay "ok" no
        # matter when the suite runs (the old fixed date silently rotted).
        "wuLastInstall": _days_ago(3),
        "rebootPending": False,
        "uac": {"enableLUA": 1, "consentAdmin": 5, "secureDesktop": 1},
        "passwordPolicy": {"minLen": 8, "lockout": 10, "unlockMinutes": 30},
        "guestDisabled": True,
        "builtinAdminDisabled": True,
        "autoLogon": {"auto": "0", "hasPassword": False},
        "bitlocker": {"status": "Encrypted", "protection": 1},
        "secureBoot": True,
        "tpm": {"present": True, "ready": True},
        "hvci": 1,
        "rdp": 1, "rdpNLA": 0,
        "remoteAssist": 0,
        "smb1": False,
        "smartScreen": "On",
        "networkProfiles": ["Private"],
    }


class ScoringTests(unittest.TestCase):
    def test_hardened_machine_scores_100(self):
        res = evaluate_checks(good_raw(), is_admin=True)
        score = compute_score(res)
        self.assertEqual(score["percent"], 100)
        self.assertEqual(score["grade"], "عالی")
        for r in res:
            self.assertEqual(r["status"], "ok", f"{r['id']} should be ok: {r['detail']}")
            self.assertEqual(r["points"], r["weight"])

    def test_weights_sum_to_100(self):
        self.assertEqual(sum(c["weight"] for c in CHECKS), 100)

    def test_unknown_excluded_from_denominator(self):
        raw = good_raw()
        # Non-admin: bitlocker/tpm probes absent → unknown; secureBoot null → unknown
        for k in ("bitlocker", "tpm"):
            raw.pop(k)
        raw["secureBoot"] = None
        res = evaluate_checks(raw, is_admin=False)
        score = compute_score(res)
        self.assertEqual(score["mx"], 100 - 6 - 3 - 4)  # 87
        self.assertEqual(score["percent"], 100)
        unknown = [r["id"] for r in res if r["status"] == "unknown"]
        self.assertEqual(set(unknown), {"enc_bitlocker", "enc_tpm", "enc_secureboot"})

    def test_firewall_off_costs_15(self):
        raw = good_raw()
        raw["firewall"] = [
            {"name": "Domain", "enabled": False, "inbound": "Allow"},
            {"name": "Private", "enabled": False, "inbound": "Allow"},
            {"name": "Public", "enabled": False, "inbound": "Allow"},
        ]
        res = evaluate_checks(raw, is_admin=True)
        by_id = {r["id"]: r for r in res}
        self.assertEqual(by_id["fw_profiles"]["status"], "bad")
        self.assertEqual(by_id["fw_profiles"]["points"], 0)
        self.assertEqual(by_id["fw_inbound"]["status"], "bad")
        self.assertEqual(compute_score(res)["percent"], 85)

    def test_rdp_without_nla_is_bad(self):
        raw = good_raw()
        raw["rdp"] = 0
        raw["rdpNLA"] = 0
        r = {x["id"]: x for x in evaluate_checks(raw, True)}["net_rdp"]
        self.assertEqual(r["status"], "bad")
        self.assertTrue(r["fix_cmd"])  # one-click fix offered

    def test_tag_style_and_policy_edge_cases(self):
        raw = good_raw()
        raw["passwordPolicy"] = {"minLen": 4, "lockout": 0, "unlockMinutes": 0}
        raw["smartScreen"] = "Off"
        raw["smb1"] = True
        raw["autoLogon"] = {"auto": "1", "hasPassword": True}
        raw["guestDisabled"] = False
        by_id = {r["id"]: r for r in evaluate_checks(raw, True)}
        for cid in ("acc_minlen", "acc_lockout", "acc_guest", "acc_autologon",
                    "net_smartscreen", "net_smb1"):
            self.assertEqual(by_id[cid]["status"], "bad", cid)
            self.assertTrue(by_id[cid]["fix_cmd"], cid)

    def test_hotfix_fallback_for_update_age(self):
        raw = good_raw()
        raw["wuLastInstall"] = None
        raw["wuLastHotfix"] = _days_ago(5)  # recent hotfix → still ok
        r = {x["id"]: x for x in evaluate_checks(raw, True)}["wu_age"]
        self.assertEqual(r["status"], "ok")

    def test_grades(self):
        cases = [(90, "عالی"), (75, "خوب"), (55, "متوسط"), (20, "ضعیف")]
        for pct, grade in cases:
            with self.subTest(pct=pct):
                self.assertEqual(compute_score(
                    [{"points": pct, "weight": 100, "status": "ok"}]
                )["grade"], grade)

    def test_every_check_produces_valid_status(self):
        raw = good_raw()
        raw.pop("defender")
        raw["secureBoot"] = None
        res = evaluate_checks(raw, is_admin=False)
        for r in res:
            self.assertIn(r["status"], ("ok", "warn", "bad", "unknown"))
            self.assertTrue(r["name"])
            self.assertTrue(r["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
