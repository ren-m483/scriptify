"""リポジトリのコマンドが、日本語を表示できない環境（英語版Windowsの cp1252 など）でも止まらないことのテスト。"""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT, SCAN, SCAFFOLD, CHECK

MEASURE = ROOT / "skills/building-layered-scripts/scripts/measure_tokens.py"


def run_cp1252(*args):
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    env.pop("PYTHONUTF8", None)
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, env=env)


class TestCommandsOnEnglishWindows(unittest.TestCase):
    def test_commands_do_not_crash(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            (base / "skills" / "s").mkdir(parents=True)
            (base / "skills" / "s" / "SKILL.md").write_text("---\nname: s\ndescription: 日本語\n---\n1. 実行\n", encoding="utf-8")
            (base / "skills" / "s" / "SKILL.old.md").write_text("---\nname: s\ndescription: 日本語\n---\n手順\n", encoding="utf-8")
            commands = [
                (SCAN, "--root", base / "skills", "--out", base / "rep"),
                (SCAFFOLD, "--name", "demo", "--steps", "build_mail,check_notify", "--out", base / "tool"),
                (CHECK, base / "tool"),
                (MEASURE, base / "skills" / "s"),
                (ROOT / "scripts" / "set-owner.py", "--owner", "someone", "--dry-run"),
                (ROOT / "scripts" / "bump-version.py", "9.9.9", "--dry-run"),
            ]
            for command in commands:
                with self.subTest(command=command[0].name):
                    result = run_cp1252(*command)
                    self.assertNotIn(b"UnicodeEncodeError", result.stderr, result.stderr.decode("cp1252", errors="replace"))


if __name__ == "__main__":
    unittest.main()
