"""The example doubles as an executable paired measurement fixture."""
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/dse"
COMMAND = SKILL / "scripts/dc_compare.py"


class DCCompareTests(unittest.TestCase):
    def setUp(self):
        guide = (SKILL / "references/dc-correlation.md").read_text()
        self.pair = json.loads(re.search(r"```json\n(.*?)\n```", guide, re.S)[1])

    def run_pair(self, reject=False):
        p = subprocess.run([sys.executable, "-I", "-B", str(COMMAND)],
                           input=json.dumps(self.pair), text=True, capture_output=True)
        if reject:
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(p.stdout, "")
            self.assertIn("Uncalibrated", p.stderr)
            self.assertNotIn("Traceback", p.stderr)
            self.assertNotIn("private-id", p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn("private-id", p.stdout)
            return json.loads(p.stdout)

    def test_migration_and_within_side_area(self):
        for cell in self.pair["dc"].values():
            cell["flow"] = "private-id"
        out = self.run_pair()
        self.assertEqual(out["proxy"]["delta_setup_ps"], {"global": 50, "S1": 70, "S2": 10})
        self.assertEqual(out["dc"]["delta_setup_ps"], {"global": 15, "S1": 30, "S2": -10})
        self.assertEqual(out["dc_minus_proxy_ps"], {"global": -35, "S1": -40, "S2": -20})
        self.assertEqual(out["proxy"]["delta_area_pct"], 5)
        self.assertEqual(out["dc"]["delta_area_pct"], 2)
        self.assertNotIn("score", out)
        self.assertNotIn("eligible", out)

    def test_incompatible_rtl_or_constraints(self):
        for side in self.pair.values():
            for c in side.values():
                for key in ("design", "flow"):
                    old = c[key]
                    for bad in ("private-id", "", None):
                        c[key] = bad
                        self.run_pair(reject=True)
                    c[key] = old

    def test_missing_metric_never_becomes_zero(self):
        del self.pair["dc"]["candidate"]["setup_ps"]["S1"]
        del self.pair["proxy"]["base"]["area"]
        out = self.run_pair()
        self.assertEqual(out["unpaired_groups"], ["S1"])
        self.assertNotIn("S1", out["dc_minus_proxy_ps"])
        self.assertIsNone(out["proxy"]["delta_area_pct"])
        self.assertEqual(out["dc"]["delta_area_pct"], 2)

    def test_no_partial_or_invalid_global_pair(self):
        c = self.pair["dc"]["candidate"]
        for invalid in [None, True, "20", float("inf"), float("nan")]:
            c["setup_ps"]["global"] = invalid
            self.run_pair(reject=True)
        del c["setup_ps"]["global"]
        self.run_pair(reject=True)
        del self.pair["dc"]["candidate"]
        self.run_pair(reject=True)

    def test_invalid_area(self):
        for invalid in [0, -2, True, float("nan")]:
            self.pair["proxy"]["base"]["area"] = invalid
            self.run_pair(reject=True)
