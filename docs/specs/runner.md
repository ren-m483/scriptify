# 隔離ランナー（候補の実行）の仕様

- **版:** STEP 03-04（2026-12-17）。コード: `src/scriptfy/runner.py`（docker を呼ぶ）、`isolated_run.py`（候補とケースを読んで 1 ケースずつ実行）、`casecheck.py`（判定）、`schema.py`（JSON Schema の部分集合）。CLI: `scriptfy convert env`、`scriptfy convert run`。承認: `scriptfy approve --operation validate --plan FILE --candidate-hash HASH`。
- **関連:** 設計書 §7.3・§9.2・§10.2・§11.1・§15、ADR 0002 §7、ADR 0004、`docs/specs/candidate.md`、`docs/specs/security-static.md`、受入条件 `docs/evidence/STEP-03-04/acceptance.md`。
- **範囲:** 封印した候補を、凍結した計画の全ケースで、**コンテナの中でだけ**動かして判定する（K02）。ホストで動かす経路はない。

## 1. 守ること

1. 候補のコードは、ホストの Python で実行・import・評価しない。ホストが起動するプログラムは `docker` だけ（引数の配列。`shell=True` なし）。AST のテスト（`tests/security/test_runner_safety.py`）が確かめる。
2. Docker が使えない、イメージが固定のものでない、隔離が**実測で**成り立たない、ホストの空きが足りない、のどれでも `BLOCKED`（終了コード 5）。**ホストでの実行に切り替えない。** Docker Desktop も起動しない。
3. 静的検査や承認の通過だけで安全とはみなさない。実際の防御はコンテナで、`execution_allowed`（`security.py`）は常に `false` のまま。

## 2. コンテナの形（`runner.run_argv`）

| 項目 | 値 |
|---|---|
| イメージ | `python@sha256:5b5fe805…ec15016`（公式 `python:3.12-slim`。ダイジェストで固定。`--pull never`） |
| ユーザー・権限 | `--user 65534:65534`、`--cap-drop ALL`、`--security-opt no-new-privileges`、`--read-only` |
| ネットワーク・IPC | `--network none`、`--ipc none` |
| 資源 | `--memory 512m`（swap 同量）、`--pids-limit 64`、`--cpus 1`、`--tmpfs /tmp:rw,noexec,nosuid,size=64m`、`--ulimit fsize=1048576`（1 ファイル 1 MiB）、`nofile=64:64`、`core=0` |
| ログ | `--log-driver none`（出力は添付で読む。VM のディスクに残さない） |
| マウント | `/work`（候補のコピー、読み取り専用）、`/in`（入力のコピー、読み取り専用）、`/out`（空、書き込み可）。`--mount type=bind`。`-v` は使わない |
| 環境変数 | `HOME=/tmp`、`PYTHONDONTWRITEBYTECODE=1`、`PYTHONUNBUFFERED=1`、`PYTHONUTF8=1` とイメージの既定だけ。ホストの変数は渡さない（docker クライアントにも `PATH`・`HOME`・`DOCKER_*`・`TMPDIR` だけ） |
| 起動 | `python3 -I scripts/run.py --input /in/request.json --out /out`（manifest の `command` から作る） |
| 起動（入力ファイルを直接渡す形） | `python3 -I scripts/run.py --csv /in/<入力ファイル名> --out /out`（`command` に `{input_path}` があるとき。入力ファイル名は `[A-Za-z0-9][A-Za-z0-9._-]{0,63}` で `request.json` 以外。ケースごとに引数を作り、`/in` には入力ファイルだけを置く） |
| 名前とラベル | `--name scriptfy-run-<16 桁>`、`--label scriptfy.run=<ID>`、`--label scriptfy.pid=<ホストの pid>` |

`--rm` は使わない。終了後に `docker inspect` で `OOMKilled` を読み、`docker rm --force` で自分で消し、ラベルで残りがないことを確かめる。

## 3. ホスト側の見張り（`runner.execute`）

20 ms ごとに次を調べ、超えたら `docker kill`（CLI を止めてもコンテナは止まらない）してから結果を「失敗」にする。

| 見張り | 上限 | `killed_reason` |
|---|---|---|
| 時間 | manifest の `timeout_seconds`（≤ 60） | `timeout` |
| 標準出力 | manifest の `stdout_max_bytes`（≤ 16 KiB）。それ以上は読み捨て | `stdout_limit` |
| 標準エラー | 16 KiB | `stderr_limit` |
| `/out` | 合計 4 MiB、20 件、1 ファイル 1 MiB、平らな安全な名前（`[A-Za-z0-9][A-Za-z0-9._-]{0,63}`）の通常ファイルだけ | `out_limit` |
| メモリ | コンテナの上限（OOM は `OOMKilled`） | （`oom_killed`、終了コード 137） |

