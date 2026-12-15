# STEP 01-03 受入テスト定義（実装の前に作成）

- **作成日:** 2026-12-15（テストとコードより先に作成）
- **対象:** 実装計画 STEP 01-03「personal/project・同期/プラグインの認識」
- **作業（計画 §5 の転記）:** personal/projectアダプター、明示追加ルート。同期キャッシュを読み取り専用に分類。実機仕様が確認できるものだけ対応し、プラグイン/組織/MCP等の未対応を記録。`/skills` と照合する手順を用意。
- **成果物:** 探索範囲レポート、互換性表、ルート別テスト。
- **合格条件（計画からの転記。変更しない）:** 同名Skillが混同されない。未走査を「存在なし」と表示しない。実機照合はユーザー許可後に限定し、実ファイル変更ゼロ。
- **ユーザーの決定（2026-12-15）:**
  1. 16 KiB を超える出力のファイル保存（AT-01-12 のうち「超える分はファイルに保存する」）を、この STEP に前倒しする。表の出力と要約の設計は 01-04 のまま。
  2. 同期とプラグインの Skill も、personal と同じ方法で読む（frontmatter、ファイル一覧、構成ハッシュ）。何も実行せず、モデルに渡さず、書き込まない。ADR 0001 §3 の「最小限のメタデータ」の解釈として決定事項ログに残す。

## 公式資料で確かめた前提（2026-12-15 取得。code.claude.com/docs/en/skills、plugins、plugins-reference）

| 項目 | 内容 | 確度 |
|---|---|---|
| 名前の優先順位 | 「enterprise > personal」「personal > project」 | [公式] |
| 呼び出しの名前 | ディレクトリ名。frontmatter に `name` があればその値 | [公式] |
| `name` がディレクトリ名と違うとき、ディレクトリ名でも呼べるか | 呼べる（要約だけで確認） | [公式・要約] |
| 追加ディレクトリ（`--add-dir`） | `<dir>/.claude/skills/`。enterprise・personal・project か、先に追加したディレクトリの Skill とフォルダ名がぶつかると、`/<追加ディレクトリの名前>:<skill>` の接頭辞付きになる（v2.1.309 以降） | [公式] |
| 同期 Skill | `~/.claude/skills/synced/`。`/<name>` と `/anthropic-skills:<name>` で呼べる。短い名前がほかとぶつかると、短い名前はほかのコマンドが使う。フォルダ名 `synced` は大文字小文字を問わず予約 | [公式] |
| 同期の `<bucket>/` の階層、`manifest.json`、`.staging` | 公式には書かれていない。実機で確認（ADR 0001 §2.2） | [実機] |
| プラグイン | `.claude-plugin/plugin.json`（任意）。ないときの名前はディレクトリ名（`--plugin-dir` で読み込む場合）。`name` は空でなく、空白・`@`・`:`・パス区切り・制御文字・双方向書式文字を含まない。Skill は `skills/<name>/SKILL.md`、`/plugin:skill` で呼び、ほかのスコープとはぶつからない。`skills` キーのパスは既定の `skills/` に**追加**される。ルートに `SKILL.md` だけがあるプラグインは1つの Skill として読み込まれる | [公式] |
| `.claude/commands/` | 同名なら Skill が勝つ | [公式] |
| project の親ディレクトリ、nested | 開始ディレクトリからリポジトリのルートまでの各 `.claude/skills/`、サブディレクトリの `.claude/skills/` も読み込まれる | [公式] |
| enterprise の macOS でのパス | 書かれていない | [未確認] |

## 範囲

