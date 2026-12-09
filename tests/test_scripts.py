"""scan_skills.py・scaffold_layers.py・check_conventions.py の動作確認。 python3 tests/test_scripts.py"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCAN = ROOT / "skills/auditing-skills-for-scripts/scripts/scan_skills.py"
SCAFFOLD = ROOT / "skills/building-layered-scripts/scripts/scaffold_layers.py"
CHECK = ROOT / "skills/building-layered-scripts/scripts/check_conventions.py"


def run(*args):
    # 子プロセスの出力を UTF-8 にそろえる（英語版Windowsでも日本語の判定が化けないように）
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=env)


def scaffold(out, steps="build_mail,check_notify"):
    result = run(SCAFFOLD, "--name", "demo", "--steps", steps, "--out", out)
    assert result.returncode == 0, result.stderr
    return out


def test_scan():
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / "skills/procedural").mkdir(parents=True)
        (t / "skills/procedural/SKILL.md").write_text(
            "---\nname: procedural\ndescription: x\n---\n1. 日時を取得\n2. テンプレートを取得\n3. 作成\n```bash\ndate\n```\n",
            encoding="utf-8")
        (t / "skills/creative").mkdir()
        (t / "skills/creative/SKILL.md").write_text(
            "---\nname: creative\ndescription: x\n---\n文章のトーンを判断し、要約して提案する。\n", encoding="utf-8")
        result = run(SCAN, "--root", t / "skills", "--out", t / "rep")
        assert result.returncode == 0, result.stderr
        data = {d["name"]: d for d in json.loads((t / "rep/inventory.json").read_text(encoding="utf-8"))}
        assert data["procedural"]["score"] > data["creative"]["score"]


def test_scaffold_runs_and_keeps_edits():
    with tempfile.TemporaryDirectory() as t:
        out = scaffold(pathlib.Path(t) / "tool")
        for f in ["common.py", "01_build_mail.py", "02_check_notify.py", "run_all.py", "config/README.md",
                  "tests/test_01_build_mail.py", "scheduler/register_win.ps1"]:
            assert (out / f).exists(), f
        assert run(out / "run_all.py", "--dry-run").returncode == 0
        assert run(out / "run_all.py").returncode == 0
        assert (out / "work/01_build_mail.json").exists()
        assert subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=out, capture_output=True).returncode == 0
        (out / "01_build_mail.py").write_text("# edited\n", encoding="utf-8")
        scaffold(out)
        assert (out / "01_build_mail.py").read_text(encoding="utf-8") == "# edited\n"


def test_scaffold_rejects_bad_step_names():
    with tempfile.TemporaryDirectory() as t:
        result = run(SCAFFOLD, "--name", "demo", "--steps", "Generate", "--out", pathlib.Path(t) / "x")
        assert result.returncode != 0 and "動詞_対象" in result.stderr


def test_friendly_error_when_config_missing():
    with tempfile.TemporaryDirectory() as t:
        out = scaffold(pathlib.Path(t) / "tool")
        (out / "config/settings.json").unlink()
        result = run(out / "01_build_mail.py")
        assert result.returncode == 2
        assert "設定ファイルが見つかりません" in result.stderr and "Traceback" not in result.stderr


def test_conventions_scaffold_is_clean_except_todos():
    with tempfile.TemporaryDirectory() as t:
        out = scaffold(pathlib.Path(t) / "tool", "build_mail,draft_outlook:os,check_notify")
        assert run(CHECK, out).returncode == 0
        assert run(CHECK, out, "--strict").returncode == 1  # TODO(scriptify) が残っているため


def test_conventions_detects_violations():
    with tempfile.TemporaryDirectory() as t:
        out = scaffold(pathlib.Path(t) / "tool")
        (out / "03_Bad.py").write_text(
            'import subprocess, sys\npassword = "hunter22"\nopen("C:\\\\Users\\\\taro\\\\a.txt")\n'
            'subprocess.run("dir", shell=True)\ntry:\n    pass\nexcept Exception:\n    pass\nsys.exit(3)\n',
            encoding="utf-8")
        report = json.loads(run(CHECK, out, "--json").stdout)
        rules = {f["rule"] for f in report if f["file"] == "03_Bad.py" and f["level"] == "error"}
        assert {"命名", "コメント", "R7", "R10", "R3", "R5", "R11", "R6", "6"} <= rules, rules


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for test in tests:
        test()
    print(f"PASS: scripts ({len(tests)} tests)")
