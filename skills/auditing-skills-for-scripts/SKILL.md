---
name: auditing-skills-for-scripts
description: Use when an agent's installed skills (Claude, Codex, or repo-local) cost too many tokens, repeat the same deterministic steps every run, the user asks to inventory skills and find what can become scripts, or asks for a recurring audit ("スキルを棚卸し", "スクリプト化できるか調査", "Skillsのトークン削減", "定期的に棚卸し").
argument-hint: "[quick|standard|deep]"
license: MIT
---

# Auditing Skills for Scripts

## Overview

Skillsの中で、AIが毎回手順書を読んで実行している「決まった処理」を見つけ、スクリプト化の候補として提案する。

**中心原則：AIにしかできない判断・文章生成だけをAIに残し、それ以外はスクリプトに任せる。棚卸しそのものも、AIが本文を読み回らずにスクリプトに任せる。**

**開始時に宣言する：**「auditing-skills-for-scripts スキルで、スキルの棚卸しとスクリプト化の判定を行います。」

`<このスキルのフォルダ>` は、このスキルを読み込んだときに示されるスキルのフォルダ（Base directory）を指す。スクリプトはそこからの絶対パスで実行する。

## Checklist

各項目をタスクとして作り、順に完了させる。

1. **対象を確定する** — 対象エージェント（既定は見つかったすべて）、実行OS、モード、利用回数を数えるか。不明な点は既定値で進め、報告に書く
2. **棚卸しスクリプトを実行する** — SKILL.md を自分で読み回らない
3. **持ち主で分ける** — 表の「持ち主」「書き換え」を見る。書き換えが「できない」スキルは、自分用の版を作るかどうかを提案に書く
4. **骨組みを見る** — 表の候補ごとに `outline_skill.py` を実行する。本文全体は読まない
5. **工程に分解して判定する** — 骨組みから工程を分け、S / H / A を判定する（`references/judgement-criteria.md`）。判定に必要な箇所だけ本文を読む
6. **技術要件を確認する** — S・H の工程ごとに、操作手段・認証・OS依存・副作用・冪等性
7. **削減量を式で出す** — `references/judgement-criteria.md` の「削減トークンの見積もり」の式を使う。式によらない数字は書かない
8. **提案表を出して、ユーザーに選んでもらう**
9. **次のスキルに渡す** — 下の「次のステップ」

## Step 2：棚卸し

```bash
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --out ./scriptify-report
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --out ./scriptify-report --usage-days 30   # 利用回数も数える
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --root <PATH> --out ./scriptify-report     # 場所を指定
```

`scriptify-report/inventory.md` だけを読む。`inventory.json` は詳細が必要なときだけ開く。点数・種類・持ち主は機械的な目安で、判定ではない。

`--usage-days` は Claude Code の会話記録から利用回数だけを数える（会話の中身は出力しない）。会話記録を開くので、ユーザーが利用回数を求めたとき、または了承したときだけ付ける。

持ち主は、プラグインの作者名と、アカウントから同期されたスキルの出どころから判定する。ユーザー自身の作者名が分かっていて「不明」と出る場合は、環境変数 `SCRIPTIFY_MY_NAMES`（カンマ区切り）か `~/.config/scriptify/config.json` の `my_names` に入れてもらう。

## Step 4：骨組み

```bash
python3 "<このスキルのフォルダ>/scripts/outline_skill.py" <スキル名> [<スキル名> ...] --inventory ./scriptify-report/inventory.json
```

見出し・番号つきの手順・実行するコマンドの1行目・付属ファイルだけが出る。

## Modes

| モード | 表に載る範囲 | 用途 |
|---|---|---|
| `quick` | 優先順位の上位5件 | まず効果の大きいものだけ知りたい |
| `standard`（既定） | High・Medium のうち上位10件 | 通常の棚卸し |
| `deep` | 全件 | 全面的な見直し |

ユーザーの指定がなければ `--mode` を付けない（スクリプトが環境変数 `SCRIPTIFY_MODE`、`~/.config/scriptify/config.json` の `mode`、`standard` の順に決める）。

## Step 8：提案表

`優先度 | スキル | 持ち主 | 書き換え | S/H/A工程数 | 推定削減/回 | 利用回数 | 難易度 | 主なリスク`

優先度は（推定削減/回 × 利用回数）が大きく、難易度が低く、元に戻せない操作が少ないものを上にする。利用回数が不明なら、その旨を書いて推定削減/回で並べる。

報告は `docs/scriptify/YYYY-MM-DD-audit.md` に保存する（ユーザーが保存先を指定した場合はそれに従う）。書き方の見本は `references/example-audit-report.md`。

## 定期的な棚卸し

ユーザーが定期的な棚卸しを求めたら：

1. 毎回 `--compare <前回の inventory.json>` を付け、増えた・消えたスキル、新しい候補、利用回数の変化を報告の先頭に書く。前回の結果は `docs/scriptify/inventory-YYYY-MM-DD.json` として残す
2. この環境にスケジュール機能（予定のタスク）があれば、ユーザーの了承を得て月1回の予定を作る。予定の指示文には、このスキルを使うこと、`--compare` で前回と比べること、報告の保存先を書く
3. スケジュール機能がなければ、cron やタスクスケジューラで `scan_skills.py --compare ...` を実行する方法を伝える（AIの判定の部分は、次に会話したときに行う）

## 最後に書くこと

報告の最後と、ユーザーへの返答の最後に、次の1〜2行を必ず書く。

- 確かめていないこと（例：利用回数を数えていない、Windows での動作は未確認）
- ユーザーが知っておくべきリスク（例：自分用の版を作ると元のスキルの更新が届かない）

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「全部のSKILL.mdを読んだ方が正確」 | それ自体がトークンの浪費。棚卸しと骨組みはスクリプトに任せる |
| 「点数が高いからスクリプト化できる」 | 点数は目安。種類が心構え型なら、まず A を疑う |
| 「この数字はだいたいこのくらい」 | 削減量は式で出す。式によらない数字は書かない |
| 「たぶんAPIがあるからSでいい」 | 確認できない要件は「要確認」。推測で「できる」と書かない |
| 「他の人のスキルだけど直接直せばいい」 | 同期された写しは書き換えても戻る。自分用の版を作る |
| 「ついでに中の処理を試しに実行しよう」 | 棚卸し中は読むだけ。対象スキルの処理は実行しない |

## 次のステップ

ユーザーが選んだスキルごとに：
- 書き換えが「できる」 → **REQUIRED NEXT SKILL:** designing-layered-scripts
- 書き換えが「できない」 → **REQUIRED NEXT SKILL:** adopting-third-party-skills（自分用の版を作ってから設計に進む）
