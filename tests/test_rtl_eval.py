"""Public evaluator checks. Set RTL_EVAL_E2E=1 to run actual ORFS and simulation."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents/skills/dse/scripts/rtl_eval"
sys.path.insert(0, str(SCRIPTS))
from cli import summary
from metrics import reports, score, wave


class MetricsTests(unittest.TestCase):
    def test_signed_weights_and_hard_gates(self):
        base = {"area_um2": 10, "throughput": 5, "setup_ns": 0, "hold_ns": 0}
        new = dict(base, area_um2=20, throughput=10, hold_ns=-0.01)
        points, failed = score(new, base, {"throughput": 3, "area_um2": -1},
                               {"area_um2": {"max_ratio": 1.5}, "throughput": {"min": 5}})
        self.assertAlmostEqual(points, 100 * math.sqrt(2))
        self.assertEqual(failed, ["hold_ns", "area_um2.max_ratio"])
        for invalid in (0, float("nan"), -1, True):
            with self.assertRaises(ValueError):
                score(dict(base, throughput=invalid), base, {"throughput": 1}, {})

    def test_testbench_must_report_once_and_pass(self):
        ok = 'RTL_EVAL {"pass":true,"cycles":8,"completed":2,"workload":"abc"}\n'
        self.assertEqual(summary(ok)["cycles"], 8)
        for log in ["", "ERROR: bad result\n" + ok, ok + ok, ok.replace("true", "false"), ok.replace(":2", ":0")]:
            with self.assertRaises(ValueError):
                summary(log)

    def test_sta_units_and_fail_closed(self):
        stats = "Chip area for module 'dut': 12.5"
        sta = """ time 1ps
EVAL_PERIOD 2000
worst slack max 100
worst slack min 20
tns max 0
tns min 0
vcd   315
unannotated   0
Power (Watts)
Total  0.001 0.002 0.0001 0.0031 100%
"""
        result, pins = reports(stats, sta, 2000)
        self.assertAlmostEqual(result["period_ns"], 1.9)
        self.assertAlmostEqual(result["power_mw"], 3.1)
        self.assertEqual(pins["annotated"], 315)
        for change in [sta.replace("315", "0"), sta.replace("unannotated   0", "unannotated   1"),
                       sta.replace("2000", "2500"), sta.replace("Watts", "mW"),
                       sta + "Error: broken", sta + "Warning 1234: missing clock"]:
            with self.assertRaises(ValueError):
                reports(stats, change, 2000)
        note = "Warning 1212: /lib/asap7sc7p5t_SIMPLE_RVT_TT.lib.gz line 10, timing group from output port."
        with self.assertRaises(ValueError):
            reports(stats, sta + note, 2000)
        self.assertEqual(reports(stats, sta + note, 2000, "asap7")[1]["library_notes"], 1)

    def test_vcd_clock_window_and_missing_inputs(self):
        vcd = """$timescale 1ps $end
$scope module tb $end
$scope module dut $end
$var wire 1 ! clk $end
$var wire 1 # req $end
$upscope $end
$upscope $end
$enddefinitions $end
#10
0!
1#
#15
1!
#20
0!
#25
1!
#30
0!
"""
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "test.vcd"
            def run(text):
                f.write_text(text)
                return wave(f, "tb/dut", "clk", {"clk", "req"}, 2, 10)
            self.assertNotEqual(run(vcd)["input_sha256"], run(vcd.replace("1#", "0#"))["input_sha256"])
            for wrong in [vcd.replace("#30", "#31"), vcd.replace("1#", "x#"),
                          vcd.replace("#25", "#27"), vcd.replace("req", "unused")]:
                with self.assertRaises(ValueError):
                    run(wrong)


@unittest.skipUnless(os.environ.get("RTL_EVAL_E2E") == "1", "requires configured ORFS environment")
class ORFSTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def measure(self, config, rtl, label, baseline=None, expected=0):
        out = self.work / label
        cmd = [str(ROOT / "rtl-eval"), str(config), "--rtl", str(rtl), "--out", str(out)]
        cmd.extend(["--baseline", str(baseline)] if baseline else ["--reference"])
        run = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        return json.loads((out / "measure.json").read_text())

    def test_both_workloads_and_isolation(self):
        for name in ("mac", "arbiter"):
            project = ROOT / "examples/rtl-eval" / name
            config = project / "eval.json"
            ref = self.measure(config, project / "rtl", name)
            copy = shutil.copytree(project / "rtl", self.work / (name + "-copy"))
            result = self.measure(config, copy, name + "-repeat", self.work / name / "measure.json")
            self.assertTrue(result["eligible"])
            self.assertEqual(ref["contract"], result["contract"])
            self.assertEqual(ref["metrics"], result["metrics"])
            self.assertEqual(result["activity"]["unannotated"], 0)
            self.assertEqual(result["score"], 100)
            self.assertEqual(result["gate_test"], result["rtl_test"])
            self.assertIn("lint-final", [r["step"] for r in result["commands"]])
        mismatch = self.measure(config, copy, "mismatch", self.work / "mac/measure.json", 1)
        self.assertFalse(mismatch["eligible"])
        self.assertIn("incompatible", mismatch["error"])
        self.assertNotIn("synth", [r["step"] for r in mismatch["commands"]])

    def test_faulty_rtl_rejected_before_synthesis(self):
        project = ROOT / "examples/rtl-eval/mac"
        copy = shutil.copytree(project / "rtl", self.work / "bad")
        source = copy / "mac.sv"
        source.write_text(source.read_text().replace("a * b + c", "a * b - c"))
        result = self.measure(project / "eval.json", copy, "failed", expected=1)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["commands"][-1]["step"], "rtl")
        self.assertNotIn("score", result)

    def test_asap7_time_base(self):
        project = ROOT / "examples/rtl-eval/mac"
        ref = self.measure(project / "asap7.json", project / "rtl", "asap7")
        self.assertEqual(ref["platform"], "asap7")
        self.assertAlmostEqual(ref["metrics"]["period_ns"] + ref["metrics"]["setup_ns"], 1.8)
        self.assertTrue(all("RVT_TT" in lib for lib in ref["liberty"]))


if __name__ == "__main__":
    unittest.main()
