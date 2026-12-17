# 比較ベンチマーク（`convert benchmark`）の仕様

- **版:** STEP 04-02（2026-12-17）。コード: `src/scriptfy/benchmark.py`（判定。純粋）、`benchmark_ledger.py`（台帳）、`cli.py` の `run_convert_benchmark`。計測の道具: `docs/evidence/STEP-04-02/run_benchmark.py`、`candidate_runner.py`。
- **関連:** 設計書 §12・§11.2・§16、ADR 0002 §6、ADR 0005、ADR 0006、`docs/specs/validation.md`、受入条件 `docs/evidence/STEP-04-02/acceptance.md`。
- **範囲:** 記録された計測結果を**判定して `READY` にするかどうか決める**。モデルも Docker も候補も動かさず、承認も使わない。計測そのもの（モデルの費用がかかる）は別の道具で、利用者の承認のもとで行う。

## 1. 基準（変えられない）

1. 品質が同等であること（凍結した期待結果で、失敗したセッションも数える）。
2. かつ、**合計トークンの中央値が 30% 以上減る**、または**合計トークンが増えず、実時間の中央値が 20% 以上短い**。
3. 各ケース・各版で 3 回以上、版は交互、新しいセッション、同じモデル・プロンプト・tools・権限。
4. 取れなかった値は `null`（0 にしない）。欠けたセッションが 1 つでもある指標は、その版の中央値を `N/A` にする。
5. 削減率 = (Before − After) ÷ Before × 100。Before が 0 なら `N/A`。比較は整数・分数の厳密な計算。
6. 損益分岐 = `ceil(最適化コスト ÷ 1回の削減量)`。削減量が 0 以下なら「回収できない」。コストが不明なら `N/A`。

閾値（30・20・3）は `benchmark.py` の定数で、引数・環境変数・設定では変えられない。変えるなら新しい計画としてやり直す（設計 §12）。

## 2. 計測結果ファイル（`benchmark-results.json`）

`--results FILE`（1 MiB まで）。キーは次のとおりで、**そのまま**でなければならない。重複キー・NaN・不正な UTF-8 は拒否。1 つでも問題があればファイル全体を使わない。

| キー | 内容 |
|---|---|
| `schema_version` | 1 |
| `plan_hash`、`source_hash`、`candidate_hash` | この計画・元 Skill・封印した候補のハッシュ。違えば拒否（終了コード 6） |
| `executed_at` | `YYYY-MM-DDTHH:MM:SSZ` |
| `tool`、`model` | 表示用の文字列 |
| `conditions` | `tools`（両方の版に与えた tools）、`permission_mode`、`session_persistence`（false 固定）、`same_prompt`（true 固定） |
| `optimization_cost` | `null`、または `{tokens, kind}`（`kind` は `measured`／`estimated`）。分析・生成・修正に使ったトークン。分からなければ `null` |
| `sessions` | 最大 256 件。`seq`（1 から連続）、`version`（`original`／`candidate`）、`case_id`、`input_sha256`、`output_text`（64 KiB まで。失敗なら `null` 可）、`is_error`、`wall_ms`（起動から終了までの実時間。ハーネスが測る）、`metrics` |

`metrics` のキー: `input_tokens`、`output_tokens`、`cache_creation_tokens`、`cache_read_tokens`、`total_tokens`（4 つの和。1 つでも `null` なら `null`）、`duration_ms`（ツールの報告）、`num_turns`、`tool_calls`、`cost_usd`、`peak_prompt_tokens`（導出値）、`usage_consistent`（`usage` と `modelUsage` の和が一致するか。分からなければ `null`）。

## 3. セッションの出力からの取り出し（`parse_session`）

`claude -p --output-format stream-json --verbose` の出力。`result` 行がちょうど 1 つ。トークン 4 種は `result.usage` から別々に取る（実機で確認: 4 つとも出る。`modelUsage` の和と一致し、二重に数えていない）。tool 呼び出しはメッセージ id と tool_use の id で重複なく数える（ストリームは成長中のメッセージを繰り返す）。ピークのプロンプトは 1 回の呼び出しの `input + cache_creation + cache_read` の最大で、**公式のフィールドではない導出値**として区別し、判定には使わない。JSON でない行・巨大な行・`result` がない出力は、指標を作らず、失敗したセッションとして数える。

