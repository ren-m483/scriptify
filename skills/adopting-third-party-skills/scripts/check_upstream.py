#!/usr/bin/env python3
"""check_upstream: 自分用の版を作ったあとに、元のスキルが変わったかを確かめる。

fork_skill.py が残した UPSTREAM.json と、元のスキルの今のファイルを比べ、
変わった・増えた・消えたファイルを一覧にする。--diff を付けると SKILL.md の差分も出す。

使い方:
  python3 check_upstream.py <自分用の版のフォルダ> [...] [--diff] [--update]
  --update  確認が済んだら、記録を今の元のスキルに合わせる（次回からの比較の基準を更新する）
終了コード: 0=変化なし / 1=変化あり（内容を確かめる） / 2=エラー（元のスキルが見つからないなど）
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
from pathlib import Path

SKIP = {"__pycache__", ".DS_Store", "UPSTREAM.json"}


def file_hashes(folder: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not SKIP.intersection(path.parts):
            hashes[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def check(fork: Path, show_diff: bool, update: bool) -> int:
    record_path = fork / "UPSTREAM.json"
    if not record_path.is_file():
        print(f"{fork}: UPSTREAM.json がありません。\n→ fork_skill.py で作った自分用の版のフォルダを指定してください。", file=sys.stderr)
        return 2
    record = json.loads(record_path.read_text(encoding="utf-8"))
    upstream = Path(record["original_path"])
    if not (upstream / "SKILL.md").is_file():
        print(f"{fork.name}: 元のスキル（{upstream}）が見つかりません。\n→ 元のスキルが削除されたか、場所が変わった可能性があります。",
              file=sys.stderr)
        return 2
    before, now = record.get("files", {}), file_hashes(upstream)
    changed = sorted(p for p in set(before) & set(now) if before[p] != now[p])
    added, removed = sorted(set(now) - set(before)), sorted(set(before) - set(now))
    if not (changed or added or removed):
        print(f"{fork.name}: 元のスキル（{record['original_name']}）に変化はありません")
        return 0
    print(f"{fork.name}: 元のスキル（{record['original_name']}）が変わっています")
    for label, items in (("変わったファイル", changed), ("増えたファイル", added), ("消えたファイル", removed)):
        if items:
            print(f"  {label}: {', '.join(items)}")
    if show_diff and "SKILL.md" in changed:
        print("  SKILL.md の差分（元のスキルの今の内容と、自分用の版の比較）:")
        ours = (fork / "SKILL.md").read_text(encoding="utf-8", errors="replace").splitlines()
        theirs = (upstream / "SKILL.md").read_text(encoding="utf-8", errors="replace").splitlines()
        for line in difflib.unified_diff(ours, theirs, "自分用の版/SKILL.md", "元のスキル/SKILL.md", lineterm="", n=1):
            print("    " + line)
    if update:
        record["files"] = now
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print("  記録を今の元のスキルに合わせました（必要な変更を自分用の版に取り込んだあとに使ってください）")
        return 0
    print("  → 必要な変更を自分用の版に取り込んだら、--update で記録を更新してください。")
    return 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("forks", nargs="+", help="自分用の版のフォルダ")
    parser.add_argument("--diff", action="store_true", help="SKILL.md の差分も出す")
    parser.add_argument("--update", action="store_true", help="記録を今の元のスキルに合わせる")
    args = parser.parse_args()
    codes = [check(Path(f).expanduser(), args.diff, args.update) for f in args.forks]
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())
