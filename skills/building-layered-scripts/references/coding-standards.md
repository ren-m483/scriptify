# コーディング規約（scriptify で作るスクリプト）

この規約は、L0〜L4の多層構造スクリプトを**利用者が自分で直せて、壊れにくく、困ったときに次の行動が分かる**ものにするためのものです。
機械的に確認できる項目は `scripts/check_conventions.py` が自動でチェックします（表の「自動」列が ✓ の項目）。

目次：1. 実装ルール／2. 命名規則／3. コメントの書き方／4. ユーザーファースト設計／5. リファクタリング／6. ベストプラクティス／7. レビュー用チェックリスト

---

## 1. 実装ルール

| # | ルール | 理由 | 自動 |
|---|---|---|---|
| R1 | Pythonは標準ライブラリだけで書く（3.9以上で動く書き方） | インストール作業なしで、どのPCでも動く | |
| R2 | 部品の間の出力はすべて UTF-8。PowerShellは Windows PowerShell 5.1 で動く書き方にし、.ps1 は BOM 付き UTF-8 で保存して `[Console]::OutputEncoding` を UTF-8 にする。Pythonの部品は run_all.py が UTF-8 モードで起動する（定期実行は `-X utf8`） | 日本語Windowsでは何もしないと Shift_JIS になり、文字化けや停止の原因になる。5.1 は BOM のないファイルを Shift_JIS として読む | ✓（BOM） |
| R3 | パスは `BASE = Path(__file__).resolve().parent` からの相対で組み立てる。`C:\Users\...` や `/Users/...` を直接書かない | フォルダを移動・共有しても動く | ✓ |
| R4 | 変わりやすい値（宛先、時刻、文面、ファイル名）はコードに書かず、L0の `config/` に置く | 利用者がコードを触らずに直せる | |
| R5 | ファイルの読み書きは必ず encoding を指定する。普段は `encoding="utf-8"`、Excelで保存したCSVなど Shift_JIS のファイルは `encoding="cp932"` と明示する | 実行環境によって既定の文字コードが違う（UTF-8モードでは UTF-8、日本語Windowsの通常は cp932）ため | ✓ |
| R6 | 終了コードは 0=成功 / 1=人の確認が必要 / 2=エラー の3つだけ（Python・PowerShell とも）。AppleScript は osascript がエラー時に必ず1を返すため、run_all.py が2として扱う。人の確認が必要なときは `REVIEW:` で始まる文字列を返す | L3・L4とAIが結果を判断できる | ✓ |
| R7 | すべての部品に `--dry-run`（PowerShellは `-DryRun`）を付ける | 外部に影響を与えずに確認できる | ✓ |
| R8 | 送信・削除・上書き・課金などの元に戻せない操作は、`--execute` を付けたときだけ実行する。Pythonは `if args.execute:` の中か `if not common.confirm_execute(args, "操作の名前"): return ...` のあと、PowerShellは `if ($Execute) { ... }` の中か `if (-not $Execute) { ...; exit 0 }` のあと、AppleScriptは `if isExecute then ... end if` の中に書く | 誤実行を防ぐ | ✓（送信・削除らしき処理がガードの内側にあるか。PowerShell・AppleScript は括弧や if の対応を数える簡易判定） |
| R9 | 同じ日に2回実行しても結果が壊れないようにする。`common.already_done("キー")` で確かめ、終えたら `common.mark_done("キー")`。やり直すときは `--rerun` | 再実行や定期実行の重複に強くなる | |
| R10 | パスワードやAPIキーをコード・設定ファイルに書かない。環境変数かOSの資格情報ストア（Windows資格情報マネージャー、macOSキーチェーン）から読む | 漏えい防止 | ✓ |
| R11 | `subprocess` は引数をリストで渡し、`shell=True` を使わない | パスの空白や記号で壊れない、コマンド注入を防ぐ | ✓ |
| R12 | 外部アプリやネットワークを待つ処理にはタイムアウトを付ける | 定期実行が止まったままにならない | |
| R13 | 日付と時刻は `common.now()` で取る（設定の `timezone`、既定は Asia/Tokyo） | サーバーやCIで動かしたときにずれない。Windows版Pythonはタイムゾーンのデータを持たないが、Asia/Tokyo は UTC+9 で代用して動く | |
| R14 | 共通処理（設定の読み込み、JSONの読み書き、ログ、エラー表示、通知、R8・R9・R13の機能）は `common.py` を使い、各部品で書き直さない | 修正が1か所で済む | |

## 2. 命名規則

### ファイル

| 対象 | 形式 | 例 | 自動 |
|---|---|---|---|
| L1・L2の部品 | `NN_動詞_対象.py`（NNは2桁の実行順、英小文字とアンダースコア） | `01_build_mail.py`、`03_check_mail.py` | ✓ |
| OS別の部品 | `NN_動詞_対象_win.ps1` / `NN_動詞_対象_mac.applescript` | `02_draft_outlook_win.ps1` | ✓ |
| L2の部品 | 動詞を `check` で始める | `03_check_notify.py` | ✓ |
| 中間ファイル | `work/NN_部品名.json`（作った部品と同じ番号・名前） | `work/01_build_mail.json` | |
| 設定 | `config/settings.json`、素材は `config/templates/` | `config/templates/start.txt` | |
| ログ | `logs/YYYYMMDD.log` | `logs/20261209.log` | |

