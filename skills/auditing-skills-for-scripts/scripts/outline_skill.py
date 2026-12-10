#!/usr/bin/env python3
"""outline_skill: スキルの骨組み（見出し・番号つきの手順・コマンド・付属ファイル）だけを抜き出す。

本文を全部読む前に、工程の分け方の見当をつけるために使う（トークンの節約）。
判定に必要な部分だけ、あとで本文の該当箇所を読む。

使い方:
  python3 outline_skill.py <スキル名またはSKILL.mdのパス> [...] [--inventory scriptify-report/inventory.json]
  スキル名は inventory.json の qualified_name（例: superpowers:using-git-worktrees）で指定する
終了コード: 0=成功 / 2=見つからない
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_profile import CODE_FENCE, COMMAND_LANGS, split_frontmatter  # noqa: E402

HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
STEP = re.compile(r"^\s*(\d+[.)]|Step\s*\d+|ステップ\s*\d+|手順\s*\d+)\s*(.*)$", re.I)
MAX_TEXT = 90


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def outline(skill_md: Path) -> str:
    meta, body = split_frontmatter(skill_md.read_text(encoding="utf-8", errors="replace"))
    fences = {m.start(): m for m in CODE_FENCE.finditer(body)}
    lines = [f"## {meta.get('name', skill_md.parent.name)}（{skill_md}）", ""]
    in_fence = False
    offset = 0
    for raw in body.splitlines(keepends=True):
        line = raw.rstrip("\n")
        match_fence = fences.get(offset)
        offset += len(raw)
        if match_fence is not None:
            in_fence = True
            lang, code = match_fence.group(1).lower(), match_fence.group(2)
            code_lines = [c for c in code.splitlines() if c.strip()]
            if lang in COMMAND_LANGS and code_lines:
                lines.append(f"    $ {short(code_lines[0])}" + (f"  （ほか {len(code_lines) - 1} 行）" if len(code_lines) > 1 else ""))
            elif code_lines:
                lines.append(f"    [{lang or '出力例'} {len(code_lines)} 行]")
            continue
        if in_fence:
            if line.strip().startswith("```"):
                in_fence = False
            continue
        heading = HEADING.match(line)
        if heading:
            lines.append(f"{'  ' * (len(heading.group(1)) - 1)}{heading.group(2).strip()}")
            continue
        step = STEP.match(line)
        if step:
            lines.append(f"    {step.group(1)} {short(step.group(2))}")
    extras = []
    for folder in ("scripts", "references", "templates"):
        path = skill_md.parent / folder
        if path.is_dir():
            extras.append(f"{folder}/: {', '.join(sorted(p.name for p in path.iterdir())[:12])}")
    return "\n".join(lines + ([""] + extras if extras else [])) + "\n"


def resolve(target: str, inventory: Path) -> Path | None:
    path = Path(target)
    if path.is_file():
        return path
    if path.is_dir() and (path / "SKILL.md").is_file():
        return path / "SKILL.md"
    try:
        for record in json.loads(inventory.read_text(encoding="utf-8")):
            if target in (record.get("qualified_name"), record.get("name")):
                return Path(record["path"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="+", help="スキル名（qualified_name）または SKILL.md のパス")
    parser.add_argument("--inventory", default="scriptify-report/inventory.json", help="scan_skills.py の出力")
    args = parser.parse_args()
    missing = []
    for target in args.targets:
        skill_md = resolve(target, Path(args.inventory))
        if skill_md is None:
            missing.append(target)
            continue
        print(outline(skill_md))
    if missing:
        print(f"見つかりませんでした: {', '.join(missing)}\n→ スキル名は inventory.json の qualified_name で指定してください。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
