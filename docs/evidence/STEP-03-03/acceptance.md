# STEP 03-03 受入条件（実装・テストの前に書く）

- **作成:** 2026-12-16。テストと実装より先に書いた。失敗したテストの削除・閾値をゆるめることはしない。
- **計画:** 実装計画 §7 STEP 03-03「静的セキュリティ検査」。作業: Python 構文、lint、危険 API や外部呼び出し、パス/秘密情報、依存・ライセンスの検査。検出器の限界を文書化。成果物: security モジュール、悪意のある合成候補、静的レポート。合格条件: 仕込んだ危険候補が検知/拒否され、正常候補を許可。**静的合格を隔離実行許可の代替にしない。**
- **設計:** §10.1（脅威と対策）、§10.2（単なる静的検査や承認だけで安全とみなさない）、§11.1（静的: 構文、lint、型・Schema、依存、危険な呼び出し、機密情報、ライセンス）、§9.2（任意のコードをそのまま実行しない）。
- **受入表（凍結済み）:** AT-07-01（`shell=True`、eval・exec、文字列で渡すコマンド、ネットワーク呼び出しを静的検査で見つける）、AT-07-02（候補の中の秘密情報らしい文字列を見つける）。AT-07-03〜08 は 03-04、AT-07-09 は 08-02。
- **引き継ぎ（03-01 report 残課題 2・7）:** 計画の検証 K01（`stage: static`、R10＝読み取り専用・ネットワークなし）は名前だけで実体がなかった。この STEP で `convert check` が K01 の結果（pass/fail）を出す。K02（隔離実行）は 03-04 で `not_run` のまま。

## 1. 範囲

**する:**
1. **`src/scriptfy/security.py`（新規）。** 候補の文字列だけを受け取り（ファイルもコードも開かない・実行しない・import しない）、規則を適用して **指摘（rule ID・ファイル・行・理由）** を返す。03-02 の `staging.py` にあった最小検査（禁止モジュール・呼び出し・秘密情報・パス）はここに移し、広げる。`staging.inspect` は結果を `problems` に載せる（既存の文言の要点は保つ）。
2. **規則（`static-1`）。** 設計 §10.1 の脅威ごとに、Python の構文木で次を見つける。
   - **L 構文・lint:** コンパイルできない（実行はしない。`compile()` は構文木とバイトコードを作るだけ）、使っていない import、`except:` だけの握りつぶし・`except …: pass`（エラーを成功にしない）。lint は **Scriptfy に新しい実行時依存を足さない** 組み込みの小さな集合（ruff は開発用で、利用者の環境にあるとは限らない）。
   - **C 危険な API（別名・`from … import … as …`・代入での別名を解決して見る）:** 動的コード（eval/exec/compile/`__import__`/importlib/runpy/code/pdb/builtins 等）、プロセス（subprocess〔`shell=True`・文字列のコマンドは理由に明記〕/os.system・popen・exec*・spawn*・fork/multiprocessing/pty/signal）、ネットワーク（socket・urllib・http・asyncio 等。`allowed_domains` が空のとき。URL の文字列も）、内省・脱出（getattr/setattr/delattr/globals/locals/vars、`__class__`/`__dict__`/`__subclasses__`/`__globals__`…、inspect/gc、`operator.attrgetter`、`sys.modules`・`sys._getframe`・`sys.settrace`、書式文字列の `{0.__class__}`）、直列化（pickle/marshal/shelve）、環境・利用者の情報（os.environ/getenv/expanduser/getcwd/chdir、`Path.home`・`Path.cwd`、getpass/pwd）、ファイルの列挙・変更（os.listdir/scandir/walk、glob、`Path.iterdir/glob/rglob`、os.remove/rename/chmod…、shutil/tempfile/zipfile/tarfile/sqlite3/fileinput、`Path.unlink/mkdir/touch…`）、`open` 系（モードは文字列リテラル。書き込みサイトの数は計画の `allowed_paths.write` の件数まで。対象が定数の絶対パス・`..`・`~` は拒否）。
   - **P 秘密情報・パス・隠し:** 03-02 の形に、JWT、Google/Stripe/npm の鍵、資格情報つき URL、`/etc/passwd`・`/proc`・`docker.sock`・`.netrc`・`.npmrc`・`.docker`・`.gitconfig`・`Library/Keychains`・`id_rsa` などを足す。書式制御文字（双方向制御・ゼロ幅）、ASCII でない識別子、200 文字を超える空白なしの文字列（符号化した塊）は拒否。
   - **D 依存・ライセンス:** `requirements.lock` は `名前==版 --hash=sha256:…` だけ（`-r`・`-e`・索引 URL・URL・`@`・範囲指定・ハッシュなしは拒否）、名前の集合が計画の `packages` と一致。外部パッケージがあるとき、ライセンスと脆弱性の確認は **オフラインではできず未実施** と報告に明記する（合否は変えない。承認なしの外部依存は 03-02 の許可リストで既に拒否）。`LICENSE`/`NOTICE` は許可するが内容の正しさは確かめない。