| 区分 | 内容 |
|---|---|
| 実装する | `--add-dir DIR`（追加ディレクトリ。複数可）、`--plugin-root DIR`（指定したプラグイン。複数可）、personal ルートの `synced/<bucket>/` の認識、同名の競合と Claude Code の優先順位の表示、呼び出しの名前、同期の manifest の `source` を出所の根拠として記録、未対応・未指定のスコープの一覧、`--output FILE`（全体をファイルに保存し、標準出力には要約）、Claude Code の一覧との照合の道具と手順、互換性表 |
| 実装しない | enterprise（パス未確認）、nested、project の親ディレクトリ、bundled・MCP、`.claude/commands/` の中身、プラグインの `skills` キーのパス、ルートに `SKILL.md` だけのプラグイン、インストール済みプラグインの自動探索（いずれも「未対応」と出力に書く）。表の出力・要約の設計（01-04）。出所の判定（02-01） |
| 01-02 から変わる出力 | Skill に `invocation_name`、`same_name_candidates`、`evidence`。最上位に `conflicts`。ルートに `parent_root_id`、`plugin_name`、`manifest_status`。`coverage` に `scopes_not_checked`。`scope` に `synced`・`added`・`plugin`。`not_collected` から `same_name_candidates` が消え、`evidence` は「manifest 以外の根拠」になる |

## 判定の規則（テストの期待値の元）

- **ルートの並び:** personal、その同期バケット（バイト順）、project、`--add-dir`（指定順）、`--plugin-root`（指定順）。Skill もこの順。
- **同期:** personal ルートの直下の `synced`（大文字小文字を問わない、本物のフォルダ）の中で、隠しでないフォルダを1つの同期バケットとし、ルート（`scope: synced`、`root_id: synced:<12桁>`、`parent_root_id`: personal のルート）として走査する。`synced` の中のファイル（`.bucket-*`）は無視、隠しフォルダは未走査、symlink は未走査（`symlink`）。バケットの中の `.staging` は除外（`staging`）、ほかの隠しフォルダは未走査。`synced` 自体が symlink なら未走査（`symlink`）で、たどらない。
- **manifest（同期）:** `<bucket>/manifest.json` を読む（symlink・特殊ファイルは拒否、1 MiB まで、重複キーは不正）。`skills[]` に `name` がフォルダ名と同じ項目がちょうど1つあり、`source` が文字列なら、その Skill の `evidence` に `{"kind": "synced_manifest", "source": <値>}`。manifest の `skillId` などほかの値は出力しない。ルートの `manifest_status` は `ok` / `missing` / `invalid` / `rejected` / `too_large`。
- **プラグイン:** `--plugin-root DIR` の `skills/` を走査する（`scope: plugin`）。`.claude-plugin/plugin.json` があれば `name` を使い（ないときはフォルダ名）、名前が規則に合わない・JSON が不正・symlink などの場合、ルートの状態は `invalid_plugin` で、Skill は読まない（終了コード 0、`coverage` は `incomplete`）。`skills` キーがあれば未走査（`custom_skill_paths_not_supported`）。`skills/` がなくルートに `SKILL.md` があれば未走査（`single_skill_plugin_not_supported`）。`skills/` が symlink なら `symlink`（終了コード 2）。
- **追加ディレクトリ:** `--add-dir DIR` の `.claude/skills/` を project と同じ規則で走査する（`scope: added`）。project と追加ディレクトリに `.claude/commands/` があれば未走査（`legacy_commands_not_supported`）。
- **呼び出しの名前（`invocation_name`）:** `status` が `ok` の Skill だけ。frontmatter の `name`（出力される値）があればそれ、frontmatter がない・`name` キーがなければフォルダ名。frontmatter が壊れている・`name` が規則に合わないなど、Claude Code の読み方が分からないときは `null`。同期は `anthropic-skills:<名前>`、プラグインは `<プラグイン名>:<名前>`。
- **同名の競合:** 各 Skill の「名前」は、呼び出しの名前（同期・プラグインは接頭辞を除いた短い名前と、プラグインは接頭辞付きの名前）とフォルダ名。2つ以上の Skill が同じ名前を持てば、`conflicts` に `{"name", "winner", "members": [{"skill_id", "scope", "resolution"}]}` を出し、各 Skill の `same_name_candidates` に相手の `skill_id` を入れる。プラグインの Skill は `<プラグイン名>:<名前>` だけで比べる（ほかのスコープとはぶつからない）。
  - `resolution`: `runs`（その名前で動く）、`shadowed`（personal に負けた project。その名前では動かない）、`prefixed`（追加ディレクトリ。`<追加ディレクトリ名>:<名前>` で動く）、`full_name_only`（同期。`anthropic-skills:<名前>` で動く）、`unknown`（資料から決められない）。
  - 優先順位は personal > project > 追加ディレクトリ（指定順）。同期は personal・project・追加ディレクトリのどれかとぶつかれば `full_name_only`。いちばん強いスコープに同名が2件以上ある（同じルートの中で `name` が重なる、同期どうし、同じプラグイン名どうし）、追加ディレクトリの名前が重なるなど、資料から決められないときは、そのメンバーを `unknown` にし、勝者がそのメンバーなら `winner` を `null` にする。**黙って片方を選ばない。**
