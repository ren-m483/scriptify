"""v0.4.0 棚卸しの改善のテスト。持ち主・種類・コマンドの数え方・絞り込み・削減の上限・前回比較・骨組みの抽出。"""
import json
import os
import pathlib
import sys
import tempfile
import unittest

from helpers import ROOT, SCAN, run

OUTLINE = ROOT / "skills/auditing-skills-for-scripts/scripts/outline_skill.py"
sys.path.insert(0, str(ROOT / "skills/auditing-skills-for-scripts/scripts"))
import skill_profile  # noqa: E402

PROCEDURE = """---
name: deploy
description: Use when deploying
---
## Steps
1. Build
2. Test
3. Upload
```bash
npm run build
npm test
scp dist/* server:/srv
```
"""
DISCIPLINE = """---
name: careful
description: Use when coding
---
You MUST write tests first. NEVER skip.
No exceptions. This is the Iron Law.
Red Flags: rationalizing is not allowed.
You MUST follow this. NEVER argue.
```python
def example():
    return 1
```
"""


def write_skill(root, name, text, plugin_author=None, manifest_source=None):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    if plugin_author is not None:
        (root / ".claude-plugin").mkdir(exist_ok=True)
        (root / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "pack", "author": {"name": plugin_author}}), encoding="utf-8")
    if manifest_source is not None:
        (root / "manifest.json").write_text(json.dumps({"skills": [{"name": name, "source": manifest_source}]}), encoding="utf-8")
    return folder / "SKILL.md"


class TestProfile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_commands_are_counted_but_example_code_is_not(self):
        commands, examples = skill_profile.command_lines(skill_profile.split_frontmatter(PROCEDURE)[1])
        self.assertEqual(commands, 3)
        self.assertEqual(skill_profile.command_lines(skill_profile.split_frontmatter(DISCIPLINE)[1]), (0, 2))

    def test_skill_types(self):
        self.assertEqual(skill_profile.profile(write_skill(self.base / "a", "deploy", PROCEDURE), "x", self.base)["type"], "手順型")
        careful = skill_profile.profile(write_skill(self.base / "b", "careful", DISCIPLINE), "x", self.base)
        self.assertEqual(careful["type"], "心構え型")
        self.assertEqual(careful["candidate_level"], "Low")

    def test_savings_upper_bound_formula(self):
        self.assertEqual(skill_profile.savings_upper_bound(1000, 3),
                         1000 - skill_profile.NEW_SKILL_TOKENS + 3 * skill_profile.TOKENS_PER_TOOL_CALL)
        self.assertEqual(skill_profile.savings_upper_bound(100, 0), 0)

    def test_owner_from_plugin_author_and_my_names(self):
        path = write_skill(self.base / "plug" / "skills", "deploy", PROCEDURE, plugin_author="Someone Else")
        os.environ["SCRIPTIFY_MY_NAMES"] = "ren-webstep"
        try:
            other = skill_profile.profile(path, "claude-plugin", self.base)
            self.assertEqual((other["owner"], other["editable"]), ("Someone Else", "できない（自分用の版を作る）"))
            self.assertEqual(other["qualified_name"], "pack:deploy")
            os.environ["SCRIPTIFY_MY_NAMES"] = "someone else"
            self.assertEqual(skill_profile.profile(path, "claude-plugin", self.base)["editable"], "できる")
        finally:
            del os.environ["SCRIPTIFY_MY_NAMES"]

    def test_owner_from_sync_manifest(self):
        synced = self.base / "skills" / "synced" / "acct"
        anthropic = skill_profile.profile(write_skill(synced, "deploy", PROCEDURE, manifest_source="anthropic-example"), "claude", self.base)
        self.assertEqual(anthropic["owner"], "Anthropic")
        mine = skill_profile.profile(write_skill(self.base / "skills" / "synced" / "acct2", "mine", PROCEDURE, manifest_source="user"),
                                     "claude", self.base)
        self.assertTrue(mine["owner"].startswith("自作"))
        self.assertTrue(mine["editable"].startswith("できる"))


class TestScanOutput(unittest.TestCase):
    def test_standard_mode_is_capped_and_compare_reports_changes(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            for i in range(14):
                write_skill(base / "skills", f"deploy-{i}", PROCEDURE.replace("deploy", f"deploy-{i}") + "\nmore text " * (40 * i))
            env = dict(os.environ, HOME=str(base / "home"), USERPROFILE=str(base / "home"))
            env.pop("SCRIPTIFY_MODE", None)
            first = run(SCAN, "--root", base / "skills", "--out", base / "rep1", env=env)
            self.assertEqual(first.returncode, 0, first.stderr)
            table = (base / "rep1/inventory.md").read_text(encoding="utf-8")
            self.assertEqual(table.count("\n| ") - 1, 10)
            write_skill(base / "skills", "brand-new", PROCEDURE.replace("deploy", "brand-new"))
            second = run(SCAN, "--root", base / "skills", "--out", base / "rep2", "--compare", base / "rep1/inventory.json", env=env)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("増えたスキル: brand-new", (base / "rep2/inventory.md").read_text(encoding="utf-8"))


class TestOutline(unittest.TestCase):
    def test_outline_shows_skeleton_only(self):
        with tempfile.TemporaryDirectory() as t:
            path = write_skill(pathlib.Path(t), "deploy", PROCEDURE)
            result = run(OUTLINE, path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Steps", result.stdout)
            self.assertIn("1. Build", result.stdout)
            self.assertIn("$ npm run build  （ほか 2 行）", result.stdout)
            self.assertNotIn("scp dist", result.stdout)

    def test_missing_skill_is_explained(self):
        result = run(OUTLINE, "no-such-skill", "--inventory", "/nonexistent.json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("qualified_name", result.stderr)


class TestMeasureSeveral(unittest.TestCase):
    def test_old_files_are_summed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            for name in ("a", "b"):
                (base / f"{name}.md").write_text(f"---\nname: {name}\ndescription: {'x' * 40}\n---\n" + "y" * 400, encoding="utf-8")
            (base / "new.md").write_text("---\nname: n\ndescription: " + "x" * 40 + "\n---\nz\n", encoding="utf-8")
            result = run(ROOT / "skills/building-layered-scripts/scripts/measure_tokens.py",
                         "--old", base / "a.md", base / "b.md", "--new", base / "new.md", "--json")
            report = json.loads(result.stdout)
            self.assertEqual(report["description_old"], 20)
            self.assertGreaterEqual(report["body_old"], 200)
            self.assertIn("b.md", report["old"])


if __name__ == "__main__":
    unittest.main()
