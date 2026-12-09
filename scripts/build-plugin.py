#!/usr/bin/env python3
"""build-plugin: Claude のアプリにアップロードできる scriptify.plugin を作る。

使い方: python3 scripts/build-plugin.py [--out dist/scriptify.plugin]
入っているもの: .claude-plugin/plugin.json、skills/、README.md、LICENSE、CHANGELOG.md
（テスト・CI・公開用スクリプトなど、使う人に不要なものは入れない）
終了コード: 0=成功 / 2=エラー
"""
import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = [".claude-plugin/plugin.json", "skills", "README.md", "LICENSE", "CHANGELOG.md"]
SKIP_PARTS = {"__pycache__", ".DS_Store"}


def files_to_pack():
    for entry in INCLUDE:
        path = ROOT / entry
        if path.is_file():
            yield path
        else:
            for file in sorted(path.rglob("*")):
                if file.is_file() and not SKIP_PARTS.intersection(file.parts):
                    yield file


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(ROOT / "dist" / "scriptify.plugin"), help="作るファイルの場所")
    args = parser.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files_to_pack():
            archive.write(file, file.relative_to(ROOT).as_posix())
            count += 1
    print(f"{count} 個のファイルを入れて {out} を作りました")
    return 0


if __name__ == "__main__":
    sys.exit(main())