## 4. 条件（B01〜B04）と判定

- **B01** 全ケースが各版で同じ回数、3 回以上。**B02** `seq` が 1..n で連続し、版が交互。**B03** 条件が両方の版で同じ（プロンプト・tools・権限・新しいセッション）。**B04** どのセッションも二重に数えていない（`usage_consistent` が false でない）。
- 1 つでも満たさなければ `unverified`（`conditions_not_met`）。合計トークンが `N/A` なら `unverified`（`tokens_missing`）、元の中央値が 0 なら `unverified`（`baseline_zero`）。トークンが 30% に届かず増えてもいないのに時間が `N/A` なら `unverified`（`time_missing`）。
- 品質: ケースごとに候補の合格数 ≥ 元の合格数、のときだけ「同等」。そうでなければ `hold`（`quality`）。性能が基準に届かなければ `hold`（`not_met`）。
- すべて満たせば `pass`。状態 `READY` は台帳の `pass` の記録（検証の `pass` にひもづく）そのもの。

| 判定 | 状態 | 終了コード |
|---|---|---|
| `pass` | `READY` | 0 |
| `hold` | なし（通常の適用はしない） | 4 |
| `unverified` | `PERFORMANCE_UNVERIFIED` | 7 |

## 5. 台帳（`benchmarks.json`）

承認・検証の台帳と同じ作り（0600/0700、ハッシュの連鎖、ロック、改ざん・シンボリックリンク・他者に開かれたファイルは信用しない）。記録: `skill_id`、`plan_hash`、`candidate_hash`、`validation_record_id`（ひもづく検証の `pass`）、`verdict`、`reasons`、`results_hash`、`evaluation_hash`、`token_reduction_percent`、`time_reduction_percent`。検証の `pass` がなければ書けない。**同じ計画・候補の最新の記録が `pass` で、ひもづく検証の `pass` がある**とき `READY`。

## 6. 計測の道具（利用者の承認のもとで動かす）

- `run_benchmark.py prepare`: 一時のレイアウトに封印した候補を置き、`convert validate`（実際の Docker と、04-01 で記録した元 Skill の実際の出力）で `VALIDATED` にする。
- `run_benchmark.py measure`: 8 ケース × 3 回 × 2 版 = 48 セッションを、元・候補・元・候補…の順に、1 つずつ新しい Claude Code（`--no-session-persistence`、1 セッション 0.30 USD まで、全体 4 USD まで）で動かす。各セッションは新しい空のフォルダで、`Read`・`Edit`（`Write` を含む）はそのフォルダの中だけ、`Bash` は**そのセッション専用のラッパー 1 つだけ**。失敗したセッションも記録し、やり直さない。
- `candidate_runner.py`（ラッパー）: 候補の SKILL.md の `python3 scripts/run.py` の 1 行を差し替え、**封印した候補を隔離コンテナで動かす**。入力・出力はセッションのフォルダの中だけ。封印と違う候補、検証の `pass` がない候補は動かさない。コンテナが使えなければ動かさず終了コード 7。ホストでは動かさない。
- `run_benchmark.py judge`: `benchmark-results.json` を書き、`convert benchmark` で判定する。

## 7. 限界

- 元・候補とも SKILL.md の本文をプロンプトに入れる。Skill の一覧に載る説明文の費用は測らない。
- プロンプトは tools の使い方を制限する（`Write` でだけファイルを作る、`Bash` は 1 コマンドだけ）。許可を最小にするためで、実際の使われ方ではモデルが別のやり方を選びうる。
- 候補のスクリプトはコンテナの中で動く。コンテナの起動（約 0.5 秒）が候補の時間に含まれる。
- 1 台の Mac・1 つのモデル・1 つの Claude Code の版。入力は凍結した小さい 8 ケースだけ。
- 最適化コスト（変換のための分析・生成・修正）は分けて測っていない。分からなければ損益分岐は `N/A`。
