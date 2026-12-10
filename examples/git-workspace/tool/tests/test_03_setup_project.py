"""03_setup_project の判断のテスト（git を触らない純粋な関数）。 python3 -m unittest discover -s tests"""
import unittest

import common
from helpers import load

detect, create, setup, tests_part, notify, finish = (load(s) for s in (
    "01_detect_workspace", "02_create_worktree", "03_setup_project", "04_run_tests", "05_check_notify", "06_finish_branch"))

FACTS = {"git_dir": "/r/.git", "common_dir": "/r/.git", "main_root": "/r", "toplevel": "/r", "superproject": "",
         "current_branch": "main", "remote_head": "", "branches": ["main"], "ignored": True}
DETECTED = {"in_worktree": False, "branch": "feature/x", "current_branch": "main", "base_branch": "main",
            "main_root": "/r", "repo_root": "/r", "worktree_path": "/r/.worktrees/feature/x", "worktree_dir_ignored": True}


class TestSetup(unittest.TestCase):
    def test_setup_command(self):
        self.assertEqual(setup.choose_command(["package.json", "package-lock.json"], ""), "npm ci")
        self.assertEqual(setup.choose_command(["requirements.txt"], ""), "python3 -m pip install -r requirements.txt")
        self.assertEqual(setup.choose_command(["README.md"], ""), "")
        self.assertEqual(setup.choose_command(["package.json"], "make deps"), "make deps")

if __name__ == "__main__":
    unittest.main()