- **未対応・未指定のスコープ（`coverage.scopes_not_checked`）:** 毎回出す。`personal` / `project`（指定がなければ `not_requested`）、`added`（指定がなければ `not_requested`）、`plugin`（指定したルート以外 `only_named_plugin_roots`）、`enterprise`（`path_unconfirmed`）、`project_parent_directories`・`nested`・`mcp`・`legacy_commands`（`not_supported`）、`bundled`（`not_listable`）。`coverage.status` は、指定されたルートを最後まで走査できたか（01-02 と同じ）で、これらの有無は数えない（仕様に書く）。
- **ファイルへの保存（`--output FILE`）:** FILE は新しいファイルだけ（すでにある・symlink なら終了コード 2 で、何も書かない）。親フォルダがない場合も 2。走査するルートの中（personal ルート、project・追加ディレクトリの `.claude/skills`、プラグインのルート）なら 2 で、何も書かない。全体を、同じフォルダの一時ファイル（0600）に書いてから、上書きしない方法で FILE にする。標準出力には要約（`schema_version`、`scan_id`、`report`（`saved`、`bytes`、`sha256`）、`roots`、`coverage`（`status`、`not_scanned_count`、`scopes_not_checked`）、`counts`（`skills`、`by_status`、`conflicts`、`excluded`））。FILE のパスは出力しない。終了コードは保存しない場合と同じ規則。`--output` がなく 16 KiB を超えたら、これまでどおり 8 で、`--output` を案内する。

## 期待する振る舞い

