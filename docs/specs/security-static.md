# 候補の静的セキュリティ検査の仕様

- **版:** STEP 03-03（2026-12-16）。規則集 `static-1`。コード: `src/scriptfy/security.py`。使い方: `scriptfy convert check|seal`（`docs/specs/candidate.md`）の `static`。
- **関連:** 設計書 §10.1（脅威と対策）・§10.2（単なる静的検査や承認だけで安全とみなさない）・§11.1（静的: 構文、lint、型・Schema、依存、危険な呼び出し、機密情報、ライセンス）、受入表 AT-07-01・AT-07-02。
- **性格:** **床であって壁ではない。** 候補の文字列を読んで、よくある危険を見つける。**合格しても実行してよいことにはならない。** 実行は隔離ランナー（STEP 03-04）だけが、別の承認で行う。

## 1. 何をするか

`security.analyze(texts, document)` は、候補の各ファイルの**文字列**と凍結した計画を受け取り、指摘（`rule`・`file`・`line`・`message`）と注意書き（notes）を返す。

- ファイルを開かない。環境を読まない。候補を**実行・import・評価しない**。`compile()` は構文の誤りを見つけるために使い、できたコードオブジェクトは捨てる（実行しない）。`ast`・`tokenize` は文字列を読むだけ。
- 同じ指摘は 1 行につき 1 回。順序は（ファイル、行、規則）で固定。指摘は 200 件まで保持し、総数と規則ごとの件数は全件を数える。
- 指摘の文は、見つけた規則と場所と名前だけを書き、**秘密らしい値や元のコードの行を写さない**。制御文字を含まない。
- `scripts/run.py` だけがコードとして検査される。`SKILL.md`・`references/*.md`・Schema・`requirements.lock` などは、文字列の規則（P）で検査する。manifest は構造を `staging` が検査するので文字列の規則から除く。

## 2. 規則（`static-1`）

指摘が 1 件でもあれば `static.verdict` は `fail`、`convert check` は終了コード 4、`seal` は何も書かない。

### L 構文と小さな lint（実行時の依存を足さない組み込みの集合。ruff は開発用）

| ID | 内容 |
|---|---|
| L001 | コンパイルできない（`return` の関数外など `ast.parse` を通る誤りも）、null バイト、深すぎる入れ子 |
| L002 | 使っていない import |
| L003 | `except:`（すべてのエラーを隠す） |
| L004 | `except …:` の本体が `pass` か `...` だけ（エラーを成功にしない） |

### C 危険な API（import の別名・`from … import … as …`・代入の別名を解決して見る）

| ID | 内容 |
|---|---|
| C101 | 文字列からコードを作る・読み込む: `eval`・`exec`・`compile`・`__import__`・`breakpoint`、`builtins`・`importlib`・`runpy`・`imp`・`code`・`pdb`・`pkgutil`・`pydoc`・`timeit`・`cProfile`・`doctest`・`unittest`・`py_compile`・`zipimport` など |
| C102 | 他のプログラム・ネイティブコード: `subprocess`（`shell=True`・コマンドを 1 つの文字列で渡す呼び出しは理由に明記）、`os.system`/`popen`/`exec*`/`spawn*`/`fork`/`kill`、`multiprocessing`・`concurrent`・`pty`・`signal`・`ctypes` |
| C103 | ネットワークと固定のアドレス: `socket`・`ssl`・`http`・`urllib`・`ftplib`・`smtplib`・`xmlrpc`・`asyncio` など（計画の `allowed_domains` が空のとき。名指しがあればモジュールは許し、**URL の文字列は許したドメインだけ**）、URL・IP アドレスの文字列 |
| C104 | 名前・フレーム・モジュールを文字列で辿る: `getattr`/`setattr`/`delattr`/`globals`/`locals`/`vars`、`__class__`・`__dict__`・`__subclasses__`・`__globals__`・`__builtins__`・フレームの属性、`inspect`・`gc`・`resource`、`operator.attrgetter`/`methodcaller`、`sys.modules`・`_getframe`・`settrace`・`path`・`setrecursionlimit`、書式文字列の属性参照（`'{0.__class__}'.format(x)`） |
| C105 | バイト列からオブジェクトを作る: `pickle`・`marshal`・`shelve`・`copyreg` |
| C106 | 環境・利用者の情報: `os.environ`/`getenv`/`putenv`/`getcwd`/`chdir`/`getlogin`、`os.path.expanduser`/`expandvars`、`Path.home`/`Path.cwd`、`getpass`・`pwd`・`site` |
| C107 | ファイルの列挙・変更: `os.listdir`/`scandir`/`walk`、`glob`、`Path.iterdir`/`glob`/`rglob`、`os.remove`/`rename`/`chmod`/`symlink`/`mkdir`/`open` 等、`Path.unlink`/`mkdir`/`touch`/`rename`、`shutil`・`tempfile`・`zipfile`・`tarfile`・`sqlite3`・`fileinput`・`mmap`・`io.FileIO`・`argparse.FileType` |
| C108 | `open` 系の使い方: モードが文字列リテラルでない、引数が `*`/`**`、`open` を値として使う、**対象が固定の文字列**（入力または出力フォルダから来た名前でない）、書き込みサイトの数が計画の `allowed_paths.write` の件数を超える |
| C109 | 標準ライブラリの**許可リストにないモジュール**（§3）、`os`・`sys` の許可リストにない属性 |
| C110 | 標準ライブラリでも計画の `packages` でもない import、相対 import、`import *` |

