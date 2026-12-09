"""v0.3.0 改善2（ガード判定）と改善3（AppleScript）のテスト。U-4〜U-8"""
import importlib.util
import json
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import CHECK, run, scaffold

PY_HEADER = '"""L1 03_clean_up: テスト。--execute のときだけ消すと説明に書いてある。\n\n入力: なし\n出力: なし\n終了コード: 0\n使い方: python3 03_clean_up.py [--dry-run] [--execute]\n"""\nimport os\n# dry_run\n'
PS_HEADER = "<#\n.SYNOPSIS\n  テスト\n  入力 出力 終了コード 使い方 [-Execute]\n#>\nparam([switch]$DryRun, [switch]$Execute)\n"
MAC_HEADER = "-- L1 03_clean_up (macOS): テスト\n-- 入力 出力 終了コード 使い方 --dry-run --execute\non run argv\n\tset isExecute to (argv contains \"--execute\")\n"


def r8_lines(folder, filename, source, encoding="utf-8"):
    (folder / filename).write_text(source, encoding=encoding)
    report = json.loads(run(CHECK, folder, "--json").stdout)
    for path in folder.glob("03_clean_up*"):
        if path.name != filename:
            path.unlink()
    return [f["line"] for f in report if f["file"] == filename and f["rule"] == "R8"]


class TestGuardDetection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool", "build_mail,draft_outlook:os,check_notify")

    def tearDown(self):
        self.tmp.cleanup()

    def test_unguarded_python_is_found_even_if_docstring_says_execute(self):  # U-4
        self.assertTrue(r8_lines(self.out, "03_clean_up.py", PY_HEADER + 'os.remove("a.txt")\n'))

    def test_unguarded_powershell_in_template_is_found(self):  # U-5
        template = (self.out / "02_draft_outlook_win.ps1").read_text(encoding="utf-8-sig")
        source = template.replace("    Write-Output \"02_draft_outlook: 完了しました\"",
                                  "    Remove-Item \"x.txt\"\n    Write-Output \"02_draft_outlook: 完了しました\"")
        self.assertNotEqual(source, template)
        (self.out / "02_draft_outlook_win.ps1").write_text(source, encoding="utf-8-sig")
        report = json.loads(run(CHECK, self.out, "--json").stdout)
        self.assertTrue([f for f in report if f["file"] == "02_draft_outlook_win.ps1" and f["rule"] == "R8"])

    def test_guarded_python_forms_are_accepted(self):  # U-6
        forms = [
            'def main(args):\n    if args.execute:\n        os.remove("a.txt")\n',
            'import common\ndef main(args):\n    if common.confirm_execute(args, "削除"):\n        os.remove("a.txt")\n',
            'import common\ndef main(args):\n    if not common.confirm_execute(args, "削除"):\n        return 0\n    os.remove("a.txt")\n',
        ]
        for form in forms:
            with self.subTest(form=form):
                self.assertEqual(r8_lines(self.out, "03_clean_up.py", PY_HEADER + form), [])

    def test_guarded_powershell_forms_are_accepted(self):  # U-6
        forms = [
            'if ($Execute) {\n    Remove-Item "a.txt"\n}\nexit 0\n',
            'if ($Execute)\n{\n    Remove-Item "a.txt"\n}\n',
            'if (-not $Execute) { Write-Output "確認モード"; exit 0 }\nRemove-Item "a.txt"\n',
            '# Remove-Item はコメントなので対象外\nexit 0\n',
        ]
        for form in forms:
            with self.subTest(form=form):
                self.assertEqual(r8_lines(self.out, "03_clean_up_win.ps1", PS_HEADER + form, "utf-8-sig"), [])

    def test_powershell_outside_guard_after_block_is_found(self):
        source = PS_HEADER + 'if ($Execute) {\n    Write-Output "ok"\n}\nRemove-Item "a.txt"\n'
        self.assertTrue(r8_lines(self.out, "03_clean_up_win.ps1", source, "utf-8-sig"))

    def test_applescript_guard(self):  # U-7
        outside = MAC_HEADER + "\ttell application \"Mail\" to send theMessage\nend run\n"
        inside = MAC_HEADER + "\tif isExecute then\n\t\ttell application \"Mail\" to send theMessage\n\tend if\nend run\n"
        early = MAC_HEADER + "\tif not isExecute then return \"確認モード\"\n\tdelete theMessage\nend run\n"
        comment = MAC_HEADER + "\t-- send はコメント\n\t(* delete も\n\t   コメント *)\nend run\n"
        self.assertTrue(r8_lines(self.out, "03_clean_up_mac.applescript", outside))
        self.assertEqual(r8_lines(self.out, "03_clean_up_mac.applescript", inside), [])
        self.assertEqual(r8_lines(self.out, "03_clean_up_mac.applescript", early), [])
        self.assertEqual(r8_lines(self.out, "03_clean_up_mac.applescript", comment), [])

    def test_generated_scaffold_is_still_clean(self):
        result = run(CHECK, self.out)
        self.assertEqual(result.returncode, 0, result.stdout)


def load_run_all(folder):
    sys.path.insert(0, str(folder))
    try:
        spec = importlib.util.spec_from_file_location("run_all_under_test", folder / "run_all.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(folder))
        sys.modules.pop("common", None)


class TestAppleScriptExitCodes(unittest.TestCase):  # U-8（全OSで確かめられる部分）
    def test_exit_codes_are_normalized(self):
        with tempfile.TemporaryDirectory() as t:
            module = load_run_all(scaffold(pathlib.Path(t) / "tool"))
            self.assertEqual(module.normalize_exit_code(True, 1, "execution error"), 2)
            self.assertEqual(module.normalize_exit_code(True, 0, "REVIEW: 宛先を確認してください"), 1)
            self.assertEqual(module.normalize_exit_code(True, 0, "完了しました"), 0)
            self.assertEqual(module.normalize_exit_code(False, 1, "確認が必要"), 1)

    def test_template_reads_execute_flag(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "draft_outlook:os,check_notify")
            source = (out / "01_draft_outlook_mac.applescript").read_text(encoding="utf-8")
            self.assertIn('argv contains "--execute"', source)
            self.assertIn("if isExecute then", source)

    @unittest.skipUnless(platform.system() == "Darwin" and shutil.which("osascript"), "macOS が必要")
    def test_template_on_macos(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "draft_outlook:os,check_notify")
            script = out / "01_draft_outlook_mac.applescript"
            without = subprocess.run(["osascript", str(script)], capture_output=True, text=True)
            self.assertIn("確認モード", without.stdout)
            with_execute = subprocess.run(["osascript", str(script), "--execute"], capture_output=True, text=True)
            self.assertNotIn("確認モード", with_execute.stdout)


if __name__ == "__main__":
    unittest.main()
