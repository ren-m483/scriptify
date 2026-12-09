"""改善3（common.py の安全機能）と改善4（規約チェックの精度）のテスト。T-4〜T-8, T-14"""
import json
import os
import pathlib
import tempfile
import unittest

from helpers import CHECK, run, scaffold

SIDE_EFFECT_PART = '''#!/usr/bin/env python3
"""L1 02_send_mail: テスト用。--execute のときだけ送信済みファイルを作る。

入力:      なし
出力:      work/sent.txt
終了コード: 0=成功 / 2=エラー
使い方:    python3 02_send_mail.py [--dry-run] [--execute] [--rerun]
"""
import argparse

import common

STEP = "02_send_mail"


def main(args: argparse.Namespace) -> int:
    common.write_json("work/02_send_mail.json", {"step": STEP})
    if common.already_done("send") and not args.rerun:
        print("今日は送信済みです")
        return common.EXIT_OK
    if not common.confirm_execute(args, "メールの送信"):
        return common.EXIT_OK
    path = common.BASE / "work" / "sent.txt"
    count = int(path.read_text(encoding="utf-8")) if path.exists() else 0
    path.write_text(str(count + 1), encoding="utf-8")
    common.mark_done("send")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__))
'''


class TestSafetyFeatures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool", "build_mail,send_mail,check_notify")
        (self.out / "02_send_mail.py").write_text(SIDE_EFFECT_PART, encoding="utf-8")
        self.sent = self.out / "work" / "sent.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def test_execute_is_required(self):  # T-4
        result = run(self.out / "02_send_mail.py")
        self.assertEqual(result.returncode, 0)
        self.assertIn("[確認モード] メールの送信 は行いませんでした", result.stdout)
        self.assertFalse(self.sent.exists())
        self.assertEqual(run(self.out / "02_send_mail.py", "--execute").returncode, 0)
        self.assertEqual(self.sent.read_text(encoding="utf-8"), "1")

    def test_run_all_passes_execute(self):  # T-4
        run(self.out / "01_build_mail.py")
        result = run(self.out / "run_all.py", "--from", "2", "--execute")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.sent.read_text(encoding="utf-8"), "1")

    def test_second_run_same_day_does_nothing(self):  # T-5
        run(self.out / "02_send_mail.py", "--execute")
        second = run(self.out / "02_send_mail.py", "--execute")
        self.assertIn("今日は送信済みです", second.stdout)
        self.assertEqual(self.sent.read_text(encoding="utf-8"), "1")
        run(self.out / "02_send_mail.py", "--execute", "--rerun")
        self.assertEqual(self.sent.read_text(encoding="utf-8"), "2")


class TestTimezone(unittest.TestCase):  # T-6
    def now_offset(self, timezone_name):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool")
            settings = json.loads((out / "config/settings.json").read_text(encoding="utf-8"))
            settings["timezone"] = timezone_name
            (out / "config/settings.json").write_text(json.dumps(settings), encoding="utf-8")
            (out / "show_now.py").write_text(
                "import common\ntry:\n    print(common.now().utcoffset())\nexcept common.UserError as e:\n    print('ERR', e.message, e.hint)\n",
                encoding="utf-8")
            env = dict(os.environ, PYTHONTZPATH=str(pathlib.Path(t) / "no-tzdata"))
            return run(out / "show_now.py", cwd=out, env=env).stdout.strip()

    def test_tokyo_falls_back_to_utc_plus_9(self):
        self.assertEqual(self.now_offset("Asia/Tokyo"), "9:00:00")

    def test_other_zone_without_data_is_a_clear_error(self):
        output = self.now_offset("America/New_York")
        if output.startswith("ERR"):  # tzdata パッケージが入っている環境では通常どおり動く
            self.assertIn("timezone", output)


