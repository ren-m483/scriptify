# STEP 00-03 変更内容

## 追加
- `tests/fixtures/`（105ファイル、すべて凍結）
  - `catalog.json`: Skill の fixture 27件と生成型 fixture 11件の索引と期待結果
  - `home/dot-claude/skills/`: personal の合成 Skill（A・B・C、同名、悪意のある指示、生成済みの派生、壊れた frontmatter 9種、名前の長さ 55/56/64/65、`.trash`）と同期キャッシュの模擬（`synced/<bucket>/`）
  - `project/dot-claude/skills/`: project の合成 Skill（同名、外部 MIT、ライセンスなし）
  - `plugins/example-plugin/`: プラグインの模擬
  - `cases/`: csv-sales-summary 8件、file-inventory 8件、inquiry-triage 6件と AI 評価基準、それぞれ手計算の `HAND-CALC.md`
  - `FROZEN.sha256`: 全ファイルの SHA-256
- `tests/fixturelib.py`: fixture の読み込み、一時領域への組み立て（`dot-claude` → `.claude`）、生成型 fixture 11種、凍結
- テスト: `tests/integration/test_fixture_catalog.py`（30件）、`tests/integration/test_policy_documents.py`（3件）、`tests/security/test_fixture_safety.py`（7件）、`tests/unit/test_fixture_expectations.py`（29件）、`tests/security/__init__.py`
- `docs/acceptance-matrix.md`: AT-01〜AT-16 を個別ケース 140件に分けた受入表
- `docs/decisions/0002-test-policy.md`: テスト方針、fixture の規則、凍結の手順、脅威モデル、閾値（承認待ち）、隔離方式（承認待ち）
- `.gitattributes`: `tests/fixtures/**` の改行コードを変換しない
- `docs/evidence/STEP-00-03/`: acceptance.md、test-results.txt、environment.json、changes.md、report.md

## 変更
- `pyproject.toml`: pytest の `norecursedirs` に `fixtures` を追加（既定の値は残す）。ruff の `extend-exclude` に `tests/fixtures` を追加
- `docs/decisions/0001-environment-and-scope.md`: §10 に訂正を追記（派生名が上限を超えるのは「56文字超」ではなく「55文字超」）
- `docs/development-status.md`: 00-03 の状態、決定事項ログ

## 変更していないもの
- `src/scriptfy/`（本体の機能は実装していない）、実行時の依存（なし）
- 設計書・実装計画書（ハッシュ不変）
- `~/.claude` 配下、Claude の設定、Docker のイメージ・コンテナ（この STEP では使っていない）
