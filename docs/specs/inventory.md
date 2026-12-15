# 棚卸しの出力と構成ハッシュの仕様

- **版:** 出力 `schema_version: 1`、構成ハッシュ v1（STEP 01-02、2026-12-15）。スコープ・競合・ファイル保存を追加（STEP 01-03、2026-12-15）。表の出力・`status`・要約の項目・派生 Skill の判定を追加（STEP 01-04、2026-12-15）
- **機械可読のスキーマ:** `schemas/inventory.schema.json`（全体）、`schemas/inventory-summary.schema.json`（`--output` のときと `status --format json` の要約）。JSON Schema 2020-12
- **関連:** 設計書 §6・§16、ADR 0001 §2、ADR 0002 §6（上限）、`docs/specs/compatibility.md`（互換性表）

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
| `scope` | `personal` / `synced` / `project` / `added` / `plugin`（§5） |
| `relative_path` | ルートからの相対パス（ディレクトリ名） |
| `status` | `ok` / `empty`（SKILL.md が0バイト） / `missing`（SKILL.md がない） / `unreadable` / `rejected` / `incomplete` |
| `reason` | `rejected`: `symlink` / `special_file` / `changed_during_read`。`unreadable`: `file_unreadable` / `directory_unreadable`（SKILL.md 自体が読めない場合は `null`）。`incomplete`: `skill_md_too_large` / `too_many_files` / `skill_too_large`。それ以外は `null` |
| `name`、`description` | frontmatter の値。文字列で、上限（64文字・1024文字）以内のときだけ。それ以外は `null` |
| `frontmatter` | `{"status": "valid" または最初の問題, "problems": [すべての問題]}`。読んでいなければ `not_parsed` |
| `warnings` | `frontmatter`、`dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename`、`hardlink`、`scriptfy_suffix_without_manifest`（§10）。内容はデータとして扱い、実行しない |
| `files` | 相対パスの一覧（バイト順）。列挙できなかった場合は `null` |
| `file_count`、`total_bytes` | 通常のファイルの数と合計サイズ。列挙できなかった場合は `null` |
| `content_hash` | §1 の値、または `null` |
| `invocation_name` | Claude Code で呼び出すときの名前（§6）。分からなければ `null` |
| `same_name_candidates` | 同じ名前を持つほかの Skill の `skill_id`（§6）。出力の順 |
| `evidence` | 出所の根拠（STEP 02-01）。`synced_manifest`（`source`）、`plugin_manifest`（`author`）、`license_file`（`file`、`copyright_holders`）の順。読み方は `docs/specs/provenance.md` §1。利用者の申告は根拠ではなく、ここには入らない |
| `license_terms` | 直下のライセンスファイルごとの判定（STEP 02-02）: `file`、`license_id`（既知の許容的ライセンスか `null`）、`restrictions`（禁止の句）、`complete`。読み方は `docs/specs/rights.md` §1。全文は出さない |
| `generated` | Scriptfy が生成した派生 Skill なら `{"by": "scriptfy", "manifest_status": ...}`、そうでなければ `null`（§10。STEP 01-04） |
| `conversion_exclusion` | 変換の対象から外す理由。この版では `"generated"` か `null`（STEP 01-04） |

frontmatter の問題のコード（`frontmatter.status` はこの順で最初のもの）: `missing_frontmatter`、`invalid_encoding`、`invalid_yaml`、`duplicate_key`、`nesting_too_deep`、`not_a_mapping`、`missing_name`、`invalid_name`、`name_too_long`、`name_mismatch`、`missing_description`、`invalid_description`、`description_too_long`。

## 4. ルートと網羅の状態

| `roots[].status` | 意味 | 終了コード |
|---|---|---|
| `scanned` | 走査した | 0 |
| `no_skills_directory` | プロジェクトに `.claude/skills` がない（走査した結果） | 0 |
| `partial` | 1回の走査の上限（1,000件）に達し、途中で止めた | 0 |
| `skipped_scan_limit` | 上限に達したため走査しなかった | 0 |
| `invalid_plugin` | プラグインの manifest や名前が不正で、Skill を読まなかった（§5） | 0 |
| `not_found` / `not_a_directory` / `unreadable` / `symlink` | 走査できなかった（指定の誤り） | 2 |

ルートの項目: `root_id`、`scope`、`option`（ルートを指定したオプション。同期バケットは personal と同じ）、`status`、`skill_count`、`parent_root_id`（同期バケットが見つかった personal ルート。ほかは `null`）、`plugin_name`（プラグインの名前。ほかは `null`）、`manifest_status`（同期バケットとプラグインの manifest: `ok` / `missing` / `invalid` / `rejected` / `too_large` / `unreadable`。ほかは `null`）。

