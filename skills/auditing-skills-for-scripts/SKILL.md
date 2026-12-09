---
name: auditing-skills-for-scripts
description: Use when an agent's installed skills (Claude, Codex, or repo-local) cost too many tokens, repeat the same deterministic steps every run, or the user asks to inventory skills and find what can become scripts ("スキルを棚卸し", "スクリプト化できるか調査", "Skillsのトークン削減").
---

# Auditing Skills for Scripts

## Overview

Skillsの中で、AIが毎回手順書を読んで実行している「決まった処理」を見つけ、スクリプト化の候補として提案する。

**中心原則：AIにしかできない判断・文章生成だけをAIに残し、それ以外はスクリプトに任せる。**

**開始時に宣言する：**「auditing-skills-for-scripts スキルで、スキルの棚卸しとスクリプト化の判定を行います。」

`<このスキルのフォルダ>` は、このスキルを読み込んだときに示されるスキルのフォルダ（Base directory）を指す。スクリプトはそこからの絶対パスで実行する。

## Checklist

各項目をタスクとして作り、順に完了させる。

1. **対象を確定する** — 対象エージェント（既定は見つかったすべて）、実行OS、分析の深さ（下記モード）。不明な点は既定値で進め、報告に書く
2. **棚卸しスクリプトを実行する** — SKILL.mdを自分で読み回らない
3. **候補を絞る** — `inventory.md` の High / Medium だけを次に進める
4. **工程に分解して判定する** — 候補スキルの本文を読み、工程ごとに S / H / A を判定（`references/judgement-criteria.md`）
5. **技術要件を確認する** — S・Hの工程ごとに、操作手段・認証・OS依存・副作用・冪等性
6. **提案表を出して、ユーザーに選んでもらう**
7. **次のスキルに渡す** — 選ばれたスキルごとに designing-layered-scripts を使う

## Step 2：棚卸し

```bash
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --out ./scriptify-report --mode <モード>
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --root <PATH> --out ./scriptify-report  # 場所を指定
python3 "<このスキルのフォルダ>/scripts/scan_skills.py" --out ./scriptify-report --usage-days 30  # 利用回数も数える
```

`--usage-days` は Claude Code の会話記録から利用回数だけを数える（会話の中身は出力しない）。会話記録を読むので、ユーザーが利用回数を求めたとき、または了承したときだけ付ける。記録がない・Codexのスキルは「不明」になる。プラグインのスキルは「プラグイン名:スキル名」で表示し、同じ名前の個人スキルとは別に数える。

`scriptify-report/inventory.md` だけを読む。`inventory.json` は詳細が必要なときだけ開く。スコアは機械的な目安で、判定ではない。

## Modes

| モード | 対象 | 用途 |
|---|---|---|
| `quick` | 上位5件、判定まで | まず効果の大きいものだけ知りたい |
| `standard`（既定） | High と Medium | 通常の棚卸し |
| `deep` | 全件、参照ファイルも読む | 全面的な見直し |

`--mode` で指定する。ユーザーの指定がなければ `--mode` を付けずに実行する（スクリプトが環境変数 `SCRIPTIFY_MODE`、`~/.config/scriptify/config.json` の `mode`、`standard` の順に決める）。

## Step 6：提案表

`スキル名 | 出所 | S/H/A工程数 | 推定削減トークン/回 | 頻度(推定) | 難易度 | 優先度 | 主なリスク`

表の「常時」は毎回読み込まれる量、「使用時」はそのスキルを使うたびに読み込まれる量。利用回数がわかる場合は「使用時 × 回数」をそのまま頻度の根拠にする。
優先度は（削減トークン × 頻度）が大きく、難易度が低く、元に戻せない操作が少ないものを上にする。根拠のない数字は書かず、推定には「推定」と付ける。

報告は `docs/scriptify/YYYY-MM-DD-audit.md` に保存する（ユーザーが保存先を指定した場合はそれに従う）。

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「全部のSKILL.mdを読んだ方が正確」 | それ自体がトークンの浪費。棚卸しはスクリプトに任せる |
| 「スコアが高いからスクリプト化できる」 | スコアは目安。本文を読んで工程ごとに判定する |
| 「たぶんAPIがあるからSでいい」 | 確認できない要件は「要確認」。推測で「できる」と書かない |
| 「ついでに中の処理を試しに実行しよう」 | 棚卸し中は読むだけ。対象スキルの処理は実行しない |
| 「送信まで自動化した方が便利」 | 元に戻せない操作の既定は「下書き＋通知」 |

## 次のステップ

**REQUIRED NEXT SKILL:** ユーザーが選んだスキルごとに designing-layered-scripts を使う。
