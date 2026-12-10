"""改善5（棚卸しの精度）と改善6（定期実行）のテスト。T-9〜T-12"""
import datetime
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import SCAN, run, scaffold


def make_skill(root, name, body):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: test skill {name}\n---\n{body}\n", encoding="utf-8")


def transcript_line(skill, days_ago):
    stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days_ago)).isoformat()
    message = {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": skill}}]}
    return json.dumps({"type": "assistant", "timestamp": stamp, "message": message})


class TestInventory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)
        self.skills = self.base / "skills"
        self.home = self.base / "home"
        self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        self.env.pop("SCRIPTIFY_MODE", None)

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self, *args):
        result = run(SCAN, "--root", self.skills, "--out", self.base / "rep", *args, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.base / "rep/inventory.json").read_text(encoding="utf-8"))
        table = (self.base / "rep/inventory.md").read_text(encoding="utf-8")
        return {d["name"]: d for d in data}, table

    def test_words_inside_other_words_are_not_counted(self):  # T-9
        make_skill(self.skills, "checklist-only", "Use the checklist. Read the playlist.")
        data, _ = self.scan()
        self.assertEqual(data["checklist-only"]["deterministic_terms"], 0)

    def test_tokens_are_split(self):
        make_skill(self.skills, "split", "本文 " * 200)
        data, table = self.scan()
        self.assertLess(data["split"]["description_tokens"], data["split"]["body_tokens"])
        self.assertIn("常に読み込まれる量", table)  # v0.4.0 から「常時」は表の上の集計に出す

    def test_usage_is_counted_from_transcripts(self):  # T-10
        make_skill(self.skills, "used", "1. run\n2. copy")
        make_skill(self.skills, "unused", "1. run")
        log_dir = self.home / ".claude" / "projects" / "demo"
        log_dir.mkdir(parents=True)
        lines = [transcript_line("used", 1), transcript_line("plugin:used", 2), transcript_line("used", 90), '{"type":"user"}']
        (log_dir / "session.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        data, table = self.scan("--usage-days", "30")
        # v0.3.0 から "plugin:used" は個人スキル "used" と区別する（J-6）。30日以内の "used" は1回
        self.assertEqual(data["used"]["usage_count"], 1)
        self.assertEqual(data["unused"]["usage_count"], 0)
        self.assertNotIn("Skill", table.replace("Skills", ""))  # 会話の中身は出さない

    def test_usage_unknown_without_transcripts(self):  # T-10
        make_skill(self.skills, "lonely", "1. run")
        data, table = self.scan("--usage-days", "30", "--mode", "deep")
        self.assertIsNone(data["lonely"]["usage_count"])
        self.assertIn("不明", table)

    def test_modes_change_the_number_of_rows(self):  # T-11
        for i in range(7):
            make_skill(self.skills, f"skill-{i}", "\n".join(f"{n}. run and copy and convert" for n in range(1, 2 + i)))
        rows = {mode: self.scan("--mode", mode)[1].count("\n| ") - 1 for mode in ("quick", "standard", "deep")}
        self.assertEqual(rows["quick"], 5)
        self.assertEqual(rows["deep"], 7)
        self.assertLessEqual(rows["standard"], 7)

    def test_empty_standard_table_explains_why(self):  # T-11
        make_skill(self.skills, "low", "just text")
        _, table = self.scan("--mode", "standard")
        self.assertIn("--mode deep", table)

    def test_mode_from_environment(self):  # T-11
        for i in range(7):
            make_skill(self.skills, f"skill-{i}", "1. run")
        self.env["SCRIPTIFY_MODE"] = "quick"
        _, table = self.scan()
        self.assertIn("モード: quick", table)


class TestScheduler(unittest.TestCase):  # T-12
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool", name="demo-tool")
        settings_path = self.out / "config/settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        settings.update(run_at_hhmm="07:45", run_on_weekdays=[1, 3, 7])
        settings_path.write_text(json.dumps(settings), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_mac_dry_run_uses_settings_and_current_paths(self):
        result = run(self.out / "scheduler/register_mac.py", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("com.user.demo-tool", result.stdout)
        self.assertIn(sys.executable, result.stdout)
        self.assertIn(str(self.out.resolve() / "run_all.py"), result.stdout)  # Windows の短い名前（RUNNER~1）を正式な名前にそろえる
        self.assertIn("<integer>7</integer>", result.stdout)   # Hour
        self.assertIn("<integer>45</integer>", result.stdout)  # Minute
        self.assertIn("<integer>0</integer>", result.stdout)   # 日曜は launchd では 0
        self.assertNotIn("--execute", result.stdout)
        self.assertIn("--execute", run(self.out / "scheduler/register_mac.py", "--dry-run", "--execute").stdout)

    def test_register_mac_rejects_bad_time(self):
        settings_path = self.out / "config/settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        settings["run_at_hhmm"] = "25:99"
        settings_path.write_text(json.dumps(settings), encoding="utf-8")
        result = run(self.out / "scheduler/register_mac.py", "--dry-run")
        self.assertEqual(result.returncode, 2)
        self.assertIn("run_at_hhmm", result.stderr)

    def test_no_static_plist_and_unregister_exists(self):
        self.assertFalse(list((self.out / "scheduler").glob("*.plist")))
        self.assertTrue((self.out / "scheduler/unregister_win.ps1").exists())

    @unittest.skipUnless(platform.system() == "Windows" and shutil.which("powershell"), "Windows PowerShell 5.1 が必要")
    def test_register_win_dry_run(self):
        script = self.out / "scheduler/register_win.ps1"
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-DryRun"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("07:45", result.stdout)
        self.assertIn("Monday", result.stdout)
        self.assertNotIn("WindowsApps", result.stdout)


if __name__ == "__main__":
    unittest.main()
