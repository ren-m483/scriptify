"""v0.3.0 改善1（子プロセスの文字コード）のテスト。U-1〜U-3"""
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import scaffold

UNENCODABLE_PART = '''#!/usr/bin/env python3
"""L1 02_say_emoji: テスト用。cp932 で表示できない文字を出す。

入力: なし
出力: なし
終了コード: 0=成功
使い方: python3 02_say_emoji.py [--dry-run]
"""
import argparse

import common

STEP = "02_say_emoji"


def main(args: argparse.Namespace) -> int:
    print("絵文字😀を表示します")
    common.write_json("work/02_say_emoji.json", {"step": STEP})
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__))
'''


def run_as_japanese_windows(script, *args):
    """親プロセスの出力を cp932 にして、日本語Windowsで定期実行・パイプ経由で動く状態を再現する。"""
    env = dict(os.environ, PYTHONIOENCODING="cp932")
    env.pop("PYTHONUTF8", None)
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, env=env)


class TestJapaneseWindowsEncoding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool", "build_mail,say_emoji,check_notify")
        (self.out / "02_say_emoji.py").write_text(UNENCODABLE_PART, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_all_finishes_and_japanese_is_readable(self):  # U-1
        result = run_as_japanese_windows(self.out / "run_all.py")
        stdout = result.stdout.decode("cp932", errors="replace")
        self.assertEqual(result.returncode, 0, stdout + result.stderr.decode("cp932", errors="replace"))
        self.assertIn("完了しました", stdout)
        log = next((self.out / "logs").glob("*.log")).read_text(encoding="utf-8")
        self.assertIn("end 03_check_notify code=0", log)

    def test_unencodable_characters_do_not_stop_a_part(self):  # U-2
        result = run_as_japanese_windows(self.out / "02_say_emoji.py")
        self.assertEqual(result.returncode, 0, result.stderr.decode("cp932", errors="replace"))
        self.assertIn("絵文字", result.stdout.decode("cp932", errors="replace"))

    @unittest.skipUnless(platform.system() == "Windows" and shutil.which("powershell"), "Windows PowerShell 5.1 が必要")
    def test_scheduler_starts_python_in_utf8_mode(self):  # U-3
        script = self.out / "scheduler/register_win.ps1"
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-DryRun"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("-X utf8", result.stdout)


class TestSchedulerArgumentsTemplate(unittest.TestCase):  # U-3 の、全OSで確かめられる部分
    def test_register_win_template_uses_utf8_mode(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool")
            self.assertIn("-X utf8", (out / "scheduler/register_win.ps1").read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
