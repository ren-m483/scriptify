#!/usr/bin/env python3
"""fork_skill: 他の人のスキルを、自分用の版として別名で複製する。

元のスキルのフォルダをまるごと複製し、名前を変え、出どころの記録（UPSTREAM.json）と
帰属の表示（ATTRIBUTION.md、元のライセンスファイル）を残す。Claude のアプリにアップロードできる zip も作る。

使い方:
  python3 fork_skill.py <元のスキル（SKILL.mdのパス・フォルダ・qualified_name）> --name <新しい名前>
                        [--dest 置き場所] [--inventory scriptify-report/inventory.json] [--license-checked] [--dry-run]
  --dest の既定は ~/.claude/skills（Claude Code の個人スキルの場所）
終了コード: 0=成功 / 1=確認が必要（ライセンス） / 2=エラー
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FRONTMATTER_NAME = re.compile(r"^(name:\s*).*$", re.M)
LICENSE_FILES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING")
RESTRICTIVE = re.compile(r"proprietary|all rights reserved|not licensed|no license", re.I)
SKIP = {"__pycache__", ".DS_Store", "UPSTREAM.json"}


def file_hashes(folder: Path) -> dict[str, str]:
    """フォルダ内の各ファイルの SHA-256（相対パス → ハッシュ）。元のスキルの変化を見つけるために記録する。"""
    hashes = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not SKIP.intersection(path.parts):
            hashes[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def find_license(skill_dir: Path) -> tuple[Path | None, str]:
    """スキルのフォルダか、その上のプラグインのフォルダにあるライセンスファイルと、その本文の先頭。"""
    for folder in [skill_dir, *list(skill_dir.parents)[:4]]:
        for name in LICENSE_FILES:
            path = folder / name
            if path.is_file():
                return path, path.read_text(encoding="utf-8", errors="replace")[:2000]
    return None, ""


def frontmatter_license(skill_md: Path) -> str:
    match = re.search(r"^license:\s*(.*)$", skill_md.read_text(encoding="utf-8", errors="replace")[:3000], re.M)
    return match.group(1).strip() if match else ""


def resolve(target: str, inventory: Path) -> tuple[Path | None, dict]:
    path = Path(target).expanduser()
    if path.is_file():
        return path, {}
    if path.is_dir() and (path / "SKILL.md").is_file():
        return path / "SKILL.md", {}
    try:
        for record in json.loads(inventory.read_text(encoding="utf-8")):
            if target in (record.get("qualified_name"), record.get("name")):
                return Path(record["path"]), record
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None, {}


def write_zip(folder: Path) -> Path:
    """フォルダそのものを最上位に入れた zip（Claude のアプリは <名前>/SKILL.md の形を求める）。"""
    archive = folder.parent / f"{folder.name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                zf.write(path, Path(folder.name, path.relative_to(folder)).as_posix())
    return archive


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="元のスキル（SKILL.md のパス、フォルダ、または inventory.json の qualified_name）")
    parser.add_argument("--name", required=True, help="新しい名前（英小文字とハイフン。例: my-git-workspace）")
    parser.add_argument("--dest", default="~/.claude/skills", help="置き場所のフォルダ（既定: ~/.claude/skills）")
    parser.add_argument("--inventory", default="scriptify-report/inventory.json", help="scan_skills.py の出力")
    parser.add_argument("--license-checked", action="store_true", help="ライセンスを読み、自分用に改変してよいことを確認した")
    parser.add_argument("--dry-run", action="store_true", help="何をするかだけ表示する")
    args = parser.parse_args()

    if not NAME.match(args.name):
        print("新しい名前は英小文字・数字・ハイフンにしてください（例: my-git-workspace）。", file=sys.stderr)
        return 2
    skill_md, record = resolve(args.source, Path(args.inventory))
    if skill_md is None:
        print(f"元のスキルが見つかりません: {args.source}\n→ SKILL.md のパスか、inventory.json の qualified_name で指定してください。",
              file=sys.stderr)
        return 2
    source_dir = skill_md.parent
    dest = Path(args.dest).expanduser() / args.name
    if dest.exists():
        print(f"{dest} はすでにあります。\n→ 別の名前にするか、古いフォルダを片付けてから実行してください。", file=sys.stderr)
        return 2

    license_path, license_head = find_license(source_dir)
    license_label = frontmatter_license(skill_md) or (license_path.name if license_path else "")
    restrictive = bool(RESTRICTIVE.search(license_label + " " + license_head))
    if (restrictive or not license_path) and not args.license_checked:
        reason = "改変や複製を制限するライセンスのようです" if restrictive else "ライセンスファイルが見つかりません"
        print(f"{reason}（{license_path or 'なし'}）。")
        print("→ ライセンスを読み、自分用に改変して使ってよいことを確かめてから、--license-checked を付けて実行してください。")
        return 1

    print(f"元のスキル: {source_dir}")
    print(f"自分用の版: {dest}（名前: {args.name}）")
    print(f"ライセンス: {license_path or '（ファイルなし）'}")
    if args.dry_run:
        print("[dry-run] 複製はしていません")
        return 0

    shutil.copytree(source_dir, dest, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    new_skill_md = dest / "SKILL.md"
    text = new_skill_md.read_text(encoding="utf-8")
    new_skill_md.write_text(FRONTMATTER_NAME.sub(lambda m: m.group(1) + args.name, text, count=1), encoding="utf-8")
    if license_path and not (dest / license_path.name).exists():
        shutil.copy2(license_path, dest / license_path.name)
    original_name = record.get("qualified_name") or source_dir.name
    upstream = {
        "original_name": original_name,
        "original_path": str(source_dir),
        "owner": record.get("owner", ""),
        "license_file": license_path.name if license_path else "",
        "forked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "files": file_hashes(source_dir),
    }
    (dest / "UPSTREAM.json").write_text(json.dumps(upstream, ensure_ascii=False, indent=2), encoding="utf-8")
    (dest / "ATTRIBUTION.md").write_text(
        f"# 出どころ\n\nこのスキルは「{original_name}」（作者: {record.get('owner') or '元のスキルを参照'}）を元にした自分用の版です。\n"
        f"元のライセンス: {license_path.name if license_path else '（ファイルなし）'}\n"
        f"元の場所: {source_dir}\n複製した日時: {upstream['forked_at']}\n\n"
        "元のスキルの変化は check_upstream.py で確かめられます。\n", encoding="utf-8")
    archive = write_zip(dest)
    print(f"作成しました: {dest}")
    print(f"アップロード用: {archive}（Claude のアプリでは カスタマイズ → スキル からアップロード）")
    print("→ 次に、元のスキルをオフにしてください（同じ場面で両方が呼ばれないように）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