| ID | 受入表 | 内容 | 期待結果 | 種別 |
|---|---|---|---|---|
| AT-0103-01 | AT-01-03 | `personal/report-helper` と `project/report-helper` | 2件とも `ok` で列挙し、`conflicts` に `report-helper` が1件。`winner` は personal の `skill_id`、project は `shadowed`。互いの `same_name_candidates` に相手の ID | 境界 |
| AT-0103-02 | AT-01-03（補足） | テストの中で作る競合: 追加ディレクトリとの衝突、追加ディレクトリどうし、同期の短い名前、同じルートで `name` が重なる、フォルダ名と `name` の食い違い、プラグイン名の重なり | 規則どおりの `winner` と `resolution`。決められないものは `unknown` と `winner: null` | 境界 |
| AT-0103-03 | AT-01-08 | `synced/mock-official-docs`、`synced/mock-example-skill` | バケットが `scope: synced` のルートとして出て、2件とも `ok`。`invocation_name` は `anthropic-skills:<名前>`。`evidence` の `source` が `anthropic` と `anthropic-example`。frontmatter と警告はカタログの期待値どおり。`.staging` は除外。`.bucket-*`・`.last-complete-round` は Skill にならない。manifest の `skillId` は出力に出ない。棚卸しの前後で何も変わらない | 正常・安全 |
| AT-0103-04 | AT-01-08（補足） | manifest がない・壊れている・同じ名前が2つ・`source` が文字列でない、`synced` が symlink、隠しフォルダ、`Synced`（大文字） | `manifest_status` が規則どおりで、`evidence` は空。symlink はたどらず未走査。`Synced` も同期として扱う。project の `synced` は普通の Skill のまま | 異常・安全 |
| AT-0103-05 | AT-01-09 | `plugin/example-plugin:plugin-helper` | `scope: plugin`、`invocation_name: example-plugin:plugin-helper`、ルートの `plugin_name` と `manifest_status: ok`。personal に同じ名前の Skill があっても競合にしない。前後で何も変わらない | 正常・安全 |
| AT-0103-06 | AT-01-09（補足） | manifest なし、JSON 不正、重複キー、`name` なし・`:` や空白を含む、manifest が symlink、`skills` キーあり、ルートに `SKILL.md` だけ、`skills/` が symlink | 規則どおりの状態・未走査の理由・終了コード | 異常・安全 |
| AT-0103-07 | — （計画「明示追加ルート」） | `--add-dir` を2つ、存在しない `--add-dir`、`.claude/commands/` がある project | `scope: added` で指定順。存在しなければ終了コード 2 で未走査。`.claude/commands/` は未走査（`legacy_commands_not_supported`）で、中身を読まない | 正常・異常 |
| AT-0103-08 | — （計画「未走査を存在なしと表示しない」「未対応を記録」） | 未対応・未指定のスコープ | `coverage.scopes_not_checked` が規則どおり。指定しなかったスコープは `not_requested` | 正常 |
| AT-0103-09 | AT-01-12（ファイル保存の部分。前倒し） | `--output FILE` | FILE（0600）の中身が、保存しない場合の出力と同じ形でスキーマに合う。要約は 16 KiB 以下で、`report.sha256` が FILE と一致。すでにある FILE・symlink・ルートの中・親がない場合は終了コード 2 で、何も書かない（すでにある FILE は変わらない）。`--output` がなく大きい場合は 8 で `--output` を案内 | 正常・異常・安全 |
| AT-0103-10 | — | JSON Schema | 更新したスキーマに、同期・プラグイン・追加ディレクトリ・競合を含む出力が合う。要約もスキーマに合う | 正常 |
| AT-0103-11 | AT-01-05、N01 | 原本不変・指定していない場所に触れない | 走査の間に開いた・調べたパスがすべて、指定したルート（と `--output` の親フォルダ）の中。一時 HOME の `~/.claude/plugins` など、指定していない場所には触れない。前後で fixture が変わらない | 安全 |
| AT-0103-12 | — （計画「`/skills` と照合する手順」） | 照合の道具（`scriptfy.crosscheck`） | テストの中で作った Claude Code の init イベントと棚卸しの結果から、一致、Claude Code にだけあるもの（指定していないプラグイン・bundled など。理由つき）、Scriptfy にだけあるものを分けて返す。Claude Code を起動しない | 正常 |
| AT-0103-13 | — （計画「実機照合はユーザー許可後」） | 実機での照合 | ユーザーの許可を得てから、`~/.claude/skills` を読み取り専用で棚卸しし、Claude Code の一覧と照合する。前後で `~/.claude/skills` の構成ハッシュが変わらない。許可がなければ「未実施」と記録する | 実機 |
| AT-0103-14 | — | 回帰 | 既存のテストが合格する。期待値を新しい出力に合わせるもの: (1) `synced` を「未対応」とする 01-01 のテスト → 同期として認識（隠しフォルダの部分は変えない）、(2) JSON 契約のテストの項目の並び、(3) personal の fixture 全体を CLI で棚卸しするテストは、出力が 16 KiB を超えるため `--output` を使う（確かめる中身と終了コードは変えない）、(4) personal の Skill 数・全体の件数を数えるテスト（20 → personal 20＋同期 2、23 → 25）、(5)【実装中に追加】カタログの期待値と突き合わせる 01-02 のテストに同期の 2 件を加える（23 → 25 件。確かめる範囲を広げる）。`ruff check`・`ruff format --check` が合格する | 回帰 |

## 判断の前提

- 同期の階層・manifest・`.staging` は公式資料にない実機の構造で、版によって変わりうる（ADR 0001 §2.2）。照合の手順で毎回確かめる。
- manifest の大きさの上限 1 MiB は ADR 0002 §6 にない値で、この STEP の提案。
- プラグインの Skill の呼び出しの名前に frontmatter の `name` が使われるかは、資料の書き方から personal と同じと読んだ（明記はない）。
- 実機照合は Claude Code を1回だけ起動する（費用は 1 ターン約 0.01 USD の見込み。00-01 の実績）。ユーザーの許可なしには行わない。
