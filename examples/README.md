# Examples

| 例 | 内容 |
|---|---|
| [git-workspace/](git-workspace/) | 他の人のスキル2つ（superpowers の using-git-worktrees・finishing-a-development-branch）を、棚卸し → 設計 → 計画 → 実装まで通しで行った例。数字は実測 |
| [テレワーク開始メール](../skills/designing-layered-scripts/references/example-telework-mail.md) | L0〜L4（定期実行あり）の多層構成の設計例 |

## git-workspace

| 段階 | ファイル |
|---|---|
| 棚卸し報告 | [../skills/auditing-skills-for-scripts/references/example-audit-report.md](../skills/auditing-skills-for-scripts/references/example-audit-report.md) |
| 詳細設計書 | [git-workspace/docs/design.md](git-workspace/docs/design.md) |
| 実装計画書 | [git-workspace/docs/plan.md](git-workspace/docs/plan.md) |
| スクリプト | [git-workspace/tool/](git-workspace/tool/)（テスト14件、規約チェック エラー0・警告0） |
| 新しい SKILL.md | [git-workspace/skill/SKILL.md](git-workspace/skill/SKILL.md) |

効果（measure_tokens.py）：使用時に読む量 3,549 → 371 トークン、常に読む量 75 → 43 トークン。

## 骨組みの生成

```bash
python3 skills/building-layered-scripts/scripts/scaffold_layers.py \
  --name telework-mail --steps build_mail,draft_outlook:os,check_notify --os win,mac --out ./telework-mail
python3 skills/building-layered-scripts/scripts/check_conventions.py ./telework-mail
```
