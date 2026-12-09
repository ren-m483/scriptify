"""v0.3.0 改善5（同名スキル・試し実行・削減量の測定）のテスト。U-9〜U-11"""
import json
import os
import pathlib
import tempfile
import unittest

from helpers import ROOT, SCAN, run, scaffold
from test_phase_c import make_skill, transcript_line

MEASURE = ROOT / "skills/building-layered-scripts/scripts/measure_tokens.py"


class TestQualifiedUsage(unittest.TestCase):  # U-9
    def test_personal_and_plugin_skills_are_counted_separately(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            skills = base / "skills"
            make_skill(skills / "personal", "mail", "1. run")
            plugin = skills / "plugin-cache" / "toolkit"
            (plugin / ".claude-plugin").mkdir(parents=True)
            (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "toolkit"}), encoding="utf-8")
            make_skill(plugin / "skills", "mail", "1. run")
            home = base / "home"
            log_dir = home / ".claude" / "projects" / "p"
            log_dir.mkdir(parents=True)
            lines = [transcript_line("mail", 1), transcript_line("mail", 2), transcript_line("toolkit:mail", 1), transcript_line("ghost", 1)]
            (log_dir / "s.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
            result = run(SCAN, "--root", skills, "--out", base / "rep", "--usage-days", "30", "--mode", "deep", env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = {d["qualified_name"]: d for d in json.loads((base / "rep/inventory.json").read_text(encoding="utf-8"))}
            self.assertEqual(data["mail"]["usage_count"], 2)
            self.assertEqual(data["toolkit:mail"]["usage_count"], 1)
            table = (base / "rep/inventory.md").read_text(encoding="utf-8")
            self.assertIn("一致するスキルがなかった名前: 1 件", table)
            self.assertIn("toolkit:mail", table)


class TestDryRunSkipsOtherOs(unittest.TestCase):  # U-10
    def test_dry_run_reaches_the_last_step(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "build_mail,draft_outlook:os,check_notify")
            result = run(out / "run_all.py", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("03_check_notify", result.stdout)

    def test_real_run_still_stops_on_unsupported_os(self):
        import platform
        if platform.system() in ("Windows", "Darwin"):
            self.skipTest("対応OSでは実際に実行されるため")
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "build_mail,draft_outlook:os,check_notify")
            self.assertEqual(run(out / "run_all.py").returncode, 2)


class TestMeasureTokens(unittest.TestCase):  # U-11
    def test_difference_and_monthly_estimate(self):
        with tempfile.TemporaryDirectory() as t:
            folder = pathlib.Path(t)
            (folder / "SKILL.old.md").write_text("---\nname: x\ndescription: 長い説明です\n---\n" + "手順を読む。" * 400, encoding="utf-8")
            (folder / "SKILL.md").write_text("---\nname: x\ndescription: 短い\n---\npython3 run_all.py を実行する。\n", encoding="utf-8")
            result = run(MEASURE, folder, "--uses-per-month", "20")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("使用時", result.stdout)
            self.assertIn("月あたり", result.stdout)
            report = json.loads(run(MEASURE, folder, "--uses-per-month", "20", "--json").stdout)
            self.assertGreater(report["body_saved"], 0)
            self.assertEqual(report["monthly_saved"], report["body_saved"] * 20)

    def test_missing_old_file_is_explained(self):
        with tempfile.TemporaryDirectory() as t:
            (pathlib.Path(t) / "SKILL.md").write_text("---\nname: x\n---\nbody\n", encoding="utf-8")
            result = run(MEASURE, t)
            self.assertEqual(result.returncode, 2)
            self.assertIn("SKILL.old.md", result.stderr)


if __name__ == "__main__":
    unittest.main()