`coverage.status` は、指定したルート（と、その中の同期バケット）をすべて最後まで走査し、未走査のフォルダ（隠しフォルダ、symlink、`.claude/commands` など。`coverage.not_scanned`）も、読めない・上限を超えた Skill もなければ `complete`、それ以外は `incomplete`。**`complete` は「指定したルートを走査しきった」という意味で、端末のすべての Skill を見たという意味ではない。** 調べていないスコープは `coverage.scopes_not_checked` に毎回書く（§7）。

`coverage.not_scanned[].reason`: `hidden_directory`、`scan_limit`、`symlink`、`directory_unreadable`、`legacy_commands_not_supported`、`custom_skill_paths_not_supported`、`single_skill_plugin_not_supported`。`excluded[].reason`: `trash`（`.trash`）、`staging`（同期の `.staging`）。

## 5. スコープ（STEP 01-03）

| `scope` | 指定 | 走査するフォルダ | 呼び出しの名前 |
|---|---|---|---|
| `personal` | `--personal-root DIR` | `DIR` の直下 | 名前 |
| `synced` | personal ルートの中に見つかったもの | `DIR/synced/<bucket>/` の直下（`synced` は大文字小文字を問わない） | `anthropic-skills:<名前>` |
| `project` | `--project-root DIR` | `DIR/.claude/skills/` の直下 | 名前 |
| `added` | `--add-dir DIR`（複数可。Claude Code に渡した順に） | `DIR/.claude/skills/` の直下 | 名前（ぶつかると接頭辞付き） |
| `plugin` | `--plugin-root DIR`（複数可） | `DIR/skills/` の直下 | `<プラグイン名>:<名前>` |

