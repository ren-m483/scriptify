# 開発環境の導入・撤去・テスト手順

対象: macOS、Python 3.12（D-3）。コマンドはリポジトリのルートで実行する。

## 導入

```bash
# 1. Python 3.12 で venv を作る（インタープリターはパスで指定する）
python3.12 -m venv .venv

# 2. 開発用の依存を、ハッシュを確認しながら入れる（.venv の中だけ）
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock

# 3. Scriptfy を編集可能な形で入れる（ビルド用の setuptools は手順2で入れたものを使う）
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .

# 4. 起動を確認する
.venv/bin/scriptfy --version
.venv/bin/scriptfy --help
```

現時点で動くのは `--help` と `--version` だけ。それ以外の引数は、終了コード 2 で拒否する。

## テストと静的検査

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

テストは一時的な `HOME` / `XDG_STATE_HOME` の中で動くので、利用者のホームや Skill には触れない。

## 依存を更新する

1. `requirements-dev.in` の版を `==` で書き換える。
2. ロックファイルを作り直す（uv が必要）。
   ```bash
   uv pip compile requirements-dev.in --python-version 3.12 --generate-hashes -o requirements-dev.lock
   ```
3. venv を作り直して、テストと lint を通す。

## 撤去

```bash
.venv/bin/python -m pip uninstall -y scriptfy   # パッケージだけを外す場合
rm -rf .venv                                    # 開発環境をすべて消す
```

Scriptfy は、venv の外（`~/.claude` やシステムの Python）には何も書き込まない。撤去するときは `.venv` を消せば足りる。作業領域の `.scriptfy-work/` を作った場合は、それも消す。

## 作業領域の分離

| 種類 | 場所 | Git |
|---|---|---|
| 開発用の venv | `.venv/` | 対象外 |
| 生成した候補や実行結果（将来） | `.scriptfy-work/` | 対象外 |
| テストの一時領域 | pytest の `tmp_path`（OS の一時ディレクトリ） | 対象外 |
| Scriptfy の状態（将来） | `~/.local/state/scriptfy/`（設計 §16） | リポジトリの外 |
| 認証情報（`.env`、`*.pem`、`*.key`、`credentials.json` など） | 置かない | 対象外（.gitignore） |
