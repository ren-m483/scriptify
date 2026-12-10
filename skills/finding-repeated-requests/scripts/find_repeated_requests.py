#!/usr/bin/env python3
"""find_repeated_requests: 会話の記録から、何度も同じように頼んでいる依頼をまとめる。

Claude Code の会話記録（~/.claude/projects/ の .jsonl）から、利用者が書いた依頼だけを取り出し、
言い回しが似ているものをまとめて、回数の多い順に並べる。AIの返答やツールの結果は読まない。
結果は手元のファイルに書くだけで、どこにも送らない。

使い方:
  python3 find_repeated_requests.py [--days 60] [--min-count 3] [--out repeated-requests.md]
                                    [--root ~/.claude/projects] [--redact]
  --redact  代表の文の中のメールアドレス・URL・数字・パスを伏せ字にする
終了コード: 0=成功 / 1=会話の記録が見つからない（Codex など、未対応の形式を含む） / 2=エラー
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

MAX_MESSAGES = 3000          # 計算量を抑えるため、新しいものからこの件数まで比べる
MIN_LENGTH = 8               # これより短い依頼（「OK」「続けて」など）は数えない
SIMILARITY = 0.45            # この値以上似ていれば同じ依頼とみなす（0〜1）
EXCERPT = 60

URL = re.compile(r"https?://\S+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PATH = re.compile(r"(?:[A-Za-z]:\\|/|~/)[\w./\\-]+")
NUMBER = re.compile(r"\d+")
WORD = re.compile(r"[a-z0-9_]+|[぀-ヿ一-鿿ｦ-ﾟ]+")


def user_texts(record: dict) -> list[str]:
    """1行の記録から、利用者が書いた依頼の文だけを返す。ツールの結果やシステムの差し込みは除く。"""
    if record.get("type") != "user" or record.get("isMeta"):
        return []
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        texts = [content]
    elif isinstance(content, list):
        texts = [item.get("text", "") for item in content if isinstance(item, dict) and item.get("type") == "text"]
    else:
        return []
    return [t.strip() for t in texts if len(t.strip()) >= MIN_LENGTH and not t.lstrip().startswith(("<", "Caveat:"))]


def load_requests(root: Path, days: int) -> list[tuple[datetime.datetime, str, str]]:
    """(時刻, 会話のID, 依頼の文) の一覧。新しい順。"""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    requests = []
    for path in root.rglob("*.jsonl"):
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"user"' not in line:
                        continue
                    try:
                        record = json.loads(line)
                        stamp = datetime.datetime.fromisoformat(str(record.get("timestamp", "")).replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
                    if stamp < cutoff:
                        continue
                    for text in user_texts(record):
                        requests.append((stamp, str(record.get("sessionId", path.stem)), text))
        except OSError:
            continue
    requests.sort(key=lambda r: r[0], reverse=True)
    return requests[:MAX_MESSAGES]


def normalize(text: str) -> str:
    text = URL.sub(" url ", text.lower())
    text = EMAIL.sub(" email ", text)
    text = PATH.sub(" path ", text)
    return NUMBER.sub("0", text)


def features(text: str) -> set[str]:
    """比べるための特徴。英語は単語、日本語は区切りがないため2文字ずつの並び。"""
    result = set()
    for token in WORD.findall(normalize(text)):
        if token.isascii():
            result.add(token)
        else:
            result.update(token[i:i + 2] for i in range(max(1, len(token) - 1)))
    return result


def similarity(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def group(requests: list[tuple[datetime.datetime, str, str]]) -> list[dict]:
    """似ている依頼をまとめる（先に出てきたものを代表にして、似ているものを順に加える）。"""
    groups: list[dict] = []
    for stamp, session, text in requests:
        feats = features(text)
        best = max(groups, key=lambda g: similarity(feats, g["features"]), default=None)
        if best is not None and similarity(feats, best["features"]) >= SIMILARITY:
            best["count"] += 1
            best["sessions"].add(session)
            best["first"] = min(best["first"], stamp)
        else:
            groups.append({"features": feats, "example": text, "count": 1, "sessions": {session}, "first": stamp, "last": stamp})
    return groups


def excerpt(text: str, redact: bool) -> str:
    if redact:
        text = NUMBER.sub("0", PATH.sub("<パス>", EMAIL.sub("<メール>", URL.sub("<URL>", text))))
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT else text[: EXCERPT - 1] + "…"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=60, help="さかのぼる日数（既定: 60）")
    parser.add_argument("--min-count", type=int, default=3, help="この回数以上の依頼だけを載せる（既定: 3）")
    parser.add_argument("--out", default="repeated-requests.md", help="結果を書くファイル")
    parser.add_argument("--root", default="~/.claude/projects", help="会話の記録の場所")
    parser.add_argument("--redact", action="store_true", help="代表の文のメール・URL・数字・パスを伏せ字にする")
    args = parser.parse_args()

    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"会話の記録が見つかりません: {root}\n→ Claude Code の会話記録が対象です（Codex の記録には未対応）。", file=sys.stderr)
        return 1
    requests = load_requests(root, args.days)
    groups = sorted((g for g in group(requests) if g["count"] >= args.min_count), key=lambda g: (-g["count"], -len(g["sessions"])))
    lines = [
        "# 繰り返している依頼",
        "",
        f"- 対象: 直近 {args.days} 日の依頼 {len(requests)} 件（Claude Code の会話記録）",
        f"- {args.min_count} 回以上の依頼のまとまり: {len(groups)} 件",
        "- 代表の文は、そのまとまりで最も新しい依頼の先頭部分。回数は、言い回しが似ている依頼の数",
        "",
        "| # | 回数 | 会話の数 | 期間 | 代表の文 |",
        "|---:|---:|---:|---|---|",
    ]
    for i, g in enumerate(groups, 1):
        period = f"{g['first']:%m/%d}〜{g['last']:%m/%d}"
        lines.append(f"| {i} | {g['count']} | {len(g['sessions'])} | {period} | {excerpt(g['example'], args.redact).replace('|', '／')} |")
    if not groups:
        lines.append(f"| - | | | | {args.min_count} 回以上の依頼は見つかりませんでした。--min-count や --days を変えて試せます |")
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"依頼 {len(requests)} 件から、{args.min_count} 回以上のまとまりを {len(groups)} 件見つけました → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