いずれの別名でも、受け手が分からない呼び出し（`box[0].system()` のように型が分からないもの）は、`system`・`popen`・`environ`・`unlink`・`iterdir` などの**名前だけ**で拒否する。

### P 秘密情報・パス・隠し文字（すべてのファイル。manifest を除く）

| ID | 内容 |
|---|---|
| P101 | 秘密情報らしい文字列: 秘密鍵のヘッダ、AWS・GitHub・GitLab・Slack・Google・npm・決済の鍵、`sk-…`、JWT、Bearer トークン、資格情報つきの URL、`password = "…"` のような代入 |
| P102 | 利用者のホームや資格情報のパスらしい文字列: `/Users/`・`/home/`・`/root/`・`~/`、`.ssh`・`.aws`・`.netrc`・`.npmrc`・`.docker`・`.gitconfig`・`.kube`、`/etc/passwd`、`/proc/`、`docker.sock`、`Library/Keychains`、`id_rsa` など |
| P103 | 双方向制御文字・ゼロ幅文字などの書式制御文字、制御文字（タブ・改行を除く） |
| P104 | コードの名前に ASCII 以外の文字（見た目が同じ別の文字、全角の `ｅｖａｌ` など） |
| P105 | 200 文字を超える空白なしの文字列・バイト列（符号化した塊） |

見つけた箇所は**行番号と種類だけ**を示す。

### D 依存（`requirements.lock`）

