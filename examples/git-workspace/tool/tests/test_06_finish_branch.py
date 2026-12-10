"""06_finish_branch の判断のテスト（git を触らない純粋な関数）。 python3 -m unittest discover -s tests"""
import unittest

import common
from helpers import load

detect, create, setup, tests_part, notify, finish = (load(s) for s in (
    "01_detect_workspace", "02_create_worktree", "03_setup_project", "04_run_tests", "05_check_notify", "06_finish_branch"))

FACTS = {"git_dir": "/r/.git", "common_dir": "/r/.git", "main_root": "/r", "toplevel": "/r", "superproject": "",
         "current_branch": "main", "remote_head": "", "branches": ["main"], "ignored": True}
DETECTED = {"in_worktree": False, "branch": "feature/x", "current_branch": "main", "base_branch": "main",
            "main_root": "/r", "repo_root": "/r", "worktree_path": "/r/.worktrees/feature/x", "worktree_dir_ignored": True}


class TestFinishPlan(unittest.TestCase):
    PASSED = {"passed": True}

    def test_merge_and_discard_order(self):
        commands, problem = finish.plan("merge", DETECTED, self.PASSED, False, True)
        self.assertEqual(problem, "")
        self.assertEqual([c[3] for c in commands], ["switch", "merge", "worktree", "branch"])  # 作業用の場所を消してからブランチを消す
        commands, _ = finish.plan("discard", DETECTED, {}, False, True)
        self.assertIn("--force", commands[0])
        self.assertIn("-D", commands[1])

    def test_pr_is_draft_by_default(self):
        commands, _ = finish.plan("pr", DETECTED, self.PASSED, False, True)
        self.assertIn("--draft", commands[-1])
        self.assertNotIn("--draft", finish.plan("pr", DETECTED, self.PASSED, False, False)[0][-1])

    def test_stops_when_tests_not_passed_or_dirty(self):
        self.assertIn("テスト", finish.plan("merge", DETECTED, {"passed": None}, False, True)[1])
        self.assertIn("保存していない", finish.plan("discard", DETECTED, {}, True, True)[1])
        self.assertEqual(finish.plan("keep", DETECTED, {}, True, True), ([], ""))

if __name__ == "__main__":
    unittest.main()
