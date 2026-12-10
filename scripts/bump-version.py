#!/usr/bin/env python3
"""bump-version: 3つのプラグイン定義のバージョンをまとめて更新する。

使い方: python3 scripts/bump-version.py <新しいバージョン> [--dry-run]   例: 0.3.0
終了コード: 0=成功 / 2=エラー
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS = [".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "package.json"]
MARKETPLACE = ".claude-plugin/marketplace.json"


def versions() -> dict:
    """各ファイルの現在のバージョン。テストからも使う。"""
    found = {m: json.loads((ROOT / m).read_text(encoding="utf-8"))["version"] for m in MANIFESTS}
    market = json.loads((ROOT / MARKETPLACE).read_text(encoding="utf-8"))
    found[MARKETPLACE] = market["plugins"][0]["version"]
    return found


def set_version(path: Path, new: str, in_marketplace: bool) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    if in_marketplace:
        data["plugins"][0]["version"] = new
    else:
        data["version"] = new
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="新しいバージョン（例: 0.3.0）")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        print("バージョンは 0.3.0 のように 数字.数字.数字 で指定してください。", file=sys.stderr)
        return 2
    for relative, current in versions().items():
        print(f"{relative}: {current} → {args.version}")
        if not args.dry_run:
            set_version(ROOT / relative, args.version, relative == MARKETPLACE)
    print("CHANGELOG.md に今回の変更を書き足してください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
