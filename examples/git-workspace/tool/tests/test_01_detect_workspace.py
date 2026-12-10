"""01_detect_workspace の判断のテスト（git を触らない純粋な関数）。 python3 -m unittest discover -s tests"""
import unittest

import common
from helpers import load

detect, create, setup, tests_part, notify, finish = (load(s) for s in (
    "01_detect_workspace", "02_create_worktree", "03_setup_project", "04_run_tests", "05_check_notify", "06_finish_branch"))

FACTS = {"git_dir": "/r/.git", "common_dir": "/r/.git", "main_root": "/r", "toplevel": "/r", "superproject": "",
         "current_branch": "main", "remote_head": "", "branches": ["main"], "ignored": True}
DETECTED = {"in_worktree": False, "branch": "feature/x", "current_branch": "main", "base_branch": "main",
            "main_root": "/r", "repo_root": "/r", "worktree_path": "/r/.worktrees/feature/x", "worktree_dir_ignored": True}


class TestDetect(unittest.TestCase):
    def test_normal_repository(self):
        result = detect.build_result(FACTS, {"worktree_dir": ".worktrees"}, "feature/x")
        self.assertFalse(result["in_worktree"])
        self.assertEqual(result["base_branch"], "main")
        self.assertTrue(result["worktree_path"].replace("\\", "/").endswith("/r/.worktrees/feature/x"))

    def test_worktree_submodule_and_base(self):
        worktree = dict(FACTS, git_dir="/r/.git/worktrees/x")
        self.assertTrue(detect.build_result(worktree, {"worktree_dir": "w"}, "")["in_worktree"])
        submodule = dict(worktree, superproject="/parent")
        self.assertFalse(detect.build_result(submodule, {"worktree_dir": "w"}, "")["in_worktree"])
        self.assertEqual(detect.build_result(dict(FACTS, remote_head="develop"), {"worktree_dir": "w"}, "")["base_branch"], "develop")
        self.assertEqual(detect.build_result(FACTS, {"worktree_dir": "w", "base_branch": "release"}, "")["base_branch"], "release")

    def test_bad_branch_names(self):
        for name in ("a b", "../x", "-x", "x;rm"):
            with self.subTest(name=name), self.assertRaises(common.UserError):
                detect.build_result(FACTS, {"worktree_dir": "w"}, name)

if __name__ == "__main__":
    unittest.main()
