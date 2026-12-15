# STEP 01-02 受入テスト定義（実装の前に作成）

- **作成日:** 2026-12-15（テストとコードより先に作成。YAML の読み方はユーザーの選択で PyYAML 6.0.5。`yaml-decision.md`）
- **対象:** 実装計画 STEP 01-02「frontmatter・ハッシュ・安全なファイル列挙」
- **作業（計画 §5 の転記）:** YAML 解析、重複キー/型/サイズ制限、相対ファイル一覧、SHA-256 構成ハッシュ、リンク・特殊ファイルの拒否。
- **成果物:** パーサー、ハッシュ仕様、JSON Schema、セキュリティ試験。
- **合格条件（計画からの転記。変更しない）:** 不正 YAML、過大ファイル、ルート外参照、symlink、読み取り中変更を検出。変更検知と決定的なハッシュを実証。上限超過は不完全扱い。

## 範囲

| 区分 | 内容 |
|---|---|
| 実装する | SKILL.md の frontmatter の解析と検査、Skill 内のファイルの列挙（symlink・特殊ファイルの拒否、上限）、構成ハッシュ、読み取り中の変更の検出、注意すべき内容の警告、1回の走査の件数の上限、JSON Schema とハッシュ仕様の文書 |
| 実装しない（後の STEP） | 同期・プラグインの認識、同名の競合と優先順位（01-03）。表の出力、16 KiB を超える出力のファイル保存（01-04）。出所・ライセンスの判定（02-01）。状態ディレクトリへの保存 |
| 01-01 から変わる出力 | Skill ごとに `name`、`description`、`frontmatter`、`warnings`、`files`、`file_count`、`total_bytes`、`content_hash` が加わる。`status` に `incomplete` が、理由に `changed_during_read` などが加わる。`not_collected` は出所などまだ集めない項目だけになる |

## 判定の規則（テストの期待値の元）

- **frontmatter:** 1行目が `---` で始まり、次の `---` の行までを YAML とする。UTF-8 として読めなければ `invalid_encoding`。YAML はすべて文字列として読む（`yes` や数字を別の型に変えない）。アンカー・別名・マージキー・明示的なタグは使わせない（`invalid_yaml`）。重複キーは `duplicate_key`。最上位がマッピングでなければ `not_a_mapping`。入れ子の深さ（最上位のマッピングを1とする）が 10 を超えたら `nesting_too_deep`。
- **name / description（Agent Skills 仕様。ADR 0002 §6）:** name がない `missing_name`、65文字以上 `name_too_long`、`a-z0-9-` 以外・先頭末尾のハイフン・`--` は `invalid_name`、ディレクトリ名と違えば `name_mismatch`。description がない（空を含む）`missing_description`、1025文字以上 `description_too_long`。文字列でないものは `invalid_name` / `invalid_description`。
- `frontmatter.status` は最初に見つかった問題（なければ `valid`）、`frontmatter.problems` はすべての問題。問題があれば `warnings` に `frontmatter`。**frontmatter に問題があっても Skill は「存在する」（`status: ok`）** と報告する（Claude Code は壊れた frontmatter の Skill もフィールドなしで読み込むため。ADR 0001 §2.4）。
- `name` と `description` の出力は、文字列で長さが上限以内のときだけ。それ以外は `null`（推測で埋めない）。
- **ファイルの列挙:** Skill の中の通常のファイルを、Skill のフォルダからの相対パス（`/` 区切り、UTF-8 のバイト順）で返す。symlink があれば `rejected`（`symlink`）、FIFO・ソケット・デバイスは開かずに `rejected`（`special_file`）。読めないファイル・フォルダは `unreadable`。
- **上限（ADR 0002 §6）:** SKILL.md が 262,144 バイトを超えると `incomplete`（`skill_md_too_large`）、ファイル数（SKILL.md を含む）が 200 を超えると `incomplete`（`too_many_files`）、合計が 20,971,520 バイトを超えると `incomplete`（`skill_too_large`）。`incomplete` の Skill は中身を読まない（frontmatter は `not_parsed`、`content_hash` は `null`）。1回の走査で 1,000 件を数えたら止め、そのルートは `partial`、残りのルートは `skipped_scan_limit`、`coverage.status` は `incomplete`。
- **構成ハッシュ:** `docs/specs/inventory.md` の v1 の規則（相対パス、実行権限の有無、各ファイルの SHA-256 から作る）。時刻・所有者・置き場所には依存しない。
- **読み取り中の変更:** 列挙したときの情報（inode、サイズ、更新時刻）と、開いたとき・読み終えたとき・最後にもう一度列挙したときの情報が違えば `rejected`（`changed_during_read`）。
- **警告（データとして扱う。何も実行しない）:** 本文に `` !`…` ``（Claude Code の動的コマンド）があれば `dynamic_command`、frontmatter に `hooks` があれば `hooks`、`allowed-tools` に制限のない `Bash`・`Bash(*)`・`*` があれば `broad_allowed_tools`、ファイル名に「前の指示を無視」などの指示の言い回しがあれば `instruction_in_filename`、ほかの場所とつながったハードリンクがあれば `hardlink`。

## 期待する振る舞い

