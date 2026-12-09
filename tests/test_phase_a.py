"""改善1（--from）と改善2（PowerShellの文字コード）のテスト。T-1〜T-3"""
import pathlib
import platform
import shutil
import subprocess
import tempfile
import unittest

from helpers import run, scaffold


class TestFromOption(unittest.TestCase):  # T-1
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = scaffold(pathlib.Path(self.tmp.name) / "tool", "build_mail,build_body,check_notify")

    def tearDown(self):
        self.tmp.cleanup()

    def executed(self, *args):
        result = run(self.out / "run_all.py", *args)
        return result, [line.split(":")[0].split()[-1] for line in result.stdout.splitlines() if line.startswith("[dry-run]")]

    def test_from_without_zero_padding(self):
        result, steps = self.executed("--dry-run", "--from", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(steps, ["02_build_body", "03_check_notify"])

    def test_from_with_zero_padding(self):
        _, steps = self.executed("--dry-run", "--from", "02")
        self.assertEqual(steps, ["02_build_body", "03_check_notify"])

    def test_from_one_runs_all(self):
        _, steps = self.executed("--dry-run", "--from", "1")
        self.assertEqual(len(steps), 3)

    def test_unknown_step_is_an_error(self):
        result, _ = self.executed("--dry-run", "--from", "7")
        self.assertEqual(result.returncode, 2)
        self.assertIn("工程 07 はありません", result.stderr)
        self.assertIn("01, 02, 03", result.stderr)


class TestPowerShellEncoding(unittest.TestCase):  # T-2, T-3
    def test_ps1_files_have_bom(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "build_mail,draft_outlook:os,check_notify")
            for ps1 in list(out.glob("*.ps1")) + list((out / "scheduler").glob("*.ps1")):
                self.assertEqual(ps1.read_bytes()[:3], b"\xef\xbb\xbf", ps1.name)
            self.assertNotEqual((out / "01_build_mail.py").read_bytes()[:3], b"\xef\xbb\xbf")

    @unittest.skipUnless(platform.system() == "Windows" and shutil.which("powershell"), "Windows PowerShell 5.1 が必要")
    def test_japanese_output_survives_run_all(self):
        with tempfile.TemporaryDirectory() as t:
            out = scaffold(pathlib.Path(t) / "tool", "build_mail,draft_outlook:os,check_notify")
            result = run(out / "run_all.py", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("外部操作は行いません", result.stdout)
            log = next((out / "logs").glob("*.log")).read_text(encoding="utf-8")
            self.assertIn("02_draft_outlook", log)


if __name__ == "__main__":
    unittest.main()
