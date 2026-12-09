"""公開準備のテスト（T-13）。バージョンの一致と、置き換えスクリプトの動作。"""
import importlib.util
import re
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRelease(unittest.TestCase):
    def test_versions_match(self):
        found = load("bump-version").versions()
        self.assertEqual(len(set(found.values())), 1, found)

    def test_changelog_has_current_version(self):
        version = next(iter(load("bump-version").versions().values()))
        self.assertIn(f"## {version}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_set_owner_replaces_placeholder(self):
        with tempfile.TemporaryDirectory() as t:
            copy = pathlib.Path(t) / "repo"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            script = copy / "scripts" / "set-owner.py"
            self.assertNotEqual(subprocess.run([sys.executable, str(script), "--owner", "bad name!"], capture_output=True).returncode, 0)
            for relative in [".claude-plugin/plugin.json", "LICENSE"]:  # 公開後のリポジトリでは置き換え済みなので、仮の名前に戻して試す
                path = copy / relative
                text = path.read_text(encoding="utf-8")
                text = re.sub(r"github\.com/[\w-]+/scriptify", "github.com/YOUR_NAME/scriptify", text)
                text = re.sub(r'("author": \{\s*"name": )"[^"]*"', r'\1"YOUR_NAME"', text)
                text = re.sub(r"Copyright \(c\) 2026 .*", "Copyright (c) 2026 YOUR_NAME", text)
                path.write_text(text, encoding="utf-8")
            result = subprocess.run([sys.executable, str(script), "--owner", "taro-yamada", "--author", "たろう"],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = (copy / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
            self.assertIn("github.com/taro-yamada/scriptify", manifest)
            self.assertIn('"name": "たろう"', manifest)
            self.assertIn("Copyright (c) 2026 たろう", (copy / "LICENSE").read_text(encoding="utf-8"))
            for relative in [".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "README.md", "LICENSE"]:
                self.assertNotIn("YOUR_NAME", (copy / relative).read_text(encoding="utf-8"), relative)


if __name__ == "__main__":
    unittest.main()
