"""npx で使う scriptify-skills（cli/scriptify-skills.mjs）のテスト。Node.js がない環境では飛ばす。"""
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from helpers import ROOT, utf8_env

CLI = ROOT / "cli" / "scriptify-skills.mjs"
SKILLS = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))


@unittest.skipUnless(shutil.which("node"), "Node.js がない環境では実行しない")
class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, cwd=None):
        env = utf8_env(dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)))
        return subprocess.run(["node", str(CLI), *map(str, args)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, cwd=cwd)

    def test_install_both_targets_with_license_and_marker(self):
        result = self.cli("install")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for place in (".claude/skills", ".agents/skills"):
            for name in SKILLS:
                folder = self.home / place / name
                self.assertTrue((folder / "SKILL.md").exists(), folder)
                self.assertTrue((folder / "LICENSE").exists())
                marker = json.loads((folder / ".scriptify-installed").read_text(encoding="utf-8"))
                self.assertEqual(marker["version"], json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"])
                self.assertFalse(list(folder.rglob("__pycache__")))

    def test_dry_run_and_project_scope(self):
        self.assertEqual(self.cli("install", "--dry-run").returncode, 0)
        self.assertFalse((self.home / ".claude").exists())
        project = self.home / "project"
        project.mkdir()
        result = self.cli("install", "--project", "--target", "codex", "--skills", "auditing-skills-for-scripts", cwd=project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((project / ".agents/skills/auditing-skills-for-scripts/SKILL.md").exists())
        self.assertFalse((project / ".agents/skills/building-layered-scripts").exists())

    def test_does_not_overwrite_someone_elses_skill(self):
        mine = self.home / ".claude/skills/finding-repeated-requests"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("my own skill\n", encoding="utf-8")
        result = self.cli("install", "--target", "claude")
        self.assertEqual(result.returncode, 1)
        self.assertIn("上書きしません", result.stdout)
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "my own skill\n")
        self.assertEqual(self.cli("install", "--target", "claude", "--force").returncode, 0)
        self.assertNotEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "my own skill\n")

    def test_uninstall_needs_yes_and_keeps_other_skills(self):
        self.cli("install", "--target", "claude")
        other = self.home / ".claude/skills/other-skill"
        other.mkdir()
        (other / "SKILL.md").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.cli("uninstall", "--target", "claude").returncode, 1)
        self.assertTrue((self.home / ".claude/skills/auditing-skills-for-scripts").exists())
        self.assertEqual(self.cli("uninstall", "--target", "claude", "--yes").returncode, 0)
        self.assertFalse((self.home / ".claude/skills/auditing-skills-for-scripts").exists())
        self.assertTrue(other.exists())

    def test_zip_has_skill_folder_at_top(self):
        out = self.home / "zips"
        result = self.cli("zip", "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.stem for p in out.glob("*.zip")), SKILLS)
        for name in SKILLS:
            with zipfile.ZipFile(out / f"{name}.zip") as zf:
                self.assertIsNone(zf.testzip())
                names = zf.namelist()
                self.assertIn(f"{name}/SKILL.md", names)
                self.assertIn(f"{name}/LICENSE", names)
                self.assertTrue(all(n.startswith(f"{name}/") for n in names))
                original = (ROOT / "skills" / name / "SKILL.md").read_bytes()
                self.assertEqual(zf.read(f"{name}/SKILL.md"), original)

    def test_errors_are_explained(self):
        for args, word in ((["install", "--target", "vim"],  "--target"), (["install", "--skills", "nope"], "見つからないスキル"),
                           (["frobnicate"], "分からないコマンド"), (["install", "--bogus"], "分からないオプション")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(word, result.stderr)

    def test_npm_package_contains_what_is_needed(self):
        if not shutil.which("npm"):
            self.skipTest("npm がない")
        result = subprocess.run("npm pack --dry-run --json", cwd=ROOT, capture_output=True, text=True, shell=True,
                                encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        files = {f["path"] for f in json.loads(result.stdout)[0]["files"]}
        self.assertIn("cli/scriptify-skills.mjs", files)
        self.assertIn("skills/auditing-skills-for-scripts/SKILL.md", files)
        self.assertFalse(any(p.startswith(("tests/", "examples/", "bin/")) for p in files))
        self.assertFalse(any("__pycache__" in p for p in files))


if __name__ == "__main__":
    unittest.main()
