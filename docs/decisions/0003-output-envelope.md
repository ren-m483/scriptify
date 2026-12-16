# ADR 0003: 候補の出力は §9.2 のサマリーと結果ファイルに分ける

- 状態: 採用（ユーザーの決定、2026-12-16、STEP 03-02 の開始時）
- 関連: 設計書 §9.2、受入表 AT-06-02・AT-06-03・AT-06-04、STEP 03-01 の計画 `plan.json`

## 背景

設計 §9.2 は、候補の標準出力を小さな JSON サマリー（`schema_version`、`status`、`summary`、`artifacts`、`warnings`、`needs_ai`）と定める。詳細は出力領域のファイルに置き、標準出力の既定上限は 16 KiB。AT-06-02 も同じ。

STEP 03-01 で承認した最初の計画（`docs/examples/plan/csv-sales-summary.json`）の `contract.output` は、標準出力に元 Skill の結果 JSON（`status`、`row_count`、`regions` …）をそのまま出すと定めていた。計画の出力 Schema は未知のキーを拒むので、§9.2 のサマリーと両立しない。03-01 の作成時に §9.2 との突き合わせが足りなかった（Claude の見落とし）。STEP 03-02 の開始時に見つけ、ユーザーに報告した。

## 決定（ユーザーが「設計書に揃える」を選択）

1. 候補は標準出力に §9.2 のサマリーを出し、元 Skill と同じ形の結果 JSON は出力領域のファイル（`result.path`、既定 `result.json`）に書く。サマリーの `artifacts` にそのパスを載せる。
2. 計画の `contract.output` に必須キー `result`（`path`、`description`、`schema`）を足す。`schema` は標準出力のサマリー、`result.schema` は結果ファイル。
3. 凍結済み期待値との比較は結果ファイルに対して行う。`expected.json` と `cases.json`（`tests/fixtures/`）は変えない。`comparison` の意味も変えない。
4. `output_schema_hash` は標準出力の Schema・結果の Schema・結果の `path` のすべてに及ぶ。
5. 入力エラーのとき、サマリーの `status` は `error`、終了コードは 0 以外（AT-06-03）。エラーの詳細（`code`、`columns`、`row` …）は結果ファイルに書く。

## 影響

- 最初の計画の `plan_hash` が変わる。03-01 の実際の凍結は誰もしていない（利用者の状態フォルダに凍結ファイルはない）ので、壊れる記録はない。`docs/evidence/STEP-03-01/` の `traceability.md`・`baseline.md`・`frozen-example.json` に書いた旧い `plan_hash` は、03-01 の時点の記録として残し、03-02 の report に新しい値を書く。
- 03-01 の承認のうち、出力契約の部分は 03-02 の承認で改めて求める。
- 計画の `schema_version` は 1 のまま（凍結された計画が存在しないため）。
- `tests/fixtures/` は変更しない。
