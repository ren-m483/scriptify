#!/usr/bin/env python3
"""set-owner: 公開前に YOUR_NAME を置き換える。

URL の中（YOUR_NAME/scriptify）は GitHub のユーザー名に、それ以外（作者名・著作権表示）は作者名に置き換える。

使い方: python3 scripts/set-owner.py --owner <GitHubのユーザー名> [--author <作者名>] [--dry-run]
        --author を省くと、作者名にもユーザー名を使う
終了コード: 0=成功 / 2=エラー
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", ".codex-plugin/plugin.json", "README.md", "LICENSE"]
PLACEHOLDER = "YOUR_NAME"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--owner", required=True, help="GitHubのユーザー名（例: taro-yamada）")
    parser.add_argument("--author", help="作者として表示する名前（ニックネーム可）。省くとユーザー名と同じ")
    parser.add_argument("--dry-run", action="store_true", help="置き換える件数だけ表示する")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", args.owner):
        print("GitHubのユーザー名は英数字とハイフン（39文字以内）で指定してください。", file=sys.stderr)
        return 2
    author = (args.author or args.owner).strip()
    if not author or "\n" in author:
        print("作者名を1行で指定してください。", file=sys.stderr)
        return 2
    total = 0
    for relative in TARGETS:
        path = ROOT / relative
        text = path.read_text(encoding="utf-8")
        count = text.count(PLACEHOLDER)
        total += count
        if count and not args.dry_run:
            text = re.sub(rf"{PLACEHOLDER}(?=/)", args.owner, text)  # URL の中はユーザー名
            path.write_text(text.replace(PLACEHOLDER, author), encoding="utf-8")
        print(f"{relative}: {count} 件")
    verb = "置き換えます" if args.dry_run else "置き換えました"
    print(f"{'[dry-run] ' if args.dry_run else ''}合計 {total} 件を{verb}（URL: {args.owner} / 作者名: {author}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
