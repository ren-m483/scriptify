# 開発環境の導入・撤去・テスト手順

対象: macOS、Python 3.12（D-3）。コマンドはリポジトリのルートで実行する。

## venv の場所（重要）

この端末ではリポジトリが iCloud Drive（`~/Documents`）の下にある（D-7）。iCloud はリポジトリ内のファイルに macOS の **hidden フラグ**を後から付けることがあり、Python 3.12.13 は hidden フラグの付いた `.pth` を読み込まない。そのため、リポジトリの中に venv を置くと、editable install が**時間がたってから壊れる**（2026-12-14 に実際に起きた。`docs/evidence/STEP-00-02/test-results.txt` の D 節）。

**venv はリポジトリの外、iCloud の対象外の `~/.venvs/scriptfy` に作る。** 以下では `VENV` と書く。

```bash
VENV="$HOME/.venvs/scriptfy"
```

iCloud の対象外にリポジトリを置く環境なら、`.venv` をリポジトリの中に作ってもよい（`.venv/` は Git の対象外）。

## 導入

```bash
# 1. Python 3.12 で venv を作る（インタープリターはパスで指定する）
python3.12 -m venv "$VENV"

# 2. 開発用の依存を、ハッシュを確認しながら入れる（VENV の中だけ）
"$VENV/bin/python" -m pip install --require-hashes -r requirements-dev.lock

# 3. Scriptfy を編集可能な形で入れる（ビルド用の setuptools は手順2で入れたものを使う）
"$VENV/bin/python" -m pip install --no-build-isolation --no-deps -e .

# 4. 起動を確認する
"$VENV/bin/scriptfy" --version
"$VENV/bin/scriptfy" --help
```

現時点で動くのは `--help` と `--version` だけ。それ以外の引数は、終了コード 2 で拒否する。

## テストと静的検査

```bash
"$VENV/bin/python" -m pytest
"$VENV/bin/ruff" check .
"$VENV/bin/ruff" format --check .
```

テストは一時的な `HOME` / `XDG_STATE_HOME` の中で動くので、利用者のホームや Skill には触れない。

`ModuleNotFoundError: No module named 'scriptfy'` が出た場合は、`.pth` に hidden フラグが付いていないか確認する。

```bash
find "$VENV" -name '*.pth' -flags +hidden
```

## 依存を更新する

1. `requirements-dev.in` の版を `==` で書き換える。
2. ロックファイルを作り直す（uv が必要）。
   ```bash
   uv pip compile requirements-dev.in --python-version 3.12 --generate-hashes -o requirements-dev.lock
   ```
3. venv を作り直して、テストと lint を通す。

## 撤去

```bash
"$VENV/bin/python" -m pip uninstall -y scriptfy   # パッケージだけを外す場合
rm -rf "$VENV"                                    # 開発環境をすべて消す
```

Scriptfy は、venv の外（`~/.claude` やシステムの Python）には何も書き込まない。撤去するときは venv を消せば足りる。作業領域の `.scriptfy-work/` を作った場合は、それも消す。

## 作業領域の分離

| 種類 | 場所 | Git |
|---|---|---|
| 開発用の venv | `~/.venvs/scriptfy`（リポジトリと iCloud の外） | 対象外 |
| 生成した候補や実行結果（将来） | `.scriptfy-work/` | 対象外 |
| テストの一時領域 | pytest の `tmp_path`（OS の一時ディレクトリ） | 対象外 |
| Scriptfy の状態（将来） | `~/.local/state/scriptfy/`（設計 §16） | リポジトリの外 |
| 認証情報（`.env`、`*.pem`、`*.key`、`credentials.json` など） | 置かない | 対象外（.gitignore） |
