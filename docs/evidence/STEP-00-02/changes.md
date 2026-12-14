# STEP 00-02 変更ファイル

## 追加

| ファイル | 内容 |
|---|---|
| pyproject.toml | パッケージ `scriptfy`、`requires-python >=3.12`、エントリーポイント `scriptfy`、ruff と pytest の設定。ビルドに使う setuptools は `==84.2.1` で固定 |
| requirements-dev.in | 開発用の依存（pytest、ruff、setuptools）を `==` で固定 |
| requirements-dev.lock | `uv pip compile --generate-hashes` で作ったハッシュ付きのロックファイル（7パッケージ） |
| src/scriptfy/__init__.py | `__version__ = "0.1.0.dev0"` |
| src/scriptfy/__main__.py | `python -m scriptfy` 用 |
| src/scriptfy/cli.py | `--help` と `--version` だけ。引数なしと未実装の引数は終了コード 2 |
| tests/conftest.py | autouse fixture で HOME と XDG_STATE_HOME を一時ディレクトリにする |
| tests/unit/test_cli.py | AT-0002-01〜05、08（9件） |
| tests/integration/test_repo_hygiene.py | AT-0002-06、07、10（14件。.gitignore の確認は12パターン） |
| tests/__init__.py ほか | パッケージの印（空ファイル） |
| CLAUDE.md | 開発ルール（実装計画 §15.1 とこの端末の環境） |
| docs/development.md | 導入、テスト、依存の更新、撤去、作業領域の分離 |
| docs/evidence/STEP-00-02/* | 受入テストの定義、テスト結果、環境、本ファイル、報告 |

## 変更

| ファイル | 内容 |
|---|---|
| .gitignore | `.DS_Store` だけだったものに、venv、キャッシュ、ビルドの出力、`.scriptfy-work/`、認証情報のパターンを追加 |
| docs/development-status.md | 00-02 を PASS_PENDING_APPROVAL に更新 |

## Git の対象外として作成したもの

- `~/.venvs/scriptfy`（開発用の venv。リポジトリの外。D-10）、`src/scriptfy.egg-info/`、`.pytest_cache/`、`.ruff_cache/`
- 当初はリポジトリの中に `.venv/` を作ったが、iCloud の hidden フラグで壊れたため削除した（test-results.txt の D 節）

## 行っていないこと

- Skill の探索、サブコマンド、実行時の依存（PyYAML、jsonschema）、CI（.github/workflows）、README（実装計画では 09-01）
- グローバルやユーザー全体の環境へのインストール（すべて `.venv` の中）
- `~/.claude` 配下と、設計書・計画書の変更（ハッシュは 9aa727b1… / e191d59a… のまま）
