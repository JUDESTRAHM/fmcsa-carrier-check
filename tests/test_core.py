import json
import os
import unittest
from datetime import date

from fmcsa_carrier_check import core
from fmcsa_carrier_check.cli import render

FX = os.path.join(os.path.dirname(__file__), "fixtures")


def load(n):
    with open(os.path.join(FX, n + ".json")) as f:
        return json.load(f)


def fake_fetch(url):
    """Serve recorded responses (J B Hunt, USDOT 80806) by dataset id."""
    for key, ds in core.DATASETS.items():
        if "/" + ds + ".json" in url:
            if key == "census" and "docket1prefix" in url:
                return load("census")
            return load(key)
    raise AssertionError(url)


class ParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(core.parse_number("MC-0135797"), ("mc", "135797"))
        self.assertEqual(core.parse_number("USDOT 80806"), ("dot", "80806"))
        self.assertEqual(core.parse_number("80806"), ("dot", "80806"))
        with self.assertRaises(ValueError):
            core.parse_number("abc")


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 11, 26)

    def test_lookup_dot(self):
        r = core.lookup("dot", "80806", fetch=fake_fetch, today=self.today)
        self.assertEqual(r["legal_name"], "J B HUNT TRANSPORT INC")
        self.assertEqual(r["census"]["power_units"], "25280")
        self.assertTrue(any(a["status"] == "Active" for a in r["authority"]))
        self.assertEqual(r["insurance"]["bipd_on_file"], 3500000)
        self.assertEqual(r["flags"], [])
        self.assertEqual(len(r["insurance"]["policies"]), len({(p["type"], p["class"], p["insurer"], p["max_coverage"], p["effective"]) for p in r["insurance"]["policies"]}))

    def test_lookup_mc(self):
        r = core.lookup("mc", "135797", fetch=fake_fetch, today=self.today)
        self.assertEqual(r["usdot"], "80806")

    def test_not_found(self):
        self.assertIsNone(core.lookup("dot", "1", fetch=lambda u: [], today=self.today))

    def test_flags_inactive_no_insurance_new(self):
        census = {"legal_name": "NEW HAULER LLC", "status_code": "A", "add_date": "20261101", "mcs150_date": "20261101"}
        carriers = [{"docket_number": "MC999999", "op_auth_type": "Motor Carrier of Property (Except Household Goods)",
                     "op_auth_status": "Inactive", "min_cov_amount": "750000", "bipd_file": "0"}]
        r = core.build_report("999", census, carriers, [], [], [], [], self.today)
        ids = {f["id"] for f in r["flags"]}
        self.assertIn("authority-not-active", ids)
        self.assertIn("dot-new", ids)

    def test_flag_no_bipd_and_revocation(self):
        carriers = [{"docket_number": "MC1", "op_auth_type": "Motor Carrier of Property (Except Household Goods)",
                     "op_auth_status": "Active", "min_cov_amount": "750000", "bipd_file": "0"}]
        rev = [{"order1_serve_date": "20260901", "order1_type_desc": "REVOCATION", "order1_effective_date": "20260930"}]
        r = core.build_report("1", {"legal_name": "X"}, carriers, [], [], [], rev, self.today)
        ids = {f["id"] for f in r["flags"]}
        self.assertIn("no-bipd", ids)
        self.assertIn("suspension", ids)

    def test_render(self):
        r = core.lookup("dot", "80806", fetch=fake_fetch, today=self.today)
        text = render(r)
        self.assertIn("J B HUNT TRANSPORT INC", text)
        self.assertIn("carrierwatch.judestrahm.workers.dev", text)


if __name__ == "__main__":
    unittest.main()