def findings(folder, filename, source, encoding="utf-8"):
    (folder / filename).write_text(source, encoding=encoding)
    report = json.loads(run(CHECK, folder, "--json").stdout)
    return {(f["rule"], f["level"]) for f in report if f["file"] == filename}


HEADER = '"""L1 03_do_thing: テスト。\n\n入力: なし\n出力: なし\n終了コード: 0\n使い方: python3 03_do_thing.py [--dry-run]\n"""\n# dry_run\n'
PS_HEADER = "<#\n.SYNOPSIS\n  テスト\n  入力 出力 終了コード 使い方\n#>\nparam([switch]$DryRun)\n"


class TestConventionChecks(unittest.TestCase):  # T-7, T-8, T-14
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool")

    def tearDown(self):
        self.tmp.cleanup()

    def test_scaffold_is_clean(self):  # T-14
        out = scaffold(pathlib.Path(self.tmp.name) / "tool2", "build_mail,draft_outlook:os,check_notify")
        self.assertEqual(run(CHECK, out).returncode, 0, run(CHECK, out).stdout)

    def test_powershell_exit_code(self):
        self.assertIn(("R6", "error"), findings(self.out, "03_do_thing_win.ps1", PS_HEADER + "exit 5\n", "utf-8-sig"))
        self.assertNotIn(("R6", "error"), findings(self.out, "03_do_thing_win.ps1", PS_HEADER + "exit 2\n", "utf-8-sig"))

    def test_powershell_bom(self):
        self.assertIn(("R2", "error"), findings(self.out, "03_do_thing_win.ps1", PS_HEADER + "exit 0\n", "utf-8"))
        self.assertNotIn(("R2", "error"), findings(self.out, "03_do_thing_win.ps1", PS_HEADER + "exit 0\n", "utf-8-sig"))

    def test_secret_detection_and_env_reference(self):
        self.assertIn(("R10", "error"), findings(self.out, "03_do_thing.py", HEADER + 'password = "hunter22"\n'))
        self.assertNotIn(("R10", "error"), findings(self.out, "03_do_thing.py", HEADER + 'api_key = "env:MY_API_KEY"\n'))
        self.assertNotIn(("R10", "error"), findings(self.out, "03_do_thing.py", HEADER + 'api_key = "MY_API_KEY"\n'))

    def test_encoding_check_handles_multiline_and_binary(self):
        multiline = HEADER + 'with open(\n    "a.txt",\n    encoding="utf-8",\n) as f:\n    pass\n'
        self.assertNotIn(("R5", "error"), findings(self.out, "03_do_thing.py", multiline))
        self.assertNotIn(("R5", "error"), findings(self.out, "03_do_thing.py", HEADER + 'open("a.bin", "rb")\n'))
        self.assertIn(("R5", "error"), findings(self.out, "03_do_thing.py", HEADER + 'open("a.txt")\n'))
        self.assertIn(("R5", "error"), findings(self.out, "03_do_thing.py", HEADER + 'import pathlib\npathlib.Path("a").read_text()\n'))

    def test_side_effect_requires_execute(self):
        self.assertIn(("R8", "error"), findings(self.out, "03_do_thing.py", HEADER + 'import os\nos.remove("a.txt")\n'))
        guarded = HEADER + 'import os\nif args.execute:\n    os.remove("a.txt")\n'
        self.assertNotIn(("R8", "error"), findings(self.out, "03_do_thing.py", guarded))

    def test_ignore_needs_rule_number(self):  # T-8
        ignored = HEADER + 'password = "hunter22"  # scriptify: ignore[R10]\n'
        self.assertNotIn(("R10", "error"), findings(self.out, "03_do_thing.py", ignored))
        bare = HEADER + 'password = "hunter22"  # scriptify: ignore\n'
        result = findings(self.out, "03_do_thing.py", bare)
        self.assertIn(("R10", "error"), result)
        self.assertIn(("ignore", "warning"), result)


if __name__ == "__main__":
    unittest.main()
