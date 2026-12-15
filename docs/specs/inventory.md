# 棚卸しの出力と構成ハッシュの仕様

- **版:** 出力 `schema_version: 1`、構成ハッシュ v1（STEP 01-02、2026-12-15）
- **機械可読のスキーマ:** `schemas/inventory.schema.json`（JSON Schema 2020-12）
- **関連:** 設計書 §6.2・§16、ADR 0002 §6（上限）

## 1. 構成ハッシュ v1（`content_hash`）

Skill のフォルダの中身を1つの値にまとめる。同じ中身なら、置き場所・作った順序・時刻・所有者が違っても同じ値になる。

1. Skill のフォルダの中の通常のファイルをすべて対象にする（`SKILL.md` を含む）。フォルダそのもの（空のフォルダを含む）は対象にしない。symlink や特殊ファイルがあれば、その Skill はハッシュを作らずに拒否する（`rejected`）。
2. 各ファイルについて、次の1行（バイト列）を作る。
   ```
   <相対パス> NUL <実行権限> NUL <ファイルの SHA-256 の16進（小文字）> LF
   ```
   - 相対パス: Skill のフォルダからの相対パス。区切りは `/`。OS が返したファイル名のバイト列（macOS では UTF-8）をそのまま使い、正規化しない。
   - 実行権限: 所有者・グループ・その他のどれかに実行権限があれば `x`、なければ `-`。
3. 行を相対パスのバイト列の昇順に並べる。
4. 先頭に `scriptfy-content-hash-v1` LF を置いて連結し、その SHA-256 を `sha256:<16進>` と書く。

ファイルの中身を1バイト変える、ファイルを足す・消す・名前を変える、実行権限を付け外しすると、値が変わる。上限を超えた Skill（`incomplete`）、拒否した Skill（`rejected`）、読めない Skill（`unreadable`）、`SKILL.md` のない Skill（`missing`）では `null`。

## 2. 読み取りの手順（変更の検出）

1. Skill のフォルダを symlink をたどらずに列挙し、各ファイルの inode、サイズ、更新時刻（ナノ秒）を記録する。
2. 上限を確かめる。超えていれば中身を読まない。
3. 各ファイルを `O_NOFOLLOW`・`O_NONBLOCK` で開き、開いたあとの情報が1と同じか、読んだバイト数がサイズと同じか、読み終えたあとの情報が変わっていないかを確かめる。
4. もう一度フォルダを列挙し、1と同じかを確かめる。
5. どこかで違えば `rejected`（`changed_during_read`）。`SKILL.md` の frontmatter は、ハッシュに使ったのと同じバイト列から読む。

## 3. Skill ごとの項目

| 項目 | 内容 |
|---|---|
| `skill_id` | `<root_id>/<relative_path>`。同じルート・同じフォルダなら毎回同じ |
| `root_id` | `<scope>:<ルートの実パスの SHA-256 の先頭12桁>`。絶対パスは出力しない |
| `scope` | `personal` / `project` |
| `relative_path` | ルートからの相対パス（ディレクトリ名） |
| `status` | `ok` / `empty`（SKILL.md が0バイト） / `missing`（SKILL.md がない） / `unreadable` / `rejected` / `incomplete` |
| `reason` | `rejected`: `symlink` / `special_file` / `changed_during_read`。`unreadable`: `file_unreadable` / `directory_unreadable`（SKILL.md 自体が読めない場合は `null`）。`incomplete`: `skill_md_too_large` / `too_many_files` / `skill_too_large`。それ以外は `null` |
| `name`、`description` | frontmatter の値。文字列で、上限（64文字・1024文字）以内のときだけ。それ以外は `null` |
| `frontmatter` | `{"status": "valid" または最初の問題, "problems": [すべての問題]}`。読んでいなければ `not_parsed` |
| `warnings` | `frontmatter`、`dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename`、`hardlink`。内容はデータとして扱い、実行しない |
| `files` | 相対パスの一覧（バイト順）。列挙できなかった場合は `null` |
| `file_count`、`total_bytes` | 通常のファイルの数と合計サイズ。列挙できなかった場合は `null` |
| `content_hash` | §1 の値、または `null` |

frontmatter の問題のコード（`frontmatter.status` はこの順で最初のもの）: `missing_frontmatter`、`invalid_encoding`、`invalid_yaml`、`duplicate_key`、`nesting_too_deep`、`not_a_mapping`、`missing_name`、`invalid_name`、`name_too_long`、`name_mismatch`、`missing_description`、`invalid_description`、`description_too_long`。

## 4. ルートと網羅の状態

| `roots[].status` | 意味 | 終了コード |
|---|---|---|
| `scanned` | 走査した | 0 |
| `no_skills_directory` | プロジェクトに `.claude/skills` がない（走査した結果） | 0 |
| `partial` | 1回の走査の上限（1,000件）に達し、途中で止めた | 0 |
| `skipped_scan_limit` | 上限に達したため走査しなかった | 0 |
| `not_found` / `not_a_directory` / `unreadable` / `symlink` | 走査できなかった（指定の誤り） | 2 |

`coverage.status` は、すべてのルートを最後まで走査し、未走査のフォルダ（`synced`、隠しフォルダ）も、読めない・上限を超えた Skill もなければ `complete`、それ以外は `incomplete`。
