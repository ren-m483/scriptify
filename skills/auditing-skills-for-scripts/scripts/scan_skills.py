#!/usr/bin/env python3
"""scan_skills: エージェントのスキル（Claude / Codex / リポジトリ内）を棚卸しし、スクリプト化の候補を並べる。

SKILL.md を読むだけで、中の処理は実行しない。1つのスキルの読み方は skill_profile.py にある。
出力:
  inventory.json  全件の詳細
  inventory.md    AIが読む短い表（モードに応じた件数）

使い方:
  python3 scan_skills.py [--root PATH ...] [--out DIR] [--mode quick|standard|deep]
                         [--usage-days N] [--compare 前回のinventory.json]

モード（指定がなければ 環境変数 SCRIPTIFY_MODE → ~/.config/scriptify/config.json の mode → standard）:
  quick     優先順位の上位5件
  standard  候補レベル High・Medium のうち、優先順位の上位10件
  deep      全件
優先順位: 「削減の上限」を種類（手順型1.0・混合0.7・参照型0.5・心構え型0.3）と既存スクリプト（3本以上で0.5）で割り引いた値。
          利用回数が分かるものはそれに回数を掛け、分からないものより前に並べる。
--usage-days N を付けると、Claude Code の会話記録から直近N日のスキルの利用回数を数える（回数だけを出力する）。
--compare を付けると、前回の inventory.json と比べた変化（増えた・消えたスキル、新しい候補、利用回数の変化）も書く。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_profile import profile  # noqa: E402  同じフォルダの部品

DEFAULT_ROOTS = [
    ("claude", "~/.claude/skills"),
    ("claude-plugin", "~/.claude/plugins"),
    ("codex", "~/.codex/skills"),
    ("agents", "~/.agents/skills"),
    ("repo-claude", ".claude/skills"),
    ("repo-agents", ".agents/skills"),
    ("repo-codex", ".codex/skills"),
]
MODES = ("quick", "standard", "deep")
LIMITS = {"quick": 5, "standard": 10}


def find_skills(roots: list[tuple[str, str]]):
    seen = set()
    for source, root in roots:
        base = Path(os.path.expanduser(root))
        if not base.exists():
            continue
        for skill_md in base.rglob("SKILL.md"):
            try:
                real = skill_md.resolve()
            except OSError:
                continue
            if real not in seen:
                seen.add(real)
                yield source, skill_md, base


def skill_calls(line: str):
    """会話記録の1行から、Skill ツールで呼ばれたスキル名と時刻を取り出す。中身は使わない。"""
    try:
        record = json.loads(line)
        stamp = datetime.datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
        contents = record["message"]["content"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    if not isinstance(contents, list):
        return
    for item in contents:
        if isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") == "Skill":
            name = str((item.get("input") or {}).get("skill", ""))
            if name:
                yield name, stamp  # プラグインのスキルは "plugin:skill" の形のまま照合する


def load_usage(days: int) -> dict[str, int] | None:
    """Claude Code の会話記録から直近 days 日の利用回数を数える。記録がなければ None。"""
    projects = Path.home() / ".claude" / "projects"
    files = list(projects.rglob("*.jsonl")) if projects.is_dir() else []
    if not files:
        return None
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    counts: dict[str, int] = {}
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"Skill"' not in line:  # Skill の呼び出しを含む行だけを読む
                        continue
                    for name, stamp in skill_calls(line):
                        if stamp.tzinfo is None:
                            stamp = stamp.replace(tzinfo=datetime.timezone.utc)
                        if stamp >= cutoff:
                            counts[name] = counts.get(name, 0) + 1
        except OSError:
            continue
    return counts


def default_mode() -> str:
    mode = os.environ.get("SCRIPTIFY_MODE", "")
    if mode in MODES:
        return mode
    config = Path.home() / ".config" / "scriptify" / "config.json"
    try:
        mode = json.loads(config.read_text(encoding="utf-8")).get("mode", "")
    except (OSError, ValueError, AttributeError):
        mode = ""
    return mode if mode in MODES else "standard"


def priority_key(result: dict) -> tuple:
    """利用回数が分かるものは「削減の上限 × 回数」で並べて前に、分からないものは「削減の上限」で並べて後ろに置く。"""
    usage = result["usage_count"]
    if usage is not None:
        return (1, result["priority_value"] * usage, result["score"])
    return (0, result["priority_value"] if result["candidate_level"] != "Low" else 0, result["score"])


def select_rows(results: list[dict], mode: str) -> list[dict]:
    if mode == "deep":
        return results
    candidates = results if mode == "quick" else [r for r in results if r["candidate_level"] in ("High", "Medium")]
    return candidates[: LIMITS[mode]]


def compare(previous_path: Path, results: list[dict]) -> list[str]:
    """前回の inventory.json と比べた変化を、表の上に書く行として返す。"""
    try:
        previous = {r["qualified_name"]: r for r in json.loads(previous_path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        return [f"- 前回の結果（{previous_path}）を読めなかったため、比較していません"]
    current = {r["qualified_name"]: r for r in results}
    added = sorted(set(current) - set(previous))
    removed = sorted(set(previous) - set(current))
    promoted = sorted(n for n in set(current) & set(previous)
                      if current[n]["candidate_level"] == "High" and previous[n].get("candidate_level") != "High")
    usage_changes = []
    for n in sorted(set(current) & set(previous)):
        before, after = previous[n].get("usage_count"), current[n]["usage_count"]
        if isinstance(before, int) and isinstance(after, int) and before != after:
            usage_changes.append(f"{n} {before}→{after}")
    lines = ["## 前回からの変化", ""]
    lines.append(f"- 増えたスキル: {', '.join(added) if added else 'なし'}")
    lines.append(f"- なくなったスキル: {', '.join(removed) if removed else 'なし'}")
    lines.append(f"- 新しく High になった候補: {', '.join(promoted) if promoted else 'なし'}")
    lines.append(f"- 利用回数の変化: {', '.join(usage_changes[:10]) if usage_changes else 'なし（または数えていない）'}")
    return lines + [""]


def render_table(results: list[dict], rows: list[dict], mode: str, usage_days: int | None,
                 unmatched: int | None, comparison: list[str]) -> str:
    usage_label = f"利用回数({usage_days}日)" if usage_days else "利用回数"
    owners: dict[str, int] = {}
    for r in results:
        key = "自作" if r["owner"].startswith("自作") else r["owner"]
        owners[key] = owners.get(key, 0) + 1
    lines = [
        "# Skills棚卸し結果",
        "",
        f"- モード: {mode}（表に載せた件数: {len(rows)} / 全 {len(results)} 件）",
        f"- 持ち主: {', '.join(f'{k} {v}' for k, v in sorted(owners.items(), key=lambda kv: -kv[1]))}",
        f"- 常に読み込まれる量（descriptionの合計、推定）: {sum(r['description_tokens'] for r in results):,} トークン",
        f"- 候補レベル: High {sum(r['candidate_level'] == 'High' for r in results)} / "
        f"Medium {sum(r['candidate_level'] == 'Medium' for r in results)} / "
        f"Low {sum(r['candidate_level'] == 'Low' for r in results)}",
        *([f"- 会話記録の中で、一致するスキルがなかった名前: {unmatched} 件（削除したスキルや名前の変わったスキル）"] if unmatched else []),
        "",
        *comparison,
        "点数は機械的な目安。表のスキルは、本文を読む前に outline_skill.py で骨組みだけを見て、工程ごとに判定すること。",
        "「削減上限」は1回あたりに減らせる量の上限の目安（式は references/judgement-criteria.md）。実際の削減量は S 工程の割合で決まる。",
        "書き換えが「できない」スキルは、スクリプト化するなら adopting-third-party-skills で自分用の版を作る。",
        "",
        f"| # | スキル | 持ち主 | 書き換え | 種類 | 使用時 | 削減上限/回 | {usage_label} | コマンド行 | 既存scripts | 点数 | 候補 |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for i, r in enumerate(rows, 1):
        usage = "不明" if r["usage_count"] is None else str(r["usage_count"])
        editable = r["editable"].split("（")[0]
        lines.append(
            f"| {i} | {r['qualified_name']} | {r['owner']} | {editable} | {r['type']} | {r['body_tokens']:,} | "
            f"{r['savings_upper_bound']:,} | {usage} | {r['command_lines']} | {len(r['existing_scripts'])} | {r['score']} | {r['candidate_level']} |"
        )
    if not results:
        lines.append("| - | スキルが見つかりませんでした。--root で場所を指定してください | | | | | | | | | | |")
    elif not rows:
        lines.append("| - | High / Medium の候補はありません。全件を見るには --mode deep を付けてください | | | | | | | | | | |")
    return "\n".join(lines) + "\n"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", action="append", help="検索するフォルダ（複数指定可）。指定すると既定の場所は使わない")
    parser.add_argument("--out", default="./scriptify-report", help="出力フォルダ")
    parser.add_argument("--mode", choices=MODES, help="表に載せる範囲（既定は環境変数・設定ファイル・standard の順）")
    parser.add_argument("--usage-days", type=int, help="直近N日の利用回数を会話記録から数える")
    parser.add_argument("--compare", help="前回の inventory.json。変化を表の上に書く（定期的な棚卸し用）")
    args = parser.parse_args()

    mode = args.mode or default_mode()
    roots = [("custom", r) for r in args.root] if args.root else DEFAULT_ROOTS
    results = []
    for source, skill_md, base in find_skills(roots):
        try:
            results.append(profile(skill_md, source, base))
        except OSError as e:
            print(f"読めないファイルを飛ばしました: {skill_md}（{e}）", file=sys.stderr)

    unmatched = None
    if args.usage_days:
        usage = load_usage(args.usage_days)
        if usage is not None:
            for r in results:
                r["usage_count"] = usage.get(r["qualified_name"], 0) if r["source"] != "codex" else None  # Codexの記録形式は未対応
            unmatched = len(set(usage) - {r["qualified_name"] for r in results})
    results.sort(key=priority_key, reverse=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    comparison = compare(Path(args.compare), results) if args.compare else []
    (out / "inventory.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = select_rows(results, mode)
    (out / "inventory.md").write_text(render_table(results, rows, mode, args.usage_days, unmatched, comparison), encoding="utf-8")
    print(f"{len(results)} 件のスキルを集計しました（モード: {mode}、表に {len(rows)} 件）→ {out / 'inventory.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
