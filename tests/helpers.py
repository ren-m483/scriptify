"""テスト共通の補助関数。"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCAN = ROOT / "skills/auditing-skills-for-scripts/scripts/scan_skills.py"
SCAFFOLD = ROOT / "skills/building-layered-scripts/scripts/scaffold_layers.py"
CHECK = ROOT / "skills/building-layered-scripts/scripts/check_conventions.py"


def utf8_env(env=None):
    """子プロセスの出力をUTF-8にそろえる（日本語Windowsでも判定が化けないように）。"""
    merged = dict(os.environ if env is None else env)
    merged.setdefault("PYTHONIOENCODING", "utf-8")
    return merged


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=cwd, env=utf8_env(env))


def scaffold(out, steps="build_mail,check_notify", name="demo"):
    result = run(SCAFFOLD, "--name", name, "--steps", steps, "--out", out)
    assert result.returncode == 0, result.stderr
    return pathlib.Path(out)
