# STEP 00-02 受入テスト定義（実装前に作成）

- **作成日:** 2026-12-14（コードより先に作成）
- **対象:** 実装計画 STEP 00-02「リポジトリと最小品質基盤」
- **範囲:** 最小限の CLI（`--help` と `--version` だけ）、pyproject、固定した依存、ruff と pytest、.gitignore、CLAUDE.md、導入と撤去の手順
- **範囲外（実装しない）:** Skill の探索、サブコマンド（inventory など）、PyYAML や jsonschema などの実行時の依存、CI

## 期待する振る舞い

| ID | 内容 | 期待結果 | 種別 |
|---|---|---|---|
| AT-0002-01 | `scriptfy --help` | 終了コード 0。stdout に `usage: scriptfy` を含む | 単体 |
| AT-0002-02 | `scriptfy --version` | 終了コード 0。stdout が `scriptfy <版>` の1行で、`<版>` はインストール済みパッケージのメタデータの版と一致する | 単体 |
| AT-0002-03 | 引数なしの `scriptfy` | 終了コード 2（入力エラー、設計 §15）。成功（0）にしない。stderr に usage を出す | 単体 |
| AT-0002-04 | 未実装のサブコマンド（例: `scriptfy inventory`） | 終了コード 2。成功扱いにしない。stdout は空 | 単体（否定） |
| AT-0002-05 | `python -m scriptfy --version` | AT-0002-02 と同じ出力 | 単体 |
| AT-0002-06 | 新しく作った venv にインストールし、エントリーポイント `scriptfy` を実行 | `--help` と `--version` が終了コード 0 | 結合 |
| AT-0002-07 | 認証情報と作業領域が Git の対象外 | `.venv/`、`.env`、`*.pem`、`*.key`、`credentials.json`、`.scriptfy-work/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`*.egg-info/`、`.DS_Store` が `git check-ignore` で無視される | 結合 |
| AT-0002-08 | テストが利用者の実環境に触れない | テスト中は `HOME` と `XDG_STATE_HOME` が pytest の一時ディレクトリを指す（autouse fixture） | 単体 |
| AT-0002-09 | lint | `ruff check .` と `ruff format --check .` が終了コード 0 | 静的検査 |
| AT-0002-10 | 依存の固定 | 開発用の依存がすべて `==` で版を固定し、ハッシュ付きのロックファイルがある。`pip install --require-hashes` で導入できる | 結合 |
| AT-0002-11 | 撤去手順 | 手順書どおりに一時的な venv で導入 → 起動 → 撤去でき、その venv のディレクトリが消える | 結合（手動の手順を実行） |

## 合格条件（実装計画からの転記。変更しない）

- 新しい venv で CLI が起動し、lint と pytest に合格する。
- 認証情報と作業領域が Git の対象外になっている。
- 未実装の機能を成功と報告しない。

## 依存の方針（固定）

- 検証に使う Python: 3.12（D-3）。`requires-python = ">=3.12"`。3.13 以降は未検証として扱う。
- 実行時の依存: なし（argparse と importlib.metadata だけ）。
- 開発用の依存は `requirements-dev.in` で `==` 固定する。`uv pip compile --generate-hashes` でハッシュ付きの `requirements-dev.lock` を作る。
  - pytest==9.2.0、ruff==0.17.7、setuptools==84.2.1（ビルドに使うバックエンド。ハッシュを検証できるよう、venv に入れてから `--no-build-isolation` で導入する）
- 導入はプロジェクト専用の venv の中だけに行う。グローバルやユーザー全体の環境には入れない。
  - （2026-12-14 追記）venv の場所は、当初の `.venv`（リポジトリの中）から `~/.venvs/scriptfy` に変えた（D-10）。期待する振る舞いと合格条件は変えていない。