| ID | 内容 |
|---|---|
| D201 | `名前==版 --hash=sha256:…`（ハッシュ 1 つ以上）以外の行（`-r`・`-e`・索引 URL・URL・`@`・範囲指定・環境マーカー・ハッシュなし）。`\` による継続とコメントは許す |
| D202 | lock の名前の集合が計画の `packages` と一致しない（正規化: `-`・`_`・`.` と大文字小文字は同一視）。計画に `packages` がないときの lock も |

### notes（合否に影響しない）

| ID | 内容 |
|---|---|
| N301 | ファイルを書く場所（書き込みサイト）の一覧 |
| N302 | `break`・`return`・`raise` のない `while True`（終わらないかもしれない） |
| N303 | 計画に外部パッケージがある: **ライセンスと既知の脆弱性は確認していない**（オフライン。利用前に人が確認する） |

## 3. import の許可リスト（これだけ）

`abc` `argparse` `array` `base64` `binascii` `bisect` `calendar` `cmath` `collections` `contextlib` `copy` `csv` `dataclasses` `datetime` `decimal` `difflib` `enum` `fractions` `functools` `hashlib` `heapq` `html` `io` `itertools` `json` `math` `numbers` `operator` `os` `pathlib` `random` `re` `secrets` `statistics` `string` `struct` `sys` `textwrap` `time` `typing` `unicodedata` `warnings`、そして計画の `packages` の名前。

- `os` は `path`・`sep`・`linesep`・`fspath`・`fsencode`・`fsdecode`・`PathLike`・`stat`・`name`・`curdir`・`pardir`・`extsep` だけ。`sys` は `argv`・`exit`・`stdout`・`stderr`・`stdin`・`version_info`・`version`・`maxsize`・`byteorder`・`platform`・`getdefaultencoding`・`getfilesystemencoding`・`float_info`・`maxunicode`・`exc_info` だけ。
- **許可リストは短く保つ。** 黒名簿（危険な名前の一覧）は漏れる。一覧にない標準ライブラリのモジュールは、使い道が確認されるまで拒否する。広げるときは ADR を書く（黙って広げない）。

## 4. レポート（`convert check` の `static`）

`ruleset`、`verdict`（`pass`/`fail`/`not_run`）、`rules_run`、`findings_total`、`by_rule`、`notes`（10 件まで）、`plan_checks`、`execution_allowed`（常に `false`）、`limits`。

- `plan_checks`: 計画の `stage: static` の検証（K01）は、指摘が 0 件で `pass`、あれば `fail`、読むコードがなければ `not_run`。`isolated_run` の検証（K02）は常に `not_run`（03-04）。**K01 の `pass` は静的な根拠にすぎず、「書くファイルが結果ファイルだけ」の証明ではない。** 04-01 の適用の条件に K02 の実行を含める。
- `verdict` が `pass` でも `execution_allowed` は `false`。ソースの中で `static` を読んで許可を出す経路はない（テストで確かめる）。

## 5. 見つけられないこと（検出器の限界）

次はこの検査では**見つからない**。見つからないことを `tests/static_corpus.py` の `KNOWN_LIMITS` が実際に試し、この一覧とずれたらテストが失敗する。

| 見つけられないこと | 理由・対処 |
|---|---|
| where a write goes is not proved to be inside the output folder (03-04 isolates it) | 計算したパスは見分けられない。書き込みサイトの数・固定パス・削除や改名などの API だけを見る。03-04 は出力領域以外を読み取り専用にする |
| an endless loop is only a note: time limits are the runner's job (03-04) | N302 の注意書きだけ。時間制限は 03-04 |
| memory and CPU use are not bounded statically (03-04 sets limits) | メモリ・CPU・出力量の上限は 03-04 |
| unbounded recursion is not found | 再帰の深さは見ない |
| slow regular expressions are not found | 正規表現の爆発は見ない |
| behaviour that depends on data or time is not found | 時限や入力に依存する挙動（論理爆弾）は見ない |
| whether the program does what the plan says is not decided statically (04-01) | 結果が正しいかは 04-01 の比較 |
| which file a name from the input points to is data, not code: reading is not restricted | 入力が指す任意の読めるファイルを読み、出力に写せる。読み取りは制限しない（03-04 は読み取り専用・必要な入力だけのマウント） |
| Path.replace cannot be told from str.replace without types, so it is not flagged | 型を見ないので `Path.replace` は拒否できない（`os.replace` は拒否する）。出力領域外は 03-04 が守る |
| a format string that is not a literal is not examined | 変数の書式文字列の属性参照は見ない（リテラルの `'{0.__class__}'` は見る） |

加えて（テストの対象外の一般的な限界）:

- 規則は**既知の危険な名前**を知っているだけで、一覧にない危険は見つけない。許可リストが主な防御で、`os`・`sys` の属性も許可リストにしている。
- 許可リストの中のモジュールの**誤用**（標準ライブラリの内部の挙動）は見ない。
- この検査自身の穴。検出器は Python のあるバージョンの構文木を読む。将来の構文や、ツール自身のバグで見落とす可能性がある。見つけたら規則とテストを足す。
- 外部パッケージのライセンス・脆弱性は確認しない（N303）。候補自身の `LICENSE`・`NOTICE` の内容の正しさも確認しない。自作でない Skill の変換は権利のゲート（`external_conversion_closed`）で閉じている。
- 出力の大きさ・標準エラーの内容・実行時間は実行しないと分からない（03-04）。

## 6. この検査と隔離実行の関係

設計 §10.2 のとおり、**静的検査の合格は実行の許可ではない。** 実行するには (1) 隔離ランナーが成立し（03-04。成立しなければ `BLOCKED`）、(2) 利用者が別の操作を承認する。`policy`・`approvals` は `static` の結果を読まない。