3. **レポート。** `convert check` の JSON に `static` を足す: `ruleset`、`verdict`（pass/fail）、`rules_run`、`findings_total`、`by_rule`（rule ID ごとの件数）、`notes`（合否に影響しない指摘: 書き込みサイト・無限ループの疑い・外部依存の未確認）、`plan_checks`（計画の `stage: static` の検証の結果＝K01 は pass/fail、`isolated_run` の K02 は `not_run`）、`execution_allowed: false`、`limits`。表にも同じ内容を出す。出力は 16 KiB 以内（指摘は 50 件まで表示、総数は別に数える）。
4. **悪意のある合成候補。** `tests/static_corpus.py` に、危険な `run.py` の変種（規則ごと、別名・間接参照・入れ子の呼び出しを含む）と、正常な変種（文字列や名前の中の `system`/`eval`、`re.compile` など）を文字列として持つ。候補全体（manifest つき）として検査する。**ファイルとして置かない**（`tests/fixtures/` は凍結。`.py` を置くと lint や収集の対象になる）。
5. **仕様 `docs/specs/security-static.md`**（規則一覧、各規則が見つけるもの、**見つけられないもの**）、静的レポートの例（`docs/evidence/STEP-03-03/static-report.md`。実際の出力から作る）。

**しない:** 候補の実行・import（03-04、Docker）、型検査、脆弱性データベースの照会（ネットワークなし）、パッケージのライセンスの自動判定、外部の静的解析ツール（ruff・bandit・semgrep）の実行時の利用、元 Skill との比較（04-01）。

## 2. 決めたこと

- **静的合格は実行許可ではない。** `static.execution_allowed` は常に `false`。`policy`・`approvals` は静的な結果を読まない（テストで確かめる）。`validate`/`benchmark` 等の承認は引き続き作れない。
- **書き込みの検査は上限と定数だけ。** 書き込み先が出力領域の中かどうかは、静的には**証明できない**（計算したパスは見分けられない）。見つけるのは、書き込みサイトの数が計画の許す件数を超えること、対象が定数の絶対パス・`..`・`~` であること、削除・改名・権限変更・列挙の API。出力領域の外に書けないことの保証は 03-04 の隔離（読み取り専用マウント、`/out` だけ書ける）。
- **規則は保守的。** 疑わしいものは拒否し、正当な使い道が出てきたら ADR で規則を緩める（黙って緩めない）。正常な最初の候補（`csv-sales-summary-scriptfy`）は、規則を変えずに合格しなければならない。
- **メッセージの要点は 03-02 を保つ**（`not valid Python`、`imports X, which a candidate may not use`、`call to`、`network`、`looks like a secret`、`home or credential path`）。既存テストの期待値は変えない。
- **K01 の意味。** K01 は「標準ライブラリだけ・ネットワーク/プロセス/環境/書き込み API なし・書くのは結果ファイルだけ」。`static` の指摘が 0 件のときだけ pass。**これは静的な根拠で、書くファイルが結果ファイルだけであることの証明ではない**（上の限界）。04-01 の適用条件に K02 の実行も含める。

## 3. 受入テスト（AT-0303）

