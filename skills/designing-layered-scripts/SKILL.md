---
name: designing-layered-scripts
description: Use when a skill or recurring agent workflow has been chosen for scriptification and needs a detailed design before any code is written — splitting it into config, single-purpose parts, check/notify, run-all and scheduler layers ("詳細設計書", "多重構造のスクリプト", "スクリプト化の設計").
license: MIT
---

# Designing Layered Scripts

## Overview

スクリプト化するスキル1つについて、多層構造（L0〜L4）の**詳細設計書**を作る。コードはまだ書かない。

**開始時に宣言する：**「designing-layered-scripts スキルで、{{スキル名}} の詳細設計書を作ります。」

## Checklist

1. **入力をそろえる** — 監査報告（`docs/scriptify/*-audit.md`）の該当行と、対象スキルのSKILL.md・付属ファイル
2. **As-Isを書く** — 現在の工程と S / H / A の判定（監査結果をそのまま使い、足りない分だけ読む）
3. **層の標準と規約を読む** — `references/layered-architecture.md` と、`../building-layered-scripts/references/coding-standards.md` の §2 命名規則・§4 ユーザーファースト設計
4. **To-Beを決める** — フォルダ構成、L0〜L4の各ファイル、層の間でやり取りするファイル、AIに残す工程
5. **部品ごとの仕様を書く** — 入力・出力（サンプル付き）・終了コード・dry-run・エラー処理。ファイル名と関数名は命名規則どおりに決める
6. **利用者に見せる文言を決める** — 成功・要確認・エラーの表示と通知の文面を、「何が起きたか＋どうすればよいか＋どこを直すか」で書く
7. **技術要件とリスクを書く** — 確認できないものは「要確認」
8. **新しいSKILL.md（短い版）の案を書く**
9. **保存してユーザーに確認する** — `docs/scriptify/specs/YYYY-MM-DD-<スキル名>-design.md`

テンプレートは `templates/detailed-design.md`。具体例が必要なときだけ `references/example-telework-mail.md` を読む。

## Layers at a Glance

```
L4 定期実行     scheduler/         L3を呼ぶだけ（登録・解除をセットで）
L3 一括実行     run_all            L1→L2を順に呼ぶ。--dry-run / --from / --execute
L2 検証・通知   NN_check_*         ルールでチェック。問題があれば止めて報告
L1 部品        NN_動詞_対象       1本1役割。単体で実行・テストできる（共通処理は common.py）
L0 設定・素材   config/ templates/ 利用者がコードを触らず直せる場所
```

## Design Rules

- 変わりやすい値はすべてL0に置く
- 部品の名前は `NN_動詞_対象`（例：`01_build_mail`）、L2は `check` で始める
- 設定の読み込み・ログ・エラー表示・通知は共通部品 `common.py` にまとめる
- 層の間はファイル（`work/NN_*.json`）でやり取りする
- 終了コード：0＝成功、1＝人の確認が必要、2＝エラー
- OSに依存する部品はファイル名で分ける（`_win` / `_mac`）
- 元に戻せない操作は独立した部品にし、既定で無効（`--execute` でのみ実行）
- AIに残す工程（H）は、入力ファイル・書く内容・出力ファイルを明記した「AI担当の工程」として番号に入れる

## 最後に書くこと

設計書の末尾と、ユーザーへの返答の最後に、次の1〜2行を必ず書く。

- 確かめていないこと（例：「要確認」のまま残した技術要件、実機で試していない操作）
- ユーザーが知っておくべきリスク（例：元に戻せない操作、OSやアプリの版への依存）

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「1本のスクリプトにまとめた方が簡単」 | 修正しにくく、途中から再実行できない。1本1役割にする |
| 「設定はコードに直接書けばいい」 | 利用者が直せなくなる。L0に出す |
| 「チェックは後で足せばいい」 | L2がないと、間違った下書きや通知がそのまま出る |
| 「エラーの文言は実装のときに考える」 | 利用者が読む文言は仕様の一部。設計書に書く |
| 「設計しながら実装も進めよう」 | このスキルでは設計だけ。実装は計画書の後 |

## 次のステップ

**REQUIRED NEXT SKILL:** ユーザーが設計書を承認したら writing-scriptify-plans を使う。
