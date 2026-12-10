"""テストの補助。部品を読み込む関数と、使い捨ての git リポジトリを作る関数。"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load(stem):
    spec = importlib.util.spec_from_file_location(stem.replace("-", "_"), ROOT / f"{stem}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def make_repo(ignore_worktrees=True):
    """main ブランチに1コミットあり、テストが1つあるリポジトリと、ツールの写しを作る。"""
    base = Path(tempfile.mkdtemp())
    repo = base / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "test_ok.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n", encoding="utf-8")
    if ignore_worktrees:
        (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    tool = base / "tool"
    shutil.copytree(ROOT, tool, ignore=shutil.ignore_patterns("tests", "work", "logs", "__pycache__"))
    settings = (tool / "config" / "settings.json")
    settings.write_text(settings.read_text(encoding="utf-8").replace('"test_command": ""', f'"test_command": "{Path(sys.executable).as_posix()} -m unittest"'), encoding="utf-8")
    return base, repo, tool


def run(tool, script, *args):
    return subprocess.run([sys.executable, str(tool / script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))  # Windows では SYSTEMROOT などがないと Python が起動しない