`/out` を読むときは何も辿らない（`lstat`、`O_NOFOLLOW`、通常ファイルだけ）。リンク・フォルダ・特殊ファイル・不正な名前は違反として報告し、読まない。実行用のフォルダ（`<state>/runs/<ID>/{work,in,out}`、0700 の下）は終わりに必ず消す（候補が権限のないフォルダを作っても消す）。

**防げないこと:** 見張りの間隔のあいだの書き込み。実測の書き込み速度は約 330 MB/s なので、20 ms で約 7 MB まで増えうる。実行の条件に「ホストの空き 256 MiB 以上」を置いて吸収する。時間の上限は `docker run` の開始から数えるので、コンテナの起動（約 0.5 秒）を含む。

## 4. 環境チェック（`convert env`、`runner.check_environment`）

順に、`docker_cli`（docker が見つかる）→ `docker_daemon`（`docker version` が答える）→ `image`（固定のダイジェストが手元にある）→ `disk`（空き 256 MiB 以上）→ `isolation`。最後は、Scriptfy 自身の固定の確認コード（`runner.PROBE`）を**候補と同じオプションで**コンテナで動かし、次を測る。1 つでも満たさなければ BLOCKED。

uid・gid が 65534、`CapEff` が 0、`NoNewPrivs` が 1、`/`・`/work`・`/in`・`/etc` に書けない、`/out`・`/tmp` に書ける、`/tmp` は `noexec`、外部の IP に接続できない（errno 101）、名前が引けない、`/Users`・`/host_mnt`・`/Volumes`・`/private`・Docker ソケットが見えない、マウントが `/work`・`/in`・`/out`・`/tmp` と標準のシステム領域だけ、環境変数が固定値とイメージの既定だけ、メモリ上限 512 MiB・PID 上限 64。

## 5. `convert run` の順序と終了コード

1. 計画が対応範囲か（外部パッケージなし、`allowed_domains` が空、比較は `parsed_json_equal`〔`ordered_arrays`・`numeric_tolerance` は可、`normalizations` は空だけ〕、入力の契約は「必須の文字列プロパティが 1 つだけ、`additionalProperties: false`」、Schema は対応するキーワードだけ）。対応外は **8**。
2. 凍結ファイル・ケース・元 Skill が不変か（変われば **6**）。権利と承認のゲート。
3. ステージング領域がない → **2**。封印されていない・封印後に変わった・静的検査の指摘がある → **4**。
4. `validate` の承認があるか（なし・他の操作・他の候補・他の計画・期限切れ・使用済みは **3**。次に打つ `approve` のコマンドを示す）。
5. 候補とケースを読み直して検証（変わっていれば **6**。承認は使わない）。
6. 環境チェック（BLOCKED は **5**。承認は使わない）。
7. **承認を使い切る**（ここで初めて。最後の瞬間に取られていたら **3** で何も動かさない）。
8. 全ケースを 1 つずつコンテナで実行。実行できなかったケースがあれば残りは動かさず、K02 は `not_run`（**7**）。全ケース合格は **0**、不合格のケースがあれば **4**。

承認は 1 回限りで、実行して候補が不合格でも戻らない。

## 6. 1 ケースの判定（`casecheck.judge`）

停止の理由がない → 終了コード（`ok` は 0、`error` は 2）→ 標準出力が**厳密に 1 行**の JSON（重複キー・NaN・不正な UTF-8 は拒否）で `output.schema` に一致し、`status`・`artifacts` が期待と一致 → `/out` は `result.json` だけ → 結果が `result.schema` に一致し、期待結果と等しい。標準エラーは判定に使わず、短くして報告に出す（最大 300 文字、escape と秘密らしい形の置換）。**K02 は、凍結した全ケース（独立ケースを含む）が合格したとき**だけ pass。

## 7. 限界

- コンテナは Docker Desktop の VM のカーネルを共有する。強い境界だが完全ではない。危険度の高い外部のコードは、コンテナの中でも実行しない。
- 合格は「凍結したケースで期待どおりだった」ことで、すべての入力で正しいことではない。元 Skill との比較は STEP 04-01。
- 対応する入力の契約は 1 つ（CSV の経路を 1 つ取る形）だけ。複数ファイル、ネットワーク、外部パッケージは 8 で止まる。
- 見張りは 20 ms 間隔なので、`/out` への書き込みの瞬間的な量は防げない（§3）。
- スキーマの `pattern` はホストで照合するので、繰り返しのグループ・後方参照・`(?` の形・無制限の繰り返しが 3 つ以上の正規表現は対応外（8）。値は 1024 文字まで。
