"""Exercise the same CLI that a Codex parent uses, without any network or agents."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "dse"
SCRIPT = SKILL / "scripts" / "exchange.py"


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / "run"

    def command(self, action, *args, error=None):
        result = subprocess.run([sys.executable, str(SCRIPT), action, str(self.run_dir),
                                 *map(str, args)], capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def packet(self, name, end, start=0, success=True, keep=None):
        agent_dir = self.run_dir / "arms" / name
        dest = agent_dir / "out" / str(end)
        dest.mkdir()
        peers = json.loads((self.run_dir / "run.json").read_text())["agents"]
        trials = [{"round": i, "parent": i-1 if i > 1 else "base", "change": f"try {i}",
                   "check": f"test {i}", "pass": success} for i in range(start+1, end+1)]
        pick = keep or (end if success else None)
        data = {"trials": trials, "pick": pick,
                "feedback": {a: "Compared on baseline" for a in peers if a != name and start}}
        (dest / "result.json").write_text(json.dumps(data))
        (dest / "share.md").write_text(f"{name} after {end}")
        if pick:
            (dest / "candidate.txt").write_text(f"{name} candidate {pick}")
        return dest

    def test_two_way_lock_then_final_seal(self):
        self.assertEqual(self.command("init")["stages"], [1, 2])
        a = self.packet("a", 1)
        self.command("lock", 1, "a")
        (a / "share.md").write_text("later edit")
        self.command("lock", 1, "a", error="already locked")
        self.command("release", 1, error="waiting for")
        self.assertFalse((self.run_dir / "released/1").exists())
        self.assertEqual(self.command("status")["waiting_for"], ["b"])
        self.packet("b", 1)
        self.command("lock", 1, "b")
        self.command("release", 1)
        handoff = self.run_dir / "released/1"
        self.assertEqual((handoff / "a/share.md").read_text(), "a after 1")
        self.assertEqual((handoff / "b/candidate.txt").read_text(), "b candidate 1")
        for agent in ("a", "b"):
            self.packet(agent, 2, 1)
            self.command("lock", 2, agent)
        self.assertTrue(self.command("release", 2)["final"])
        self.assertEqual([p.name for p in (self.run_dir / "released/2").iterdir()], ["receipt.json"])
        self.assertTrue(self.command("status")["sealed"])
        self.command("release", 2, error="already sealed")

    def test_twelve_rounds_and_history(self):
        stages = self.command("init", "--rounds", 12, "--every", 3)["stages"]
        self.assertEqual(stages, [3, 6, 9, 12])
        for n in stages:
            for agent in ("a", "b"):
                self.packet(agent, n, n-3, success=n != 12, keep=9 if n == 12 else None)
                self.command("lock", n, agent)
            self.command("release", n)
        self.assertEqual(self.command("status")["picks"], {"a": 9, "b": 9})

    def test_three_agents_partial_last_stage_and_no_passing_version(self):
        config = self.command("init", "--agents", "a", "b", "c", "--rounds", 5, "--every", 2)
        self.assertEqual(config["stages"], [2, 4, 5])
        for start, end in [(0, 2), (2, 4), (4, 5)]:
            for agent in config["agents"]:
                self.packet(agent, end, start, success=agent != "c")
                self.command("lock", end, agent)
            self.command("release", end)
        self.assertIsNone(self.command("status")["picks"]["c"])

    def test_invalid_init(self):
        self.command("init", "--agents", "a", "a", error="distinct")
        self.command("init", "--agents", "a", "../b", error="invalid agent")
        self.command("init", "--every", 0, error="every")
        self.command("init")
        self.command("init", error="exists")
        self.command("lock", 1, "x", error="unknown agent")
        self.command("release", 2, error="next stage is 1")

    def test_disallow_private_files_and_symlinks(self):
        self.command("init")
        p = self.packet("a", 1)
        (p / ".env").write_text("private")
        self.command("lock", 1, "a", error="allowed")
        (p / ".env").unlink()
        (p / "evidence.txt").symlink_to(self.run_dir / "run.json")
        self.command("lock", 1, "a", error="regular file")

    def test_no_missing_rounds_and_no_failed_picks(self):
        self.command("init")
        p = self.packet("a", 1)
        f = p / "result.json"
        data = json.loads(f.read_text())
        for key, value, error in [("round", 2, "expected round"), ("pass", False, "passing round"),
                                  ("parent", 1, "invalid parent"), ("pass", "false", "pass boolean")]:
            trial = {**data["trials"][0], key: value}
            f.write_text(json.dumps({**data, "trials": [trial]}))
            self.command("lock", 1, "a", error=error)
        f.write_text(json.dumps({**data, "trials": []}))
        self.command("lock", 1, "a", error="number of trials")

    def test_require_feedback_and_exact_historical_recommendation(self):
        self.command("init")
        for name in ("a", "b"):
            self.packet(name, 1)
            self.command("lock", 1, name)
        self.command("release", 1)
        p = self.packet("a", 2, 1, keep=1)
        data = json.loads((p / "result.json").read_text())
        (p / "result.json").write_text(json.dumps({**data, "feedback": {}}))
        self.command("lock", 2, "a", error="feedback")
        (p / "result.json").write_text(json.dumps(data))
        (p / "candidate.txt").write_text("other version")
        self.command("lock", 2, "a", error="previous pick changed")

    def test_dc_ledger_is_not_a_handoff(self):
        self.command("init")
        private = self.run_dir.parent / "dc-feedback.md"
        private.write_text("private feedback sentinel")
        a = self.packet("a", 1)
        leaked = a / private.name
        leaked.write_bytes(private.read_bytes())
        self.command("lock", 1, "a", error="allowed")
        leaked.unlink()
        self.packet("b", 1)
        for agent in ("a", "b"):
            self.command("lock", 1, agent)
        self.command("release", 1)
        for path in self.run_dir.rglob("*"):
            if path.is_file():
                self.assertNotIn(private.read_bytes(), path.read_bytes())

    def test_detect_altered_lock(self):
        self.command("init")
        self.packet("a", 1)
        self.command("lock", 1, "a")
        (self.run_dir / "locks/1-a/share.md").write_text("edited")
        self.command("status", error="changed lock")

    def test_detect_altered_release(self):
        self.command("init")
        for name in ("a", "b"):
            self.packet(name, 1)
            self.command("lock", 1, name)
        self.command("release", 1)
        (self.run_dir / "released/1/b/share.md").write_text("edited")
        self.command("status", error="changed handoff")


if __name__ == "__main__":
    unittest.main()
