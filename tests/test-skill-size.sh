#!/usr/bin/env bash
# 各SKILL.mdが20,000バイト未満であることを確認する。
# 圧縮後に再添付されるスキルは約20,000文字で切られるため、常に必要でない内容は references/ に移す。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIMIT=20000
failed=0
for f in "$ROOT"/skills/*/SKILL.md; do
  size=$(wc -c <"$f" | tr -d ' ')
  if ((size >= LIMIT)); then echo "FAIL: ${f#"$ROOT"/} is $size bytes" >&2; failed=1; fi
done
((failed)) && exit 1
echo "PASS: every SKILL.md is under $LIMIT bytes"