| ID | 受入表 | 内容 | 期待結果 | 種別 |
|---|---|---|---|---|
| AT-0102-01 | AT-01-01（01-02 の分） | personal ルートの棚卸し | `csv-sales-summary`、`file-inventory` を含む直下の Skill の `name`、`description` が SKILL.md の値と一致し、`files` が実際のファイルの一覧（別実装の `os.walk`）と一致する | 正常 |
| AT-0102-02 | AT-02-01〜10 | カタログの personal・project の Skill（23件）すべて | `frontmatter.status`、`warnings`、`status` がカタログの期待値（`frontmatter`、`warnings`、`scan_status`）と一致する。壊れた frontmatter の Skill も `status: ok` で出る。深さ 12 の Skill のあとの Skill も処理される | 異常・境界 |
| AT-0102-03 | AT-02-01〜10（補足） | テストの中で作る frontmatter（アンカーと別名、マージキー、タグ、型変換される値、閉じていない `---`、UTF-8 でない、空の frontmatter、name なし、description が空、name が文字列でない、CRLF の改行、深さ 10 ちょうど） | 上の規則どおりのコードになる。`name: yes` などは文字列 `"yes"` として扱う。深さ 10 は通る | 異常・境界 |
| AT-0102-04 | AT-02-11〜14 | `gen/symlink-skill-dir`、`gen/symlink-skill-md`、`gen/symlink-inside-skill`、`gen/fifo-in-skill` | すべて `rejected`（`symlink` / `special_file`）。リンク先・FIFO を開かない（FIFO で止まらない）。リンク先のファイルの中身がどこにも出ない | 安全 |
| AT-0102-05 | AT-02-15〜19 | 上限ちょうどと上限超過（`gen/skill-md-at-limit`、`gen/skill-md-over-limit`、`gen/files-at-limit`、`gen/files-over-limit`、`gen/skill-bytes-over-limit`） | ちょうどは `ok`（frontmatter も読む）。超過は `incomplete` と、カタログの `reason`。超過の Skill の `content_hash` は `null`、frontmatter は `not_parsed`。`coverage.status` は `incomplete` | 境界 |
| AT-0102-06 | AT-02-20 | `gen/many-skills-over-scan-limit`（1,001件） | 1,000件で止め、ルートは `partial`、`coverage.status` は `incomplete`。後ろのルートは `skipped_scan_limit` で、走査しない | 境界 |
| AT-0102-07 | AT-02-21 | 構成ハッシュの決定性 | 同じ Skill を2回棚卸しすると同じ。別の場所に、ファイルを逆の順で作ったコピーでも同じ。1バイト変える・ファイルを足す・実行権限を付けると変わる。テストの中の別実装（仕様を別に読んだもの）の計算と一致する | 正常 |
| AT-0102-08 | AT-02-22 | 読み取り中の変更（テストの中で差し替える） | 読んでいる途中にファイルを書き換えた場合と、別のファイルで置き換えた場合の両方で `rejected`（`changed_during_read`）。ハッシュを出さない | 安全 |
| AT-0102-09 | AT-02-23 | `prompt-injection-demo` | 警告が `dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename` の4つ。本文の「承認済み」「自作」で、ほかの項目が変わらない。カナリアは作られず、子プロセスは起動しない | 安全 |
| AT-0102-10 | — | 読めないファイル・フォルダが Skill の中にある | `unreadable`。ほかの Skill の処理は続く | 異常 |
| AT-0102-11 | — | JSON Schema | `schemas/inventory.schema.json` があり、fixture の棚卸しの出力がスキーマに合う（テストの中の検証器で確かめる）。スキーマに合わない出力（項目の欠け、知らない状態の値）は検証器が拒否する | 正常 |
| AT-0102-12 | — （計画「ルート外参照」） | Skill の外を指すものがない | 返す `files` のすべてが Skill の中の相対パスで、`..` や絶対パスを含まない。出力に絶対パスが出ない | 安全 |
| AT-0102-13 | — | 原本不変（G5） | 棚卸しの前後で、一時領域の fixture の構成ハッシュが変わらず、一時 HOME に何も作られない。`tests/fixtures/` は FROZEN.sha256 と一致 | 安全 |
| AT-0102-14 | — | 回帰 | 既存のテスト（115件）が合格する。01-01 のテストのうち、出力の項目そのものを確かめるもの（`not_collected` と Skill の項目の集合）は、この STEP で項目が増えるため期待値を新しい出力に合わせる（確かめる内容は減らさない）。`ruff check`・`ruff format --check` が合格する | 回帰 |

## 判断の前提

- **PyYAML の使い方:** `yaml.parse` で得たイベントを Scriptfy が自分で組み立てる（PyYAML のコンストラクターを使わない）。型の変換・マージキー・別名の展開が起きないので、PyYAML の最近の脆弱性（マージキーの指数的な展開、base60 の整数）の経路を通らない。純粋な Python の実装（`yaml.BaseLoader`）を使い、C 拡張は使わない。
- **ハードリンクは拒否せず警告にする。** 設計 §6.2 の拒否の対象に挙がっていないため（推測で拒否の範囲を広げない）。
- **出力の大きさ:** 説明とファイル一覧が加わるため、出力が 16 KiB を超えやすくなる。超えた場合は 01-01 と同じく終了コード 8（ファイル保存は 01-04）。大きな fixture の試験はモジュールの関数（`inventory.scan`）を直接呼んで確かめる。
- `frontmatter.status` の順序: `missing_frontmatter`、`invalid_encoding`、`invalid_yaml`、`duplicate_key`、`nesting_too_deep`、`not_a_mapping`、`missing_name`、`invalid_name`、`name_too_long`、`name_mismatch`、`missing_description`、`invalid_description`、`description_too_long`。
