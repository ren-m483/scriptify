# STEP 01-03 変更内容

## 追加
- `src/scriptfy/crosscheck.py`: 棚卸しの結果と Claude Code の init イベントの Skill 一覧を照合する（`python -m scriptfy.crosscheck`）。Claude Code は起動しない
- `schemas/inventory-summary.schema.json`: `--output` のときに標準出力に出す要約のスキーマ
- `docs/specs/compatibility.md`: 互換性表（Claude Code の置き場所・名前の規則と、Scriptfy の対応）
- `docs/procedures/skills-crosscheck.md`: 実機との照合の手順
- テスト（74件）
  - `tests/integration/test_inventory_scopes.py`（54件）: AT-0103-01〜08
  - `tests/integration/test_inventory_output.py`（13件）: AT-0103-09・10
  - `tests/security/test_inventory_scope_safety.py`（1件）: AT-0103-11（走査が触れたパスをすべて記録して確かめる）
  - `tests/unit/test_crosscheck.py`（6件）: AT-0103-12
- `docs/evidence/STEP-01-03/`: acceptance.md、realcheck.md、test-results.txt、environment.json、changes.md、report.md

## 変更
- `src/scriptfy/inventory.py`: スコープ（同期バケット、`--add-dir`、`--plugin-root`）、同期・プラグインの manifest の読み取り（symlink を拒否、1 MiB まで、重複キーは不正）、`.staging` の除外、`.claude/commands` の記録、呼び出しの名前、同名の競合と優先順位、調べていないスコープの一覧。ルートの並びをスコープの順に固定。`not_collected` を更新
- `src/scriptfy/cli.py`: `--add-dir`・`--plugin-root`（複数可）、`--output FILE`（新しいファイルだけ、0600、走査するフォルダの中は拒否、要約を標準出力に）。16 KiB を超えたときの案内に `--output` を加えた。symlink のエラー文を、プラグインの `skills` にも合うように変えた
- `schemas/inventory.schema.json`: 新しい項目と値（スコープ、ルートの項目、競合、証拠、調べていないスコープ、未走査・除外の理由）
- `tests/schema_check.py`: 同じフォルダの別のスキーマファイルへの `$ref` を読めるようにした（ほかは変えていない）
- `tests/inventory_helpers.py`: `--output` で実行する助けの関数と、Skill を作る関数を追加
- `docs/specs/inventory.md`: §4 にルートの項目・網羅の意味を追記、§5〜§8（スコープ、呼び出しの名前と競合、調べていないスコープ、ファイル保存）を追加
- 既存のテストの期待値の更新（AT-0103-14。確かめる内容は減らしていない）
  - `tests/integration/test_inventory_cli.py`: 同期を「未対応」とするテストを「同期として認識」に、JSON 契約の項目の並び、件数（personal 20＋同期 2、全体 25）。personal の fixture 全体を CLI で棚卸しするテストは `--output` を使う（出力が 16 KiB を超えるため）
  - `tests/security/test_inventory_safety.py`: 2件で `--output` を使う（保存先はテストの一時フォルダの外に作り、「保存したファイルのほかに何も書かない」を加えた）
  - `tests/integration/test_inventory_contents.py`: カタログの期待値と突き合わせる対象に同期の 2件を加えた（23 → 25件）
- `docs/acceptance-matrix.md`: AT-01-12 の担当を「01-03（ファイル保存）、01-04（要約・残り）」に分け、変更履歴に記録（ユーザー決定。期待結果は変えていない）
- `docs/development.md`: 動くコマンドの説明
- `docs/development-status.md`: 01-03 の状態、決定事項ログ

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致、105ファイル）、`tests/fixturelib.py`
- 設計書・実装計画書（ハッシュ不変）
- `~/.claude` 配下（実機照合では読み取りだけ。Scriptfy の前後で完全に一致。Claude Code 自身の同期による変化は realcheck.md に記録）、Claude の設定、Docker
- 依存（PyYAML 6.0.5 のまま。新しい依存なし）
