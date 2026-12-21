"""Offline packaging and delivery checks. Model responses are judged separately."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILL = ROOT / ".agents" / "skills" / "dse"
SUITE = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
RUBRICS = json.loads((HERE / "rubrics.json").read_text(encoding="utf-8"))
GROUPS = {'B': 8}
MULTI = {'B04'}


class GuardTests(unittest.TestCase):
    def test_standalone_package(self):
        entry = (SKILL / "SKILL.md").read_text()
        self.assertIn("name: " + SKILL.name, entry.split("---")[1])
        self.assertIn("references/dc-correlation.md", entry)
        for guide in SKILL.rglob("*.md"):
            doc = guide.read_text()
            self.assertEqual(doc.count("```") % 2, 0, guide)
            for target in re.findall(r"\]\(([^)]+)\)", doc):
                if "://" not in target:
                    path = (guide.parent / target.split("#")[0]).resolve()
                    self.assertTrue(path.is_relative_to(SKILL) and path.is_file(), target)
        for guide in (SKILL / "references").glob("*.md"):
            self.assertIn("references/" + guide.name, entry)

    def test_case_coverage(self):
        cases = SUITE["tests"]
        expected = {f"{g}{i:02}" for g, n in GROUPS.items() for i in range(1, n + 1)}
        self.assertEqual(set(cases), expected)
        self.assertEqual(set(RUBRICS), expected)
        self.assertEqual({k for k, v in cases.items() if v["follow_ups"]}, MULTI)
        self.assertIn("$" + SKILL.name, SUITE["common_prefix"])
        for key, r in RUBRICS.items():
            self.assertTrue(r["pass_all"] and all(r["pass_all"]), key)
            self.assertEqual(set(cases[key]), {"prompt", "input", "follow_ups"})
            self.assertEqual(len(cases[key]["follow_ups"]), int(key in MULTI))

    def send(self, *args, success=True):
        result = subprocess.run([sys.executable, "-I", "-B", HERE / "behavior.py", *args],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        if not success:
            self.assertFalse(result.stdout)
        return result

    def test_only_first_turn_reaches_model(self):
        for key, t in SUITE["tests"].items():
            expected = "\n\n".join((SUITE["common_prefix"], t["prompt"], t["input"]))
            self.assertEqual(self.send(key).stdout.decode(), expected, key)

    def test_follow_up_requires_archived_answer(self):
        for key in MULTI:
            with tempfile.TemporaryDirectory() as temp:
                src = Path(temp) / "reply"
                archive = Path(temp) / "sealed"
                args = [key, "--follow", src, archive]
                self.send(*args, success=False)
                src.write_bytes(b"  \n")
                self.send(*args, success=False)
                original = "首答  \n\n".encode()
                src.write_bytes(original)
                turn = self.send(*args)
                self.assertEqual(archive.read_bytes(), original)
                self.assertIn(hashlib.sha256(original).hexdigest().encode(), turn.stderr)
                self.assertEqual(turn.stdout.decode(), SUITE["tests"][key]["follow_ups"][0])
                src.write_bytes(b"changed")
                self.send(*args, success=False)
                self.assertEqual(archive.read_bytes(), original)

    def test_dc_path_is_local_and_precedes_branch_launch(self):
        entry = (SKILL / "SKILL.md").read_text()
        trigger = entry.split("## 2.")[0]
        for rule in ("本地", "DC", "自动启用", "更正", "无反馈", "references/dc-correlation.md"):
            self.assertIn(rule, trigger)
        guide = (SKILL / "references/dc-correlation.md").read_text()
        self.assertNotIn("rtl-orfs", entry + guide)
        for rule in ("所有分支锁定后", "先追加", "实测减预测", "未校准", "不重复计样本"):
            self.assertIn(rule, guide)
        self.assertTrue((SKILL / "scripts/dc_compare.py").is_file())
