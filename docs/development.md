# 開発環境の導入・撤去・テスト手順

対象: macOS、Python 3.12（D-3）。コマンドはリポジトリのルートで実行する。

## venv の場所（重要）

リポジトリは `~/Projects/Scriptfy` に置く（D-11。iCloud の対象外）。venv は `~/.venvs/scriptfy` に作る（D-10）。以下では `VENV` と書く。

```bash
VENV="$HOME/.venvs/scriptfy"
```

**リポジトリや venv を iCloud Drive（`~/Documents`、`~/Desktop`）の下に置かないこと。** iCloud はファイルに macOS の hidden フラグを後から付けることがある。Python 3.12.13 は hidden フラグの付いた `.pth` を読み込まないので、editable install が時間がたってから壊れる（2026-12-14 に実際に起きた。`docs/evidence/STEP-00-02/test-results.txt` の D 節）。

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

現時点で動くのは `--help`、`--version`、`inventory`（`--personal-root DIR`、`--project-root DIR`、`--add-dir DIR`、`--plugin-root DIR`、`--format json`、`--output FILE`。指定したフォルダだけを読み取り専用で棚卸しする。personal ルートの中の同期 Skill も読む）。STEP 02-01 から、`provenance`（各 Skill の出所と、申告の反映。読み取り専用）と `declare`（利用者が端末で出所を申告する。`--state-dir DIR`）もある。STEP 02-02 から、`rights`（各 Skill のライセンスが許すことと、承認のゲートの見込み。読み取り専用）、`approve`（利用者が端末で、1つの操作を1回だけ承認する）、`authorize`（ゲートの答え。`--consume` で承認を消費）もある（`docs/specs/rights.md`）。STEP 02-03 から、`classify`（Claude が作った分析文書を検証し、型 A/B/C か D（保留）、点数、変換の順位を出す。読み取り専用。`--analysis FILE`、`--frequency ID=WORD`）もある（`docs/specs/classification.md`、合成の分析例は `docs/examples/analysis/`）。STEP 02-04 から、Claude Code の Skill `/scriptfy`（`skill/scriptfy/`。導入は `docs/procedures/install-v0.1.md`、仕様は `docs/specs/skill-interface.md`）と、それが使う `analyze`（権利ゲートを通った Skill にだけ分析の依頼を返す）、`classify --analysis -`（標準入力の分析文書）がある。STEP 03-01 から、`plan`（変換計画 `plan.json` の `check`＝検査と要件-テスト対応表、`freeze`＝承認を受けて計画と評価基準のハッシュを固定、`verify`＝凍結後に変わっていないかの確認。`--cases-root DIR`）と、計画のハッシュに結びつけた承認 `approve --operation plan --plan FILE` がある（`docs/specs/plan.md`、最初の計画は `docs/examples/plan/csv-sales-summary.json`）。STEP 03-02 から、`convert`（`prepare`＝計画のハッシュに結びつけた承認を使い切って、候補を書く空のステージング領域を作り Claude への依頼を返す、`check`＝候補を読むだけで検査し問題をすべて挙げる、`seal`＝合格した候補のハッシュを manifest に書く。`--frozen FILE --cases-root DIR`）と、`approve --operation convert --plan FILE` がある。候補のコードは読むだけで実行しない（`docs/specs/candidate.md`、最初の候補は `docs/examples/candidate/csv-sales-summary-scriptfy/`）。STEP 03-03 から、`convert check` と `seal` は候補の文字列を静的に検査し（`scriptfy.security`、規則集 `static-1`、`docs/specs/security-static.md`）、結果を `static`（K01 の結果を含む）に出す。**静的な合格は実行の許可ではない**（`execution_allowed` は常に `false`。実行は 03-04 の隔離ランナーだけ）。STEP 03-04 から、`convert env`（Docker・固定イメージ・隔離の実測を調べる。承認なし。0 準備できた、5 BLOCKED）と `convert run`（封印した候補を、凍結した計画の全ケースでコンテナの中でだけ動かして K02 を出す。`approve --operation validate --plan FILE --candidate-hash HASH` の承認が要る。ホストでは動かさない。`docs/specs/runner.md`、ADR 0004）がある。STEP 04-01 から、`convert validate`（`convert run` と同じ門と承認で全ケースを隔離実行し、元 Skill の実行結果 `--original-results FILE` と並べて判定する。判定は `pass`（`VALIDATED`。`READY` ではない）・`fail`・`incomplete`。台帳 `validations.json`。失敗のあとの修正は 2 回まで、3 回目で止まる。`docs/specs/validation.md`、ADR 0005）がある。Docker 実機のテストは `@pytest.mark.docker`（Docker Desktop が動いていて固定イメージがあるときだけ動き、なければ理由つきでスキップ）。それ以外のサブコマンドは終了コード 2 で拒否し、この版で出せない出力（表、`--output` なしで 16 KiB を超える JSON）は終了コード 8 で止める。Claude Code の一覧との照合は `docs/procedures/skills-crosscheck.md`。出力の項目は `docs/specs/inventory.md`。 STEP 04-02 から、`convert benchmark SKILL_ID --results FILE [--report-dir DIR]` が、記録された計測結果（元と候補を新しいセッションで交互に各 3 回以上測ったもの）を読んで、品質の同等性・合計トークンの中央値（30% 以上の削減）・実時間の中央値（トークンが不変以下で 20% 以上の短縮）・損益分岐を判定し、`comparison.json`／`comparison.md` と台帳 `benchmarks.json` に残す（`pass`＝`READY` は終了コード 0、`hold` は 4、`unverified`＝`PERFORMANCE_UNVERIFIED` は 7。検証済み（`VALIDATED`）の候補だけ。モデルも Docker も承認も使わない。仕様は `docs/specs/benchmark.md`）。計測そのもの（モデルの費用がかかる）は `docs/evidence/STEP-04-02/run_benchmark.py` で、利用者の承認のもとで行う。 STEP 04-03 から、`convert deploy SKILL_ID --frozen F --cases-root C --target-root DIR [--preview]` が、READY（検証 `pass` と ベンチマーク `pass`）の候補を、規則どおりの別名（`<name>-scriptfy`、64 字を超えるときは短縮）の新しい Skill として、**隔離したテスト用の Skill フォルダにだけ**、原子的に置く（承認 `approve --operation deploy --plan FILE --candidate-hash HASH --target-root DIR`＝ベンチマーク記録・別名・フォルダに結びつく。ロック、ジャーナル `deployments.json`、競合・制限・予約語は止める。元の Skill には書かない。`.claude` や `synced` を含む実環境のフォルダは閉じている＝終了コード 8。更新は 04-04、実環境は 04-05。`--preview` は何も書かず承認も使わない。`docs/specs/deployment.md`、ADR 0007）。 STEP 04-04 から、`convert deploy` は置いてある世代が手つかず（`DEPLOYED`）なら**更新**になり（元が変わっていれば `stale` で止める）、`rollback SKILL_ID --target-root DIR [--alias A] [--preview]` が、Scriptfy が置いた派生物だけを、承認のあとで**初回の撤去か前の世代への復元**にする（承認 `approve --operation rollback --target-root DIR`＝見えた世代・フォルダの状態に結びつく。手編集は差分を示し、`quarantine/` に退避してからでないと消さない。途中で終わった適用や巻き戻しの復旧も、同じ `rollback`＋承認。`.claude`・`synced` は 8 のまま。状態は `docs/specs/deployment-states.md`、ADR 0008）。 STEP 04-05 では、実機 E2E の手順（世界の作り方、各段階で【私】と【あなた】がやること、止まる条件）を `docs/procedures/e2e-v0.2.md` に書いた（適用以降は、判定が `HOLD` のため未実施）。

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

## 実行時の依存

実行時の依存は PyYAML だけ（`pyproject.toml` の `dependencies`、版は `==` で固定。STEP 01-02 でユーザーが承認。`docs/evidence/STEP-01-02/yaml-decision.md`）。開発環境では `requirements-dev.lock` に含め、ハッシュを確かめて入れる。導入の手順2で入る。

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
| リポジトリ | `~/Projects/Scriptfy`（iCloud の外） | — |
| 開発用の venv | `~/.venvs/scriptfy`（リポジトリと iCloud の外） | 対象外 |
| 生成した候補や実行結果（将来） | `.scriptfy-work/` | 対象外 |
| テストの一時領域 | pytest の `tmp_path`（OS の一時ディレクトリ） | 対象外 |
| Scriptfy の状態（将来） | `~/.local/state/scriptfy/`（設計 §16） | リポジトリの外 |
| 認証情報（`.env`、`*.pem`、`*.key`、`credentials.json` など） | 置かない | 対象外（.gitignore） |
