#!/usr/bin/env python3
"""scan_skills: エージェントのスキル（Claude / Codex / リポジトリ内）を棚卸しし、スクリプト化の候補を並べる。

SKILL.md を読むだけで、中の処理は実行しない。
出力:
  inventory.json  全件の詳細
  inventory.md    AIが読む短い表（モードに応じた件数）

使い方:
  python3 scan_skills.py [--root PATH ...] [--out DIR] [--mode quick|standard|deep] [--usage-days N]

モード（指定がなければ 環境変数 SCRIPTIFY_MODE → ~/.config/scriptify/config.json の mode → standard）:
  quick     上位5件
  standard  候補レベル High と Medium
  deep      全件
--usage-days N を付けると、Claude Code の会話記録から直近N日のスキルの利用回数を数える。
会話の中身は読み飛ばし、回数だけを出力する。記録が見つからなければ「不明」と表示する。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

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
QUICK_LIMIT = 5

CODE_FENCE = re.compile(r"```([\w+-]*)\n(.*?)```", re.S)
NUMBERED_STEP = re.compile(r"^\s*(\d+[.)]|Step\s*\d+|ステップ\s*\d+|手順\s*\d+)", re.M | re.I)

# 決まった処理を示す語（スクリプト化しやすい）
DETERMINISTIC = [
    "run", "execute", "fetch", "download", "copy", "move", "rename", "convert", "parse",
    "extract", "format", "validate", "check", "count", "list", "open", "launch", "create",
    "generate", "replace", "merge", "split", "export", "import", "schedule", "today", "date",
    "template", "csv", "json", "excel", "outlook", "pdf",
    "取得", "実行", "起動", "変換", "抽出", "整形", "検証", "確認", "集計", "一覧", "作成",
    "生成", "置換", "結合", "分割", "出力", "保存", "コピー", "移動", "日時", "曜日", "定期", "テンプレート",
]
# AIの判断や自由文を示す語（スクリプト化しにくい）
JUDGEMENT = [
    "judge", "decide", "evaluate", "assess", "summarize", "write", "draft", "creative",
    "tone", "style", "interpret", "recommend", "review", "brainstorm", "explain",
    "判断", "評価", "要約", "考察", "提案", "文章", "執筆", "解釈", "推奨", "レビュー", "説明",
]


def compile_terms(terms: list[str]) -> list[re.Pattern]:
    """英語は単語単位（checklist を check と数えない）、日本語は区切りがないため部分一致で探す。"""
    patterns = []
    for term in terms:
        if term.isascii():
            patterns.append(re.compile(rf"\b{re.escape(term)}\b", re.I))
        else:
            patterns.append(re.compile(re.escape(term)))
    return patterns


DETERMINISTIC_PATTERNS = compile_terms(DETERMINISTIC)
JUDGEMENT_PATTERNS = compile_terms(JUDGEMENT)


def est_tokens(text: str) -> int:
    """おおよそのトークン数（UTF-8のバイト数 ÷ 4）。日本語は1文字がおよそ1トークンになる。"""
    return max(1, -(-len(text.encode("utf-8")) // 4)) if text else 0


def count_terms(text: str, patterns: list[re.Pattern]) -> int:
    """同じ行に同じ語が何度出ても1回と数え、長い説明文で点数が膨らまないようにする。"""
    return sum(1 for line in text.splitlines() for pattern in patterns if pattern.search(line))


FRONTMATTER = re.compile(r"^---\n(.*?)\n---\n?", re.S)
TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
BLOCK_SCALAR = re.compile(r"^[>|][+-]?$")


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_frontmatter(block: str) -> dict[str, str]:
    """frontmatter の最上位のキーを読む。複数行の値（> と |、字下げした続きの行）にも対応する簡易版。"""
    meta: dict[str, str] = {}
    lines = block.splitlines()
    i = 0
    while i < len(lines):
        match = TOP_LEVEL_KEY.match(lines[i])
        i += 1
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        continuation = []
        while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
            continuation.append(lines[i].strip())
            i += 1
        while continuation and not continuation[-1]:
            continuation.pop()
        if BLOCK_SCALAR.match(value):
            if value.startswith("|"):
                meta[key] = "\n".join(continuation)
            else:  # > は改行を空白にする（空行は段落の区切りとして残す）
                meta[key] = "\n".join(" ".join(part.split("\n")) for part in "\n".join(continuation).split("\n\n"))
        else:
            meta[key] = _unquote(" ".join([value] + [line for line in continuation if line]))
    return meta


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER.match(text)
    if not match:
        return {}, text
    return parse_frontmatter(match.group(1)), text[match.end():]


def score_skill(code_lines: int, steps: int, deterministic: int, judgement: int, body_tokens: int, has_scripts: bool) -> int:
    """スクリプト化に向いているかの目安（0〜100）。判定ではない。"""
    score = min(30, code_lines)                     # 手順書に直接書かれたコード
    score += min(25, steps * 5)                     # 手順を順にこなす形か
    total = deterministic + judgement
    score += int(25 * deterministic / total) if total else 0  # 決まった処理の語と判断の語の比
    score += min(20, body_tokens // 250)            # 大きいほど減らせる量が多い
    if has_scripts:
        score -= 10                                 # すでに一部スクリプト化されている
    return max(0, min(100, score))


def plugin_name(skill_md: Path, base: Path) -> str:
    """SKILL.md から上のフォルダへたどり、最初に見つかった .claude-plugin/plugin.json の name を返す（なければ空）。"""
    for folder in skill_md.parents:
        manifest = folder / ".claude-plugin" / "plugin.json"
        if manifest.is_file():
            try:
                return str(json.loads(manifest.read_text(encoding="utf-8")).get("name", ""))
            except (OSError, ValueError):
                return ""
        if folder == base or folder == folder.parent:
            break
    return ""


def analyse(skill_md: Path, source: str, base: Path) -> dict:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    meta, body = split_frontmatter(text)
    fences = CODE_FENCE.findall(body)
    code_lines = sum(len(code.splitlines()) for _, code in fences)
    scripts_dir = skill_md.parent / "scripts"
    existing_scripts = sorted(p.name for p in scripts_dir.iterdir()) if scripts_dir.is_dir() else []
    deterministic = count_terms(body, DETERMINISTIC_PATTERNS)
    judgement = count_terms(body, JUDGEMENT_PATTERNS)
    steps = len(NUMBERED_STEP.findall(body))
    body_tokens = est_tokens(body)
    score = score_skill(code_lines, steps, deterministic, judgement, body_tokens, bool(existing_scripts))
    name = meta.get("name") or skill_md.parent.name
    plugin = plugin_name(skill_md, base)
    return {
        "name": name,
        "qualified_name": f"{plugin}:{name}" if plugin else name,  # 会話記録ではプラグインのスキルは "plugin:skill" で呼ばれる
        "description": meta.get("description", "")[:200],
        "source": source,
        "path": str(skill_md),
        "description_tokens": est_tokens(meta.get("description", "")),
        "body_tokens": body_tokens,
        "numbered_steps": steps,
        "code_lines": code_lines,
        "code_langs": sorted({(lang or "plain").lower() for lang, _ in fences}),
        "existing_scripts": existing_scripts,
        "deterministic_terms": deterministic,
        "judgement_terms": judgement,
        "score": score,
        "candidate_level": "High" if score >= 55 else "Medium" if score >= 35 else "Low",
        "usage_count": None,
    }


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
    """利用回数がわかるものは「使用時トークン × 回数」、わからないものは点数で並べ、後ろに置く。"""
    usage = result["usage_count"]
    if usage is not None:
        return (1, result["body_tokens"] * usage, result["score"])
    return (0, result["score"], result["body_tokens"])


def select_rows(results: list[dict], mode: str) -> list[dict]:
    if mode == "quick":
        return results[:QUICK_LIMIT]
    if mode == "standard":
        return [r for r in results if r["candidate_level"] in ("High", "Medium")]
    return results


def render_table(results: list[dict], rows: list[dict], mode: str, usage_days: int | None, unmatched: int | None = None) -> str:
    usage_label = f"利用回数({usage_days}日)" if usage_days else "利用回数"
    lines = [
        "# Skills棚卸し結果",
        "",
        f"- モード: {mode}（表に載せた件数: {len(rows)} / 全 {len(results)} 件）",
        f"- 常に読み込まれる量（descriptionの合計、推定）: {sum(r['description_tokens'] for r in results):,} トークン",
        f"- 候補レベル: High {sum(r['candidate_level'] == 'High' for r in results)} / "
        f"Medium {sum(r['candidate_level'] == 'Medium' for r in results)} / "
        f"Low {sum(r['candidate_level'] == 'Low' for r in results)}",
        "",
        *([f"- 会話記録の中で、一致するスキルがなかった名前: {unmatched} 件（削除したスキルや名前の変わったスキル）"] if unmatched else []),
        "",
        "点数は機械的な目安。表のスキルの本文を読んで工程ごとに判定すること。",
        "「常時」は毎回読み込まれる量、「使用時」はそのスキルを使ったときに読み込まれる量（どちらも推定）。",
        "",
        f"| # | スキル | 出所 | 常時 | 使用時 | {usage_label} | 手順数 | コード行 | 既存scripts | 点数 | 候補 |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---:|---|",
    ]
    for i, r in enumerate(rows, 1):
        usage = "不明" if r["usage_count"] is None else str(r["usage_count"])
        lines.append(
            f"| {i} | {r['qualified_name']} | {r['source']} | {r['description_tokens']:,} | {r['body_tokens']:,} | {usage} | "
            f"{r['numbered_steps']} | {r['code_lines']} | {len(r['existing_scripts'])} | {r['score']} | {r['candidate_level']} |"
        )
    if not results:
        lines.append("| - | スキルが見つかりませんでした。--root で場所を指定してください | | | | | | | | | |")
    elif not rows:
        lines.append("| - | High / Medium の候補はありません。全件を見るには --mode deep を付けてください | | | | | | | | | |")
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
    args = parser.parse_args()

    mode = args.mode or default_mode()
    roots = [("custom", r) for r in args.root] if args.root else DEFAULT_ROOTS
    results = []
    for source, skill_md, base in find_skills(roots):
        try:
            results.append(analyse(skill_md, source, base))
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
    (out / "inventory.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = select_rows(results, mode)
    (out / "inventory.md").write_text(render_table(results, rows, mode, args.usage_days, unmatched), encoding="utf-8")
    print(f"{len(results)} 件のスキルを集計しました（モード: {mode}）→ {out / 'inventory.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
