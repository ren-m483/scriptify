"""v0.4.0 他の人のスキルを自分用に作り直す流れのテスト。"""
import json
import pathlib
import tempfile
import unittest
import zipfile

from helpers import ROOT, run

FORK = ROOT / "skills/adopting-third-party-skills/scripts/fork_skill.py"
CHECK = ROOT / "skills/adopting-third-party-skills/scripts/check_upstream.py"
SKILL = "---\nname: git-tools\ndescription: Use when using git\n---\n1. run git status\n"


def make_original(base, license_text="MIT License\n\nPermission is hereby granted..."):
    plugin = base / "plugin"
    skill = plugin / "skills" / "git-tools"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(SKILL, encoding="utf-8")
    (skill / "scripts").mkdir()
    (skill / "scripts" / "helper.sh").write_text("echo hi\n", encoding="utf-8")
    if license_text is not None:
        (plugin / "LICENSE").write_text(license_text, encoding="utf-8")
    return skill


class TestFork(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)
        self.dest = self.base / "mine"

    def tearDown(self):
        self.tmp.cleanup()

    def test_fork_copies_renames_and_records(self):
        original = make_original(self.base)
        result = run(FORK, original, "--name", "my-git-tools", "--dest", self.dest)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        fork = self.dest / "my-git-tools"
        self.assertIn("name: my-git-tools", (fork / "SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue((fork / "scripts" / "helper.sh").exists())
        self.assertTrue((fork / "LICENSE").exists())
        self.assertIn("git-tools", (fork / "ATTRIBUTION.md").read_text(encoding="utf-8"))
        record = json.loads((fork / "UPSTREAM.json").read_text(encoding="utf-8"))
        self.assertIn("SKILL.md", record["files"])
        with zipfile.ZipFile(self.dest / "my-git-tools.zip") as zf:
            self.assertIn("my-git-tools/SKILL.md", zf.namelist())

    def test_restrictive_or_missing_license_stops(self):
        for text in ("Proprietary. All rights reserved.", None):
            with self.subTest(license=text):
                base = self.base / ("p" if text else "none")
                original = make_original(base, text)
                result = run(FORK, original, "--name", "my-copy", "--dest", base / "mine")
                self.assertEqual(result.returncode, 1)
                self.assertIn("--license-checked", result.stdout)
                self.assertFalse((base / "mine" / "my-copy").exists())
                self.assertEqual(run(FORK, original, "--name", "my-copy", "--dest", base / "mine", "--license-checked").returncode, 0)

    def test_bad_name_and_existing_destination(self):
        original = make_original(self.base)
        self.assertEqual(run(FORK, original, "--name", "My Copy", "--dest", self.dest).returncode, 2)
        run(FORK, original, "--name", "my-git-tools", "--dest", self.dest)
        again = run(FORK, original, "--name", "my-git-tools", "--dest", self.dest)
        self.assertEqual(again.returncode, 2)
        self.assertIn("すでにあります", again.stderr)


class TestCheckUpstream(unittest.TestCase):
    def test_detects_changes_and_update_resets(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            original = make_original(base)
            run(FORK, original, "--name", "my-git-tools", "--dest", base / "mine")
            fork = base / "mine" / "my-git-tools"
            self.assertEqual(run(CHECK, fork).returncode, 0)
            (original / "SKILL.md").write_text(SKILL + "2. run git log\n", encoding="utf-8")
            (original / "references.md").write_text("new\n", encoding="utf-8")
            changed = run(CHECK, fork, "--diff")
            self.assertEqual(changed.returncode, 1)
            self.assertIn("変わったファイル: SKILL.md", changed.stdout)
            self.assertIn("増えたファイル: references.md", changed.stdout)
            self.assertIn("+2. run git log", changed.stdout)
            self.assertEqual(run(CHECK, fork, "--update").returncode, 0)
            self.assertEqual(run(CHECK, fork).returncode, 0)

    def test_missing_upstream_is_an_error(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            original = make_original(base)
            run(FORK, original, "--name", "my-git-tools", "--dest", base / "mine")
            (original / "SKILL.md").unlink()
            result = run(CHECK, base / "mine" / "my-git-tools")
            self.assertEqual(result.returncode, 2)
            self.assertIn("見つかりません", result.stderr)


if __name__ == "__main__":
    unittest.main()
