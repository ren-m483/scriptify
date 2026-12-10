#!/usr/bin/env bash
# スキルの形式を確認する: frontmatterのname/description、nameとフォルダ名の一致、
# descriptionが "Use when" で始まること、開発用ファイルがskills/内にないこと。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
failed=0
for dir in "$ROOT"/skills/*/; do
  name=$(basename "$dir"); f="$dir/SKILL.md"
  [[ -f "$f" ]] || { echo "FAIL: $name has no SKILL.md" >&2; failed=1; continue; }
  grep -q "^name: $name$" "$f" || { echo "FAIL: $name: name does not match folder" >&2; failed=1; }
  grep -q "^description: Use when" "$f" || { echo "FAIL: $name: description must start with 'Use when'" >&2; failed=1; }
  grep -q "^license: " "$f" || { echo "FAIL: $name: frontmatter needs license" >&2; failed=1; }
  grep -q "^## 最後に書くこと" "$f" || { echo "FAIL: $name: needs a '## 最後に書くこと' section (unverified items and risks)" >&2; failed=1; }
done
found=$(find "$ROOT/skills" -type f \( -name 'CREATION-LOG.md' -o -name 'test-*' -o -name 'test_*' \) | sort)
[[ -n "$found" ]] && { echo "FAIL: dev files inside skills/:"$'\n'"$found" >&2; failed=1; }
((failed)) && exit 1
echo "PASS: skill layout"