工程を途中に追加するときは番号を振り直す。`02a_` のような枝番は使わない（実行順が分かりにくくなるため）。

### コードの中

| 対象 | Python | PowerShell |
|---|---|---|
| 関数 | `snake_case`、動詞から始める（`build_subject`、`load_config`） | `Verb-Noun`、承認済みの動詞を使う（`Get-MailData`、`New-OutlookDraft`） |
| 変数 | `snake_case`、中身が分かる名前（`mail_to`、`today`） | `$camelCase`（`$mailData`） |
| 定数 | `UPPER_SNAKE_CASE`（`BASE`、`WEEKDAYS_JA`） | `$UPPER_SNAKE` は使わず `$script:` スコープの変数にする |
| 真偽値 | `is_` / `has_` / `should_` で始める（`is_holiday`） | `$isHoliday` |
| 設定のキー | `snake_case`、単位を名前に入れる（`timeout_seconds`、`run_at_hhmm`） | 同じ |

`data`、`tmp`、`x`、`flag` のような中身の分からない名前は使わない（ループの `i` などは除く）。

## 3. コメントの書き方

### ファイルの先頭（必須）

すべての部品の先頭に、次の項目を持つ説明を書く。利用者がファイルを開いたとき最初に読む場所なので、日本語で書く。

```python
"""L1 01_build_mail: 今日の日付と曜日をテンプレートに入れて、件名・本文・宛先を作る。

入力:      config/settings.json, config/templates/start.txt
出力:      work/01_build_mail.json
終了コード: 0=成功 / 2=エラー
使い方:    python3 01_build_mail.py [--dry-run]
変更する場所: 文面は config/templates/start.txt、宛先は config/settings.json の mail_to
"""
```

必須の項目：**層と名前と役割（1文）／入力／出力／終了コード／使い方**（チェック対象 ✓）。「変更する場所」は設定を使う部品では書く。

### コードの中

- **「何をしているか」ではなく「なぜそうしているか」を書く**。コードを読めば分かることは書かない

  ```python
  # 悪い例: 日付を文字列にする
  # 良い例: Outlookの件名検索で一致させるため、ゼロ埋めの MM/DD にそろえる
  ```
- 業務のルールや例外は必ず書く（例：「祝日はテレワーク連絡が不要なため終了コード0で何もしない」）
- 未完成の箇所は `TODO(scriptify): 内容` の形で書く。完成時に0件にする（チェック対象 ✓）
- コメントアウトしたコードを残さない。履歴はGitに任せる
- 関数には、引数・戻り値が名前から分からない場合だけ1〜3行の説明を付ける

## 4. ユーザーファースト設計

利用者はプログラマーとは限らない。**画面に出る文章は、利用者が次に何をすればよいか分かる日本語にする。**

| # | ルール | 例 |
|---|---|---|
| U1 | エラーは「何が起きたか」＋「どうすればよいか」＋「どこを直すか」の3点で出す | `宛先が設定されていません。config/settings.json の mail_to にメールアドレスを入れてください。` |
| U2 | 利用者向けの画面にスタックトレースを出さない。詳しい情報はログに書き、`--debug` のときだけ画面にも出す | |
| U3 | 起動直後に設定を確認し、足りない・形式が違う項目をまとめて知らせる（1つ直すたびに次のエラーが出る状態にしない） | `common.load_config(required=[...])` |
| U4 | `--help` に、実際に打てるコマンド例を載せる | `例: python3 run_all.py --from 02` |
| U5 | 成功時の表示は1〜2行。「何ができたか」と「次にすること」を書く | `下書きを作成しました。Outlookで内容を確認して送信してください。` |
| U6 | 既定は安全な側にする（dry-runで確認できる、送信しない、上書きしない） | |
| U7 | 設定の意味は `config/README.md` にまとめ、キーごとに説明・例・既定値を書く | |
| U8 | 通知の文面は、通知だけ読めば状況が分かるように書く（ツール名・結果・次の行動） | `【テレワーク連絡】下書きを作成しました。確認して送信してください。` |
| U9 | 時間のかかる処理は、開始と終了を1行ずつ出す。途中経過を大量に出さない | |
| U10 | 利用者が直す場所は L0 の1か所にまとめる。同じ値を複数のファイルに書かせない | |

## 5. リファクタリング

### いつするか（目安）

| きっかけ | 対応 | 自動 |
|---|---|---|
| 関数が40行を超えた | 小さな関数に分ける | ✓（警告） |
| ファイルが200行を超えた | 役割が2つ以上ないか確認し、部品を分ける | ✓（警告） |
| 同じ処理が2つ以上の部品にある | `common.py` に移す | |
| コードに変わりやすい値が書いてある | L0の設定に出す | |
| 1つの部品が2つの外部操作をしている（例：本文を作りつつOutlookも操作） | 部品を分けて番号を振り直す | |

