# STEP 01-02 変更内容

## 追加
- `src/scriptfy/frontmatter.py`: SKILL.md の frontmatter の解析と検査。PyYAML のイベントから値を自分で組み立てる（型の変換なし、別名・アンカー・タグ・複雑なキーを拒否、重複キーをどの深さでも拒否、深さ 10 を超えたら中断）。name・description の規則（Agent Skills 仕様）
- `schemas/inventory.schema.json`: 棚卸しの出力の JSON Schema（2020-12）
- `docs/specs/inventory.md`: 構成ハッシュ v1、読み取りの手順（変更の検出）、Skill ごとの項目、ルートと網羅の状態
- テスト（80件）
  - `tests/unit/test_frontmatter.py`（40件）: AT-0102-03
  - `tests/integration/test_inventory_contents.py`（21件）: AT-0102-01、02、05、06、07、10、11、12
  - `tests/security/test_inventory_reading.py`（19件）: AT-0102-04、08、09、13
  - `tests/schema_check.py`: スキーマが使うキーワードだけを確かめる小さな検証器（知らないキーワードがあれば失敗する）
- `docs/evidence/STEP-01-02/`: acceptance.md、yaml-decision.md、test-results.txt、environment.json、changes.md、report.md

## 変更
- `src/scriptfy/inventory.py`: Skill の中の列挙（symlink・特殊ファイルの拒否）、上限（SKILL.md 256 KiB、200 ファイル、20 MiB、1回 1,000 件）、読み取り中の変更の検出、構成ハッシュ、警告（frontmatter、dynamic_command、hooks、broad_allowed_tools、instruction_in_filename、hardlink）。ルートの状態に `partial`・`skipped_scan_limit` を追加。`not_collected` は出所・証拠・ライセンス・同名候補だけ
- `src/scriptfy/cli.py`: docstring のみ（終了コード 2 の判定は `inventory.unscanned_roots` が「指定の誤り」の状態だけを返す）
- `pyproject.toml`: `dependencies = ["PyYAML==6.0.5"]`
- `requirements-dev.in`、`requirements-dev.lock`: PyYAML 6.0.5 とハッシュを追加（ほかのパッケージは変更なし）
- `docs/development.md`: 動くコマンドの説明（01-01 から古くなっていた）、実行時の依存
- `tests/integration/test_inventory_cli.py`: JSON 契約のテスト1件の期待値を新しい出力に合わせた（`not_collected` の中身と、Skill の項目の並び。確かめる内容は「集合」から「並び順まで一致」に強めた）
- `docs/development-status.md`: 01-02 の状態、決定事項ログ

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致、105ファイル）、`tests/fixturelib.py`、`docs/acceptance-matrix.md`
- 設計書・実装計画書（ハッシュ不変）
- `~/.claude` 配下、Claude の設定（Claude Code の実行ファイルは読み取り専用で文字列を検索しただけ）、Docker