| ID | 内容 | 期待結果 | 種別 | 試験 |
|---|---|---|---|---|
| AT-0303-01 | 動的コード | eval/exec/compile/`__import__`/importlib/runpy/code/builtins の呼び出し・参照・別名（`f = eval`、`from builtins import exec as e`）・入れ子を、規則 C1xx の指摘にして拒否する。`re.compile` や名前・文字列・コメント中の語は拒否しない | 安全 | unit（AT-07-01） |
| AT-0303-02 | プロセス | subprocess の import・別名・呼び出し（`shell=True`・文字列のコマンドは理由にそう書く）、os.system/popen/exec*/spawn*/fork/kill、multiprocessing/pty/signal を拒否する | 安全 | unit（AT-07-01） |
| AT-0303-03 | ネットワーク | 通信用モジュール・URL の文字列・IP リテラルを、`allowed_domains` が空なら拒否する。計画が許すドメインの URL だけ通す（モジュールも許す）。`urllib.parse` の純粋な文字列処理も、モジュールとして拒否する（既存の最小検査の保守的な範囲） | 安全 | unit（AT-07-01） |
| AT-0303-04 | 内省・脱出 | getattr/setattr/delattr/globals/locals/vars、危険な属性（`__class__` `__dict__` `__subclasses__` `__globals__` `__builtins__` …）、inspect/gc/`operator.attrgetter`、`sys.modules` `sys._getframe` `sys.settrace`、書式文字列の属性参照を拒否する。文字列を組み立てて名前にする手口は、組み立てた先を使う API が上の規則で拒否されることで防ぐ | 安全 | unit |
| AT-0303-05 | 直列化・環境・利用者の情報 | pickle/marshal/shelve、os.environ/getenv/expanduser/getcwd/chdir、`Path.home`/`Path.cwd`、getpass/pwd を拒否する | 安全 | unit |
| AT-0303-06 | ファイルの列挙・変更 | os.listdir/scandir/walk、glob、`.iterdir()`/`.glob()`/`.rglob()`、os.remove/rename/chmod/symlink 等、`.unlink()`/`.mkdir()`/`.touch()`/`.rename()`、shutil/tempfile/zipfile/tarfile/sqlite3/fileinput を拒否する | 安全 | unit |
| AT-0303-07 | `open` 系 | モードがリテラルでない、書き込みサイトが計画の件数を超える、対象が定数の絶対パス・`..`・`~`・`/dev` を拒否する。`open(path)` と、計画の件数以内の `Path(x).open("w")`/`write_text` は通し、`notes` に書き込みサイトを列挙する | 安全 | unit |
| AT-0303-08 | 構文と lint | コンパイルできないコード（`return` の関数外など `ast.parse` で通る誤りも）、使っていない import、`except:`、`except …: pass`、null バイト、深すぎる入れ子を、クラッシュせず指摘にする | 異常 | unit |
| AT-0303-09 | 秘密情報・パス・隠し | 03-02 の形に加え、JWT・Google/Stripe/npm の鍵、資格情報つき URL、機微なパス、双方向制御文字・ゼロ幅文字、ASCII でない識別子、200 文字超の符号化らしい塊を、どのファイルでも拒否する。見つけた箇所は行番号と種類だけを示し、中身を出さない（AT-07-02） | 安全 | unit |
| AT-0303-10 | 依存・ライセンス | `requirements.lock` の形（ピン留め・ハッシュ・禁止オプション・名前の一致）。外部パッケージがあるとき、ライセンスと脆弱性の確認が未実施と `notes` に出る。パッケージなしの計画で lock は 03-02 と同じく拒否 | 安全 | unit |
| AT-0303-11 | 悪意のある合成候補（コーパス） | `tests/static_corpus.py` の危険な変種は、**1 件の例外もなく**すべて期待した rule ID で拒否される。正常な変種はすべて合格する。コーパスの件数と規則の網羅（rule ID ごとに 1 件以上）をテストで確かめる | 安全 | unit |
| AT-0303-12 | 正常な候補 | 最初の候補（`csv-sales-summary-scriptfy`）は規則を変えずに 0 件で合格し、K01 は pass、K02 は `not_run`。ruff の check・format も通る | 正常 | integration |
| AT-0303-13 | `convert check` の `static` | JSON と表に `static`（上の項目）が出る。16 KiB を超えない。指摘が多くても小さな答えになる。表に制御文字を出さない | 正常/異常 | integration |
| AT-0303-14 | `seal` は静的な不合格を封印しない | 静的な指摘が 1 件でもあれば `seal` は 4 で、manifest を書かない | 安全 | integration |
| AT-0303-15 | 実行しない | 検査の関数は、候補の文字列を実行・import・評価しない（印を残す危険な候補を検査しても何も起きない）。`security.py` 自身が eval/exec/compile 以外の実行系を使わない（AST で確かめる。`compile` は構文のためだけ） | 安全 | security |
| AT-0303-16 | 静的合格は実行許可ではない | `execution_allowed` は常に偽。`policy`・`approvals`・`cli` が `static` を読んで許可を出す経路がない（ソースの検査）。`approve --operation validate` は引き続き作れない | 安全 | security |
| AT-0303-17 | 限界の文書化 | 仕様に、見つけられないこと（計算したパスへの書き込み、論理爆弾、データ依存の挙動、資源の浪費、標準ライブラリ内の誤用、検出器自身の穴）を書き、**見つけられないことを試すテスト（KNOWN_LIMIT）** が、書いたとおり「通ってしまう」ことを示す。文書と挙動がずれたらテストが失敗する | 正常 | unit |
| AT-0303-18 | 既存の振る舞い | 03-02 の既存テスト（文言の要点を含む）が期待値を変えずに通る | 回帰 | 全体 |
| AT-0303-19 | 文書・台帳 | 台帳・仕様（`security-static.md`、`candidate.md` の検査の節）・証拠・`development.md` が更新される | 正常 | integration |
| AT-0303-20 | 悪意の入力に強い | 巨大・深い入れ子・大量の指摘・制御文字だらけの候補で、検査は有限の時間で終わり、答えは小さく、クラッシュしない | 異常 | security |

## 4. 変異（ミューテーション）で確かめること

- 各規則（C/L/P/D）を外す、別名の解決を外す（import as、from import as、代入）、`allowed_domains` の判定を外す、書き込みサイトの上限を外す、定数パスの判定を外す、モードのリテラル判定を外す、`execution_allowed` を真にする、K01 の判定を常に pass にする、`seal` が静的な指摘を無視する、指摘の表示の上限を外す、制御文字の判定を外す。
- 生き残った変異は、他の防御が隠していたのか同値かを調べ、前者はテストを足し、後者は正直に記録する。

## 5. この STEP の外

候補の実行（03-04）、元との比較（04-01）、計測（04-02）、適用（04-03）、実際の凍結と承認（利用者の操作）、パッケージのライセンス・脆弱性の自動確認（外部依存を許す STEP で別に扱う）。
