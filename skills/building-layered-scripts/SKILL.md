---
name: building-layered-scripts
description: Use when executing an approved scriptify implementation plan, writing or refactoring the parts of a layered (L0-L4) script tool, or checking such scripts against naming, comment and user-facing message conventions ("スクリプトを実装", "計画書どおりに作る", "規約チェック", "リファクタリング").
license: MIT
---

# Building Layered Scripts

## Overview

実装計画書に沿って、下の層から1つずつ作り、**規約チェックと動作確認が通ってから**次に進む。

**開始時に宣言する：**「building-layered-scripts スキルで、計画書に沿って実装します。」

`<このスキルのフォルダ>` は、このスキルを読み込んだときに示されるスキルのフォルダ（Base directory）を指す。スクリプトはそこからの絶対パスで実行する。

## Checklist

1. **計画書を読む** — `docs/scriptify/plans/` の該当ファイル。ユーザーの了承がなければ始めない
2. **規約を読む** — `references/coding-standards.md`。命名（§2）、コメント（§3）、ユーザーファースト（§4）は必ず読む
3. **骨組みを生成する** — 手で作らず、スクリプトで作る

   ```bash
   python3 "<このスキルのフォルダ>/scripts/scaffold_layers.py" \
     --name <ツール名> --steps <動詞_対象>,<アプリ操作の工程>:os,check_<対象> --os win,mac --out <出力先>
   ```
   共通部品 `common.py`、各部品、テストのひな形、`config/README.md`、定期実行の登録ファイルができる。既存のファイルは上書きしない。
4. **部品を1つずつ実装する** — 作業ごとに次の3つを行い、すべて通ってから計画書にチェックを付ける
   - 計画書の確認コマンドを実行して、出力と終了コードを見る
   - その部品のテスト（`tests/test_NN_*.py`）を書いて実行する
   - `python3 "<このスキルのフォルダ>/scripts/check_conventions.py" <出力先>` でエラー0件
5. **dry-runで全体を確認する** — `run_all.py --dry-run`
6. **完成前チェック** — `check_conventions.py <出力先> --strict`（TODO(scriptify) の残りもエラー）と、`references/coding-standards.md` §7 のレビュー用チェックリスト
7. **本番実行はユーザーと一緒に** — 元に戻せない操作を含む場合は、まず `--execute` なしで実行して確認モードの表示を見せ、了承を得てから `--execute` を付ける
8. **定期実行を登録する（必要な場合）** — 手動実行で数日問題がないことを確かめてから。時刻と曜日は `config/settings.json` の `run_at_hhmm`・`run_on_weekdays`。まず `-DryRun`（Mac は `--dry-run`）で登録内容を見せる。既定は `--execute` なしで登録し、送信まで自動にするのは利用者が明示したときだけ
9. **SKILL.mdを置き換える** — 旧版は `SKILL.old.md` として残す
10. **効果を測る** — `python3 "<このスキルのフォルダ>/scripts/measure_tokens.py" <スキルのフォルダ> --uses-per-month <回数>` で読み込み量の差と月あたりの推定削減量を出す（回数は scan_skills.py の利用回数）。あわせて同じ依頼を新旧で実行し、使用量と結果を比べて報告する

## Writing Messages

画面・通知・エラーの文言は、利用者が次に何をすればよいか分かるように書く（規約 §4）。

```python
raise common.UserError(
    "宛先が設定されていません。",                                          # 何が起きたか
    "config/settings.json の mail_to にメールアドレスを入れてください。",     # どうすればよいか・どこを直すか
)
```

## Safety Helpers

元に戻せない操作・2回実行・日付は、`common.py` の関数で扱う（規約 R8・R9・R13）。

```python
if common.already_done("draft") and not args.rerun:
    print("今日の下書きは作成済みです。やり直すときは --rerun を付けてください。")
    return common.EXIT_OK
if not common.confirm_execute(args, "Outlookで下書きを作成"):
    return common.EXIT_OK
...
common.mark_done("draft")
```

## Refactoring

関数が40行、ファイルが200行を超えた、同じ処理が2つの部品にある、といった警告が出たら、規約 §5 の手順で直す。
**リファクタリングと機能の変更を同じ作業に混ぜない。** 終了コード、中間ファイルの形式、設定のキー、引数は変えない。

## 最後に書くこと

実装の報告の最後に、次の1〜2行を必ず書く。

- 確かめていないこと（例：実機の Windows・Mac で動かしていない部品、`--execute` での本番実行）
- ユーザーが知っておくべきリスク（例：残った `TODO(scriptify)`、規約チェックの警告、測定した削減量と見積もりの差）

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「たぶん動くので確認は省略」 | 確認コマンドの出力と、規約チェックのエラー0件を見るまで完了にしない |
| 「骨組みは自分で書いた方が早い」 | 生成スクリプトを使う方がトークンも少なく、規約にもそろう |
| 「設定の読み込みやログをこの部品にも書こう」 | `common.py` を使う。同じ処理を書き直さない |
| 「エラーはスタックトレースを出せば分かる」 | 利用者には「何が起きたか＋どうすればよいか」。詳細はログへ |
| 「ついでにここも直しておこう」 | リファクタリングと機能変更は分ける |
| 「テストのために一度送信してみよう」 | 送信・削除などは `--execute` とユーザーの確認がそろうまで実行しない |
| 「パスワードを設定ファイルに書けば動く」 | OSの資格情報ストアか環境変数を使う |
