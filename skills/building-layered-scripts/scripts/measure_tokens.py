#!/usr/bin/env python3
"""measure_tokens: SKILL.md をスクリプト化版に置き換えた効果を、推定トークンで示す。

使い方:
  python3 measure_tokens.py <スキルのフォルダ> [--uses-per-month N] [--json]
  python3 measure_tokens.py --old SKILL.old.md --new SKILL.md [--uses-per-month N]
  python3 measure_tokens.py --old a/SKILL.md b/SKILL.md --new SKILL.md   （複数のスキルを1つにまとめた場合は合計で比べる）
  （フォルダを指定すると、中の SKILL.old.md と SKILL.md を比べる）

出力: 常時（description）と使用時（本文）の推定トークンの新旧と差。
      --uses-per-month を付けると、月あたりの推定削減量（使用時の差 × 回数）も出す。
      回数は scan_skills.py --usage-days 30 の「利用回数」を使うとよい。
終了コード: 0=成功 / 2=エラー

制限: スクリプト化による最大の削減（AIが手順を考えてツールを何度も呼ぶ分）は、SKILL.md の比較では測れない。
      新旧のスキルに同じ依頼をして使用量を比べる測定と併用すること。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path



def est_tokens(text: str) -> int:
    """おおよそのトークン数（UTF-8のバイト数 ÷ 4）。scan_skills.py と同じ式。"""
    return -(-len(text.encode("utf-8")) // 4) if text else 0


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


def split(text: str) -> tuple[str, str]:
    """(description, 本文) に分ける。scan_skills.py と同じ読み方。"""
    match = FRONTMATTER.match(text)
    if not match:
        return "", text
    return parse_frontmatter(match.group(1)).get("description", ""), text[match.end():]


def measure(old_paths: Path | list[Path], new_path: Path, uses: int | None) -> dict:
    old_paths = [old_paths] if isinstance(old_paths, Path) else list(old_paths)
    old_parts = [split(path.read_text(encoding="utf-8")) for path in old_paths]
    new_description, new_body = split(new_path.read_text(encoding="utf-8"))
    report = {
        "old": ", ".join(map(str, old_paths)), "new": str(new_path),
        "description_old": sum(est_tokens(d) for d, _ in old_parts), "description_new": est_tokens(new_description),
        "body_old": sum(est_tokens(b) for _, b in old_parts), "body_new": est_tokens(new_body),
    }
    report["description_saved"] = report["description_old"] - report["description_new"]
    report["body_saved"] = report["body_old"] - report["body_new"]
    report["uses_per_month"] = uses
    report["monthly_saved"] = report["body_saved"] * uses if uses is not None else None
    return report


def _change(saved: int) -> str:
    return f"{saved:,} 減" if saved >= 0 else f"{-saved:,} 増"


def print_report(r: dict) -> None:
    print(f"比較: {r['old']} → {r['new']}")
    print(f"常時（description）: {r['description_old']:,} → {r['description_new']:,}（{_change(r['description_saved'])}）")
    print(f"使用時（本文）    : {r['body_old']:,} → {r['body_new']:,}（{_change(r['body_saved'])}）")
    if r["monthly_saved"] is not None:
        print(f"月あたりの推定削減: {r['monthly_saved']:,} トークン（使用時の差 × {r['uses_per_month']} 回）")
    print("※ 推定値。AIがツールを何度も呼んでいた分の削減は含まない。新旧で同じ依頼をして比べる測定と併用してください。")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", help="SKILL.old.md と SKILL.md があるスキルのフォルダ")
    parser.add_argument("--old", nargs="+", help="置き換え前の SKILL.md（複数可）")
    parser.add_argument("--new", help="置き換え後の SKILL.md")
    parser.add_argument("--uses-per-month", type=int, help="月あたりの利用回数（scan_skills.py --usage-days 30 の値など）")
    parser.add_argument("--json", action="store_true", help="結果をJSONで出す")
    args = parser.parse_args()
    if args.folder:
        old_path, new_path = [Path(args.folder) / "SKILL.old.md"], Path(args.folder) / "SKILL.md"
    elif args.old and args.new:
        old_path, new_path = [Path(p) for p in args.old], Path(args.new)
    else:
        print("スキルのフォルダか、--old と --new を指定してください。", file=sys.stderr)
        return 2
    for path in (*old_path, new_path):
        if not path.is_file():
            print(f"{path} が見つかりません。\n→ 置き換え前のファイルは SKILL.old.md として残しておく決まりです（building-layered-scripts）。",
                  file=sys.stderr)
            return 2
    report = measure(old_path, new_path, args.uses_per_month)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