- **出力の順:** personal、その同期バケット（バイト順）、project、追加ディレクトリ（指定順）、プラグイン（指定順）。オプションを書いた順には関係しない。
- **同期:** `synced` の中の隠しでないフォルダを1つのバケットとし、`root_id` が `synced:<12桁>` のルートとして走査する（バケットの ID は出力しない）。`synced` の中のファイル（`.bucket-*`）は無視、隠しフォルダと symlink は未走査。バケットの中の `.staging` は除外。`synced` 自体が symlink ならたどらない。manifest（`<bucket>/manifest.json`、1 MiB まで、重複キーは不正）の `skills[]` に、`name` がフォルダ名と同じ項目がちょうど1つあり、`source` が文字列なら、その値を `evidence` に入れる。manifest のほかの値（`skillId` など）は出力しない。**この階層と manifest は公式資料にない実機の構造で、版によって変わりうる。**
- **プラグイン:** `.claude-plugin/plugin.json`（1 MiB まで、重複キーは不正）の `name` を使う。manifest がなければフォルダ名（Claude Code が `--plugin-dir` で読み込む場合と同じ）。名前は空でなく、空白・`@`・`:`・`/`・`\`・制御文字・双方向書式文字を含まないこと。manifest・名前が不正なら `invalid_plugin` で Skill を読まない。manifest の `skills` キー（既定の `skills/` に追加されるパス）は読まずに未走査（`custom_skill_paths_not_supported`）とし、既定の `skills/` は走査する。`skills/` がなくルートに `SKILL.md` があるプラグイン（1つの Skill として読み込まれる）は未走査（`single_skill_plugin_not_supported`）。manifest の作者（`author`。文字列、または `name` が文字列のオブジェクト。200 文字まで）だけを `plugin_manifest` の根拠として全 Skill に付ける。版・URL・ライセンスは出力しない（STEP 02-01）。
- **追加ディレクトリ・project:** `.claude/commands/` があれば、中身を読まずに未走査（`legacy_commands_not_supported`）。
- 同期とプラグインの Skill も personal と同じ方法で読む（frontmatter、ファイル一覧、構成ハッシュ）。実行せず、モデルに渡さず、書き込まない（2026-12-15 ユーザー決定。ADR 0001 §3 の「最小限のメタデータ」の解釈）。

## 6. 呼び出しの名前と同名の競合（STEP 01-03）

**呼び出しの名前（`invocation_name`）:** `status` が `ok` の Skill だけ。

| frontmatter | 名前 |
|---|---|
| ない（`missing_frontmatter`） | フォルダ名 |
| `name` キーがない | フォルダ名 |
| `name` が出力される値（文字列、64文字以内）で、`invalid_name`・`name_too_long` でない | その値（`name_mismatch` でも使う） |
| 壊れている（`invalid_encoding`、`invalid_yaml`、`duplicate_key`、`nesting_too_deep`、`not_a_mapping`）、`name` が規則に合わない・空 | `null`（Claude Code の読み方が分からないため、推測しない） |

同期は `anthropic-skills:` を、プラグインは `<プラグイン名>:` を前に付ける。

**同名の競合（`conflicts`）:** 各 Skill の「名前」は、呼び出しの名前（同期・プラグインは接頭辞を除いた短い名前）とフォルダ名（名前がフォルダ名と違っても、フォルダ名で呼べるため [公式・要約]）。プラグインの Skill は `<プラグイン名>:<名前>` だけで比べる。`status` が `missing`・`unreadable` の Skill は Claude Code が読み込めないので数えない。2つ以上の Skill が同じ名前を持てば、`{"name", "winner", "members": [{"skill_id", "scope", "resolution"}]}` を出す（名前のバイト順）。

| `resolution` | 意味 |
|---|---|
| `runs` | その名前で動く（`winner`） |
| `shadowed` | personal に負けた project。その名前では動かない |
| `prefixed` | 追加ディレクトリ。`<追加ディレクトリのフォルダ名>:<名前>` で動く |
| `full_name_only` | 同期。短い名前はほかが使い、`anthropic-skills:<名前>` で動く |
| `unknown` | 資料から決められない |

優先順位は personal > project > 追加ディレクトリ（Claude Code に渡した順）[公式]。enterprise は未対応。いちばん強いスコープに同名が2件以上ある（同じルートの中で名前が重なる、同期どうし、同じプラグイン名どうしなど）ときは、その全員を `unknown`、`winner` を `null` にする。追加ディレクトリのフォルダ名が重なる、または同じ追加ディレクトリの中で名前が重なるときも、接頭辞が決まらないので `unknown`。**黙って片方を選ばない。**

## 7. 調べていないスコープ（`coverage.scopes_not_checked`）

毎回、次の順で出す。指定していない・対応していないスコープを「Skill がない」と読まないための一覧。

| `scope` | `reason` | 内容 |
|---|---|---|
| `personal` / `project` / `added` | `not_requested` | 指定されなかったとき |
| `plugin` | `not_requested` / `only_named_plugin_roots` | インストール済みプラグインは探さない。指定したルートだけ |
| `enterprise` | `path_unconfirmed` | macOS でのパスが公式資料にない |
| `project_parent_directories` | `not_supported` | Claude Code は開始ディレクトリからリポジトリのルートまでの各 `.claude/skills/` も読む |
| `nested` | `not_supported` | サブディレクトリの `.claude/skills/` |
| `bundled` | `not_listable` | Claude Code に組み込みの Skill（一覧を読み取る手段が公式にない） |
| `mcp` | `not_supported` | MCP サーバーの Skill |
| `legacy_commands` | `not_supported` | `.claude/commands/`（見つけたものは `not_scanned` にも書く） |

## 8. ファイルへの保存（`inventory --output FILE`。STEP 01-03、要約は STEP 01-04 で変更）

- 標準出力は 16 KiB まで（ADR 0002 §6）。超えるときは、`--output FILE` で全体を FILE に保存し、標準出力には要約を出す。`--output` がなく超えた場合は終了コード 8。
- FILE は新しいファイルだけ。すでにある（symlink を含む）、親フォルダがない、走査するフォルダ（personal ルート、project・追加ディレクトリの `.claude/skills`、プラグインのルート）の中にある場合は、走査する前に終了コード 2 で止め、何も書かない。
- 同じフォルダの一時ファイル（0600、`O_EXCL`・`O_NOFOLLOW`）に書いて fsync してから、上書きしない方法（ハードリンク）で FILE にし、一時ファイルを消す。FILE の権限は 0600。
- 保存する中身は、`--format` に関係なく常に JSON の全体。標準出力の要約は `--format json` なら §9 の JSON（`report` に `saved`、`bytes`、`sha256`: 保存した中身の SHA-256）、`table` なら §9 の要約の表（1行目は `Scriptfy inventory`）と `Report saved: <bytes> bytes, sha256 <16進>` の行。FILE のパスは出さない。
- 終了コードは保存しない場合と同じ（指定の誤りのルートがあれば 2）。要約まで 16 KiB を超えた場合は、保存したうえで 8。

## 9. 表の出力と `status`（STEP 01-04）

**コマンド:** `scriptfy inventory` と `scriptfy status` は同じルートの指定（§5）を受け付け、`--format table`（既定）か `--format json` で出す。`status` は Skill の一覧を出さずに要約だけを出し、`--output` を受け付けない（終了コード 2）。どちらも何も書き込まない（`inventory --output` の FILE を除く）。終了コードは §4・§8 と同じ。標準出力が 16 KiB を超えるときは終了コード 8 で、何も出さない（`inventory` は `--output FILE` と `status` を案内する）。

**要約（JSON）:** `status --format json` と `inventory --format json --output FILE` の標準出力。

| 項目 | 内容 |
|---|---|
| `schema_version`、`scan_id`、`roots` | 全体と同じ |
| `report` | `inventory --output` なら `{"saved": true, "bytes", "sha256"}`、`status` なら `null` |
| `coverage` | `status`、`not_scanned_count`、`not_scanned_by_reason`（理由ごとの件数。キーはバイト順）、`scopes_not_checked` |
| `counts.skills`、`counts.by_status` | Skill の数と、状態ごとの数（0 件の状態は書かない） |
| `counts.by_scope` | ルートがあるスコープだけ、§5 の順に `{roots, roots_complete, skills, by_status}`。`roots_complete` は `scanned`・`no_skills_directory` のルートの数（最後まで走査した数） |
| `counts.conflicts`、`counts.skills_in_conflicts` | 競合する名前の数と、競合に入っている Skill の数（重複を数えない） |
| `counts.incomplete` | `status` が `incomplete` の Skill の数 |
| `counts.frontmatter_problems` | `frontmatter.status` が `valid`・`not_parsed` 以外の Skill の数（読んでいない Skill は数えない） |
| `counts.warnings` | 警告ごとの Skill の数（0 件は書かない。§3 の順） |
| `counts.generated`、`counts.excluded` | 派生 Skill の数、除外したフォルダの数 |

**表:** 1行目は `Scriptfy inventory` または `Scriptfy status` と `scan <scan_id>`。列は2つ以上の空白で区切り、全角文字は幅2として揃える。行末に空白を置かない。

- `inventory`: ルートごとに `ROOT <root_id>  <option>  <状態>` と、その下の `FOLDER`・`STATUS`・`INVOKE AS`・`NOTES` の行（Skill の ID は `<root_id>/<FOLDER>`）。そのあと `Excluded (not skills):`、`Not scanned (contents unknown):`、`Summary:` とそのあとの要約（ルートの一覧を除く）。
- `status`: `Roots:` のルートの一覧と要約。
- ルートの状態: `scanned, N skills`、`scanned, no .claude/skills folder, 0 skills`、`partly scanned (scan limit reached), N skills so far`。走査できなかったルートは `NOT SCANNED (<理由>)` と書き、数を書かない。同期バケットとプラグインには、その旨とプラグイン名を添える。
- `NOTES`: 状態の理由、`generated by Scriptfy, not converted`（manifest が `ok` でなければ `(manifest: <状態>)`）、競合ごとの `same name "<名前>": <resolution>`、`frontmatter: <状態>`、`frontmatter` 以外の警告（`warnings: ...`）の順に `; ` でつなぐ。
- 要約: 網羅（`complete` は「指定したフォルダを最後まで走査した」という意味だと毎回書く）、未走査の数と理由、調べていないスコープ、スコープ別の表（`ROOTS` は `<最後まで走査した数>/<指定した数>`、`SKILLS` は全部走査していれば数、1つも走査できず Skill もなければ `-`、一部だけなら `<数> (incomplete)`。`-` のときは状態ごとの列も `-`）、競合、不完全、frontmatter の問題、警告、派生、除外。
- **安全な表示:** フォルダ名・名前・プラグイン名などの制御文字（Cc）、書式文字（Cf。双方向書式文字を含む）、行・段落の区切り（Zl・Zp）、サロゲート・私用・未割り当て（Cs・Co・Cn）は `\xNN`・`\uNNNN`・`\UNNNNNNNN` に、`\` は `\\` に置き換える。1つの Skill は必ず1行。説明（`description`）と本文は表に出さない。

## 10. Scriptfy が生成した派生 Skill（STEP 01-04）

- Skill のフォルダの直下に通常のファイル `scriptfy.manifest.json`（この名前ちょうど）があれば `generated` を付け、`conversion_exclusion` を `"generated"` にする。サブフォルダの中の同名のファイルは数えない。
- `manifest_status`: 構成ハッシュに使ったのと同じバイト列を読む。1 MiB を超えれば `too_large`、UTF-8 の JSON（重複キー・NaN なし）のオブジェクトで `generated_by` が `"scriptfy"` なら `ok`、それ以外は `invalid`。上限を超えて読んでいない Skill（`incomplete`）は `not_read`。**`ok` 以外でも変換の対象から外す（安全側）。**
- ファイルを列挙できなかった Skill（`rejected`・`unreadable`・`missing`）は判定せず `null`（もともと変換できない）。
- フォルダ名か呼び出しの名前（接頭辞の前）が `-scriptfy` で終わり、manifest がない Skill には警告 `scriptfy_suffix_without_manifest` を付ける。`generated` にはしない。
- manifest のほかの値（`source_id`、各ハッシュなど）は出力しない。出所の判定（`origin: generated` など）は `scriptfy provenance`（`docs/specs/provenance.md`）。
- 2026-12-15 ユーザー決定（STEP 01-04 の開始時）。
