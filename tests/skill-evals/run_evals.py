#!/usr/bin/env python3
"""run_evals: スキルの行動テスト。scriptify を読み込んだ場合と読み込まない場合で、Claude Code の動きを比べる。

各場面（scenarios.json）を `claude -p` で実行し、記録を採点する（graders.py）。
AIを実際に呼ぶため、Claude Code にサインインした環境（または ANTHROPIC_API_KEY がある CI）で実行する。
1回の実行で場面ごとに2回ずつ（scriptify あり・なし）AIを呼ぶので、利用量がかかる。

使い方:
  python3 tests/skill-evals/run_evals.py [--only 場面のID ...] [--repeat 1] [--no-baseline] [--out eval-results]
終了コード: 0=すべて合格 / 1=不合格あり / 2=実行できない（claude が見つからない、サインインしていないなど）
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from graders import grade, load_events, run_error, skills_used, tool_uses, total_tokens  # noqa: E402

TIMEOUT_SECONDS = 600
MAX_TURNS = "30"


def run_claude(prompt: str, work: Path, transcript: Path, with_plugin: bool) -> int:
    command = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
               "--max-turns", MAX_TURNS, "--permission-mode", "acceptEdits",
               "--allowedTools", "Bash,Read,Write,Edit,Glob,Grep,Skill"]
    if with_plugin:
        command += ["--plugin-dir", str(ROOT)]
    with open(transcript, "w", encoding="utf-8") as out:
        try:
            return subprocess.run(command, cwd=work, stdout=out, stderr=subprocess.STDOUT, timeout=TIMEOUT_SECONDS).returncode
        except subprocess.TimeoutExpired:
            return 124


def installed_elsewhere() -> bool:
    """scriptify がすでにインストールされていると、「なし」の比較が正しくならない。"""
    plugins = Path.home() / ".claude" / "plugins"
    return plugins.is_dir() and any(p.name == "scriptify" for p in plugins.rglob("scriptify") if p.is_dir())


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", help="実行する場面のID")
    parser.add_argument("--repeat", type=int, default=1, help="場面ごとの実行回数（AIの答えは毎回少し変わるため）")
    parser.add_argument("--no-baseline", action="store_true", help="scriptify なしの実行を省く")
    parser.add_argument("--out", default="eval-results", help="記録と結果を置くフォルダ")
    args = parser.parse_args()

    if not shutil.which("claude"):
        print("claude コマンドが見つかりません。\n→ Claude Code をインストールし、サインインしてから実行してください。", file=sys.stderr)
        return 2
    scenarios = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
    if args.only:
        scenarios = [s for s in scenarios if s["id"] in args.only]
    if not args.no_baseline and installed_elsewhere():
        print("注意: scriptify がすでにインストールされているため、「なし」の結果にも scriptify が使われることがあります。")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, failed = [], 0
    for scenario in scenarios:
        for attempt in range(1, args.repeat + 1):
            for with_plugin in ([True] if args.no_baseline else [True, False]):
                label = "あり" if with_plugin else "なし"
                with tempfile.TemporaryDirectory() as tmp:
                    work = Path(tmp)
                    prompt = scenario["prompt"].format(fixtures=HERE / "fixtures", work=work)
                    transcript = out / f"{scenario['id']}-{attempt}-{'with' if with_plugin else 'without'}.jsonl"
                    code = run_claude(prompt, work, transcript, with_plugin)
                events = load_events(transcript)
                error = run_error(events) or ("" if events else f"終了コード {code}")
                if error:
                    print(f"{scenario['id']}: claude の実行に失敗しました（{error}）。記録: {transcript}\n"
                          "→ サインインしているか、利用上限に達していないかを確かめてください。", file=sys.stderr)
                    return 2
                problems = grade(events, scenario["expect"]) if with_plugin else []
                failed += bool(problems)
                rows.append({"id": scenario["id"], "attempt": attempt, "scriptify": label, "passed": not problems,
                             "problems": problems, "tokens": total_tokens(events),
                             "tool_calls": len(tool_uses(events)), "skills": skills_used(tool_uses(events))})
                mark = "-" if not with_plugin else ("OK" if not problems else "NG")
                print(f"[{mark}] {scenario['id']} #{attempt} scriptify{label}: トークン {rows[-1]['tokens']} / ツール {rows[-1]['tool_calls']} 回")
                for problem in problems:
                    print(f"      - {problem}")
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"結果: {out / 'results.json'}（不合格 {failed} 件）")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
