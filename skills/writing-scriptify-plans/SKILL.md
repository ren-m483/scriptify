---
name: writing-scriptify-plans
description: Use when a layered-script design document has been approved and the work needs an implementation plan with ordered, testable tasks, migration and rollback steps ("実装計画書", "スクリプト化の計画").
license: MIT
---

# Writing Scriptify Plans

## Overview

承認済みの詳細設計書から、**実装計画書**を作る。設計書を読んでいない人でも、計画書だけで下の層から順に作れる状態にする。

**開始時に宣言する：**「writing-scriptify-plans スキルで、{{スキル名}} の実装計画書を作ります。」

## Checklist

1. **設計書を読む** — `docs/scriptify/specs/` の該当ファイル。未承認なら止めて確認する
2. **作業を分割する** — 1作業＝単体で確認できる成果物1つ。L0 → L1 → L2 → L3 → L4 → SKILL.md置き換えの順
3. **各作業に確認方法を書く** — 実行するコマンドと期待する出力・終了コード、部品のテスト、`check_conventions.py` のエラー0件
4. **テスト計画を書く** — 単体・異常系・結合・新旧比較（トークン量を含む）・規約・利用者に見せる文言
5. **リファクタリングの方針を書く** — 機能の完成後に別の作業として行い、外から見える約束（終了コード・中間ファイル・設定キー・引数）は変えない
6. **移行と切り戻しを書く** — 旧SKILL.mdは `SKILL.old.md` として残す
7. **効果測定の方法を書く**
8. **保存する** — `docs/scriptify/plans/YYYY-MM-DD-<スキル名>-plan.md`

テンプレートは `templates/implementation-plan.md`。

## Plan Header

計画書は必ずこの見出しで始める。

```markdown
# {{スキル名}} スクリプト化 実装計画書

> **For agentic workers:** REQUIRED SUB-SKILL: building-layered-scripts を使い、作業を1つずつ実装・確認する。進捗はチェックボックス（`- [ ]`）で管理する。

**Goal:** {{1文}}
**Design:** {{設計書のパス}}
**Runtime:** {{OS / 言語 / 主なライブラリ}}
```

## 最後に書くこと

計画書の末尾と、ユーザーへの返答の最後に、次の1〜2行を必ず書く。

- 確かめていないこと（例：計画に入れたが試していない確認方法）
- ユーザーが知っておくべきリスク（例：切り戻しが必要になる作業、定期実行の登録）

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「全部作ってから最後にテストすればいい」 | 層ごとに確認しないと、どこで壊れたか分からない |
| 「定期実行もすぐ登録しよう」 | 手動実行で数日問題がないことを確認してから |
| 「旧SKILL.mdは消していい」 | 切り戻せるように残す |

## 次のステップ

**REQUIRED NEXT SKILL:** ユーザーが実装を了承したら building-layered-scripts を使う。
