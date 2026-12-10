"""examples/ の完成例が動き、規約どおりであることを確かめる。"""
import shutil
import subprocess
import sys
import unittest

from helpers import CHECK, ROOT, run, utf8_env

TOOL = ROOT / "examples" / "git-workspace" / "tool"


@unittest.skipUnless(shutil.which("git"), "git がない環境では実行しない")
class TestGitWorkspaceExample(unittest.TestCase):
    def test_example_tests_pass(self):
        result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=TOOL,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", env=utf8_env())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_example_follows_conventions(self):
        result = run(CHECK, TOOL)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("エラー 0 件 / 警告 0 件", result.stdout)

    def tearDown(self):
        for name in ("work", "logs"):
            for path in (TOOL / name).glob("*"):
                if path.name != ".gitkeep":
                    path.unlink() if path.is_file() else shutil.rmtree(path)


if __name__ == "__main__":
    unittest.main()