### 進め方

1. **先に今の動きを固定する**：dry-runの出力と `work/` の中間ファイルを保存しておき、変更後と比べられるようにする
2. **小さく1つずつ変える**：名前の変更、関数の切り出し、ファイルの分割を一度に混ぜない
3. **動きを変えるリファクタリングはしない**：機能の追加や修正は別の変更として行う
4. **外から見える約束を守る**：終了コード、中間ファイルの形式、設定のキー、コマンドの引数は変えない。変える場合は設計書を更新し、利用者に知らせる
5. **変更後に確認する**：保存しておいた出力と比べ、`check_conventions.py` とテストを実行する

## 6. ベストプラクティス

- **1つの部品は1つの役割**。説明が「〜して、〜する」と2つになったら分ける
- **計算と入出力を分ける**。日付計算や文面の組み立ては純粋な関数にし、ファイルやアプリの操作は `main()` の中に置く。純粋な関数はテストしやすい
- **部品ごとにテストを書く**：`tests/test_NN_名前.py`。少なくとも正常な入力1件と、異常な入力1件
- **Pythonは型ヒントを付ける**（`def build_subject(today: date, name: str) -> str:`）
- **文字列の組み立ては f-string**、パスは `pathlib`
- **例外は握りつぶさない**。`except Exception: pass` は禁止。捕まえたら、ログに書いて終了コード2で終わる
- **ログは1工程1〜2行**：開始、終了、終了コード、短い結果
- **依存するアプリやバージョンは README に書く**（例：Outlook デスクトップ版が必要、新しいOutlookでは COM が使えない）

## R8 の自動チェックの範囲

規約チェックが「元に戻せない操作」とみなすのは次の一覧だけ。一覧にない操作（外部サービスへの送信、ファイルの上書きなど）は、チェックに頼らずレビューで確かめる。

| 言語 | 対象 |
|---|---|
| Python | `os.remove`・`os.rmdir`・`os.replace`、`shutil.move`・`shutil.rmtree`、`.unlink()`・`.rmdir()`（Path など）、`sendmail`・`send_message`、COM の `.Send()`・`.Delete()`、`subprocess`（run・call・check_call・check_output・Popen）で最初の単語が rm・rmdir・del・rd・erase・mv・move のもの |
| PowerShell | `Remove-Item`、`Send-MailMessage`、`.Send()`、`.Delete()` |
| AppleScript | `send`、`delete` |

ガードとみなすのは、条件が素直に「--execute が付いている」ことを表すときだけ。

| 言語 | ガードになる | ガードにならない |
|---|---|---|
| Python | `if args.execute:`、`if args.execute and ok:`、`if common.confirm_execute(...):`、前に `if not args.execute: return` | `if not args.execute:` の中、`if args.no_execute:`、`if args.execute or force:`、ガードの `else:` 側 |
| PowerShell | `if ($Execute) {`、`if ($Execute -and $ok) {`、前に `if (-not $Execute) { exit 0 }`（`!$Execute` も可） | `if (-not $Execute) {` の中、`-or` を含む条件、`else` 側 |
| AppleScript | `if isExecute then`、`is true`・`= true`・`and` 付き、前に `if not isExecute then return ...` | `if not isExecute then` の中、`or` を含む条件、`else` 側 |

## 自動チェックの対象外にするとき

規約チェックの誤検知で、どうしても直せない行だけ、行末に規約番号つきで書く。

```python
# テストで使うダミーの値で、本物のパスワードではない
password = "dummy-for-tests"  # scriptify: ignore[R10]
```

- 複数の規約は `ignore[R5,R10]`
- 番号のない `# scriptify: ignore` は受け付けない（警告になり、指摘も消えない）。何でも黙らせられるのを防ぐため
- 使ったときは、その理由を同じ行か直前の行のコメントに書く

## 7. レビュー用チェックリスト

部品を完成扱いにする前に確認する。

- [ ] `python3 scripts/check_conventions.py <ツールのフォルダ>` がエラーなし
- [ ] ファイル名と関数名が命名規則どおり
- [ ] 先頭の説明に、役割・入力・出力・終了コード・使い方がある
- [ ] 変わりやすい値が L0 に出ていて、`config/README.md` に説明がある
- [ ] エラー表示が「何が起きたか＋どうすればよいか＋どこを直すか」になっている
- [ ] `--dry-run` で外部に何も起きない
- [ ] 元に戻せない操作は `--execute` のときだけ動く（`common.confirm_execute` / `$Execute`）
- [ ] 2回続けて実行しても壊れない（`common.already_done` / `mark_done`）
- [ ] 日付と時刻は `common.now()` で取っている
- [ ] .ps1 が BOM 付き UTF-8
- [ ] 部品のテストがあり、通る
- [ ] `TODO(scriptify)` が0件
