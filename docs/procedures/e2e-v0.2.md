# 実機 E2E の手順（v0.2。STEP 04-05 で実際に通した範囲と、通していない範囲）

対象: 低リスクの自作 Skill 1 件（csv-sales-summary の複製）。適用条件: **大きい CSV（約 3,000 行以上）。** 小さい入力では候補が重い（04-02 と 04-05 の実測）。
実行する場所: `~/Projects` の下（iCloud の外）。コマンドは `~/Projects/Scriptfy` で、venv は `~/.venvs/scriptfy`。**実環境（`~/.claude`）には何も置かない。** 置き先は世界の中のテスト用プラグインフォルダだけ。

凡例: 【私】= Claude（Scriptfy を動かす AI）がやる／【あなた】= 利用者本人が自分の端末で打つ（承認・申告は代行できない）。

## 0. 準備（【私】）

```bash
~/.venvs/scriptfy/bin/python docs/evidence/STEP-04-05/e2e/make_cases.py --check   # ケースが決定的に同じか
~/.venvs/scriptfy/bin/python docs/evidence/STEP-04-05/e2e/world.py create --world ~/Projects/scriptfy-e2e-0405
```

世界 = 複製した Skill の置き場、ケース、状態フォルダ、`plugin/skills/`（置き先）。リポジトリ・iCloud・`.claude` の中には作れない。

## 1. 出所と許可（【あなた】）

`scriptfy provenance`／`rights` で状態を見る（【私】）。自作なら **自分の端末で** `scriptfy declare SKILL_ID --as self_authored ...` を打ち、確認欄に `self_authored` と入力する（Enter だけだと取り消される）。

## 2. 棚卸し・分析・分類（【私】）

`scriptfy analyze` で依頼を受け、SKILL.md を読み、分析文書を書き、`scriptfy classify --analysis` で検査する（型 A・変換の資格あり）。

## 3. 計画（【私】→【あなた】→【私】）

`scriptfy plan check PLAN --cases-root DIR`（【私】）→ 【あなた】`scriptfy approve SKILL_ID --operation plan --plan PLAN ...`（確認欄に `plan`）→ 【私】`scriptfy plan freeze`、`plan verify`。

## 4. 変換（【あなた】→【私】）

【あなた】`approve --operation convert --plan PLAN`（確認欄に `convert`）→ 【私】`convert prepare` → 候補を置く（`e2e/install_candidate.py`）→ `convert check`（問題 0）→ `convert seal`。

## 5. 隔離検証（【私】→【あなた】→【私】）

【私】`e2e/run_originals.py`（元 Skill を Claude Code で 1 ケース 1 回動かして記録。有料。失敗も記録・やり直さない）→ 【あなた】`approve --operation validate --plan PLAN --candidate-hash H`（確認欄に `validate`）→ 【私】`convert validate --original-results ...`（隔離コンテナ。`VALIDATED` になるまで）。

## 6. 比較（【私】。有料）

`e2e/run_measure.py measure`（42 セッション。1 セッション 0.30 USD、全体 6 USD で止まる）→ `run_measure.py judge --out DIR`（`convert benchmark`）。**`pass`（READY）になるまで 7 へ進まない。** `hold`／`unverified` なら止める（`convert deploy` は `benchmark_hold` で拒否する。閾値・計画・候補を変えて通さない）。

## 7. 適用・起動・復元（READY のときだけ。**04-05 では実行していない**）

1. 【私】`convert deploy --preview --target-root <世界>/plugin/skills`（何も書かない）。
2. 【あなた】`approve --operation deploy --plan PLAN --candidate-hash H --target-root <世界>/plugin/skills`。【私】`convert deploy`。
3. 【あなた】`e2e/run_launch.py claude` が `scripts/run.py` を**コンテナの外・この計算機の上で**動かす 1 回を、実行の直前に明示的に承認する（`--i-approve-one-host-run`）。Claude Code は `--plugin-dir <世界>/plugin` で別名 Skill を読む。
4. 【私】`e2e/run_launch.py cli`: 同じ適用物を AI なし（使用量 0）で隔離コンテナで動かし、Claude 経由の記録（Skill 呼び出し・トークンあり）と区別する。
5. 【あなた】`approve --operation rollback --target-root <世界>/plugin/skills`。【私】`scriptfy rollback SKILL_ID --target-root ...` → 別名だけが撤去される。もう一度打つと `nothing_to_roll_back`（6）。

**上の 7 の起動スクリプトは、04-05 では動かしていない（READY にならなかったため）。** 起動できるかどうか（`--plugin-dir` で別名 Skill が読まれるか）は未検証。

## 8. 止める条件

承認が取り消し・期限切れ／判定が `hold`・`unverified`／費用が 6 USD に近づく／元の Skill のハッシュが変わった（`world.py check` が失敗）／Docker が使えない／どの段階でも異常終了が見つかった（`rollback` で復旧する）。

## 9. 後片付け

世界（`~/Projects/scriptfy-e2e-0405`）は一時のもの。必要な記録は `docs/evidence/STEP-04-05/results/` に写してある。不要になれば、利用者がフォルダごと削除する（Scriptfy は消さない）。コンテナの残りは `docker ps -a` で 0 件を確認する。

## 10. 費用の目安（実測）

元の実行 7 回 約 1.06 USD、ベンチマーク 42 セッション 約 2.55 USD、事前の試し 0.145 USD。合計 3.76 USD（上限 6 USD）。起動 1 回は未実施（上限 0.30 USD）。
