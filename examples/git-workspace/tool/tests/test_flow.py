"""使い捨ての git リポジトリで、始める〜片付けるまでを通しで確かめる。"""
import shutil
import unittest

from helpers import git, make_repo, run


class TestFlow(unittest.TestCase):
    def setUp(self):
        self.base, self.repo, self.tool = make_repo()

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_dry_run_changes_nothing(self):
        result = run(self.tool, "run_all.py", "--repo", self.repo, "--branch", "feature/x", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.repo / ".worktrees").exists())
        self.assertNotIn("feature/x", git(self.repo, "branch"))

    def test_start_then_merge(self):
        result = run(self.tool, "run_all.py", "--repo", self.repo, "--branch", "feature/x")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        worktree = self.repo / ".worktrees" / "feature" / "x"
        self.assertTrue(worktree.is_dir())
        self.assertIn("テスト", result.stdout)
        (worktree / "new.txt").write_text("hi\n", encoding="utf-8")
        git(worktree, "add", ".")
        git(worktree, "commit", "-q", "-m", "add")
        preview = run(self.tool, "06_finish_branch.py", "--option", "merge")
        self.assertEqual(preview.returncode, 1)
        self.assertTrue(worktree.is_dir())
        done = run(self.tool, "06_finish_branch.py", "--option", "merge", "--execute")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((self.repo / "new.txt").exists())
        self.assertFalse(worktree.exists())
        self.assertNotIn("feature/x", git(self.repo, "branch"))

    def test_not_ignored_folder_needs_review(self):
        shutil.rmtree(self.base, ignore_errors=True)
        self.base, self.repo, self.tool = make_repo(ignore_worktrees=False)
        result = run(self.tool, "run_all.py", "--repo", self.repo, "--branch", "feature/x")
        self.assertEqual(result.returncode, 1)
        self.assertIn(".gitignore", result.stdout)
        self.assertFalse((self.repo / ".worktrees").exists())

    def test_discard_with_uncommitted_changes_stops(self):
        run(self.tool, "run_all.py", "--repo", self.repo, "--branch", "feature/x")
        worktree = self.repo / ".worktrees" / "feature" / "x"
        (worktree / "draft.txt").write_text("wip\n", encoding="utf-8")
        result = run(self.tool, "06_finish_branch.py", "--option", "discard", "--execute")
        self.assertEqual(result.returncode, 1)
        self.assertTrue((worktree / "draft.txt").exists())


if __name__ == "__main__":
    unittest.main()
