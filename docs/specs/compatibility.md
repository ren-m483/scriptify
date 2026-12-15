# 互換性表: Claude Code の Skill の置き場所と Scriptfy の対応（STEP 01-03）

- **作成:** 2026-12-15（STEP 01-03）。**対象:** Claude Code 2.1.333（ネイティブ版、`~/.local/bin/claude`）、macOS 26.6.2 x86_64、Python 3.12.13
- **根拠の記号:** [公式] code.claude.com の資料（2026-12-15 取得: skills、plugins、plugins-reference）。[公式・要約] 資料の後半を要約でしか確かめられなかったもの。[実機] この端末で確かめたもの。[未確認] 確かめられなかったもの
- **Scriptfy の記号:** ◎ 対応・テスト済み、△ 認識だけ（未走査として出力に書く）、× 対象外（出力の `scopes_not_checked` に書く）
- 出力の項目は `docs/specs/inventory.md`。実機との照合の手順は `docs/procedures/skills-crosscheck.md`。

## 1. 置き場所

| スコープ | Claude Code の動き | 根拠 | Scriptfy v0.1 | テスト |
|---|---|---|---|---|
| personal | `~/.claude/skills/<name>/SKILL.md` | [公式] | ◎ `--personal-root` | AT-0101-01、AT-0103-01 |
| project | `.claude/skills/<name>/SKILL.md`（開始ディレクトリ） | [公式] | ◎ `--project-root` | AT-0101-02、AT-0103-01 |
| project の親ディレクトリ | 開始ディレクトリからリポジトリのルートまでの各 `.claude/skills/` | [公式] | × `project_parent_directories` | AT-0103-08 |
| nested | `<subdir>/.claude/skills/`。そのサブディレクトリのファイルを最初に読み書きしたときに読み込む | [公式] | × `nested` | AT-0103-08、AT-0103-11 |
| 追加ディレクトリ | `--add-dir` / `/add-dir` のディレクトリの `.claude/skills/` | [公式] | ◎ `--add-dir`（複数可） | AT-0103-02、AT-0103-07 |
| claude.ai 同期 | `~/.claude/skills/synced/` にダウンロードする（アップロードはしない）。フォルダ名 `synced` は大文字小文字を問わず予約 | [公式] | ◎ personal ルートの中を読み取り専用で認識 | AT-0103-03、AT-0103-04 |
| 同期の `<bucket>/` の階層、`manifest.json`、`.staging`、`.bucket-*`、`.last-complete-round` | 公式資料に記載なし | [実機] 2.1.333（ADR 0001 §2.2） | ◎ バケットごとにルートとして走査。`.staging` は除外、manifest の `source` を根拠に記録 | AT-0103-03 |
| plugin | `<plugin>/skills/<name>/SKILL.md`。`.claude-plugin/plugin.json` は任意で、ないときはディレクトリ名（`--plugin-dir`）かマーケットプレイスの名前 | [公式] | ◎ `--plugin-root` で指定したプラグインだけ | AT-0103-05、AT-0103-06 |
| plugin の `skills` キー | 既定の `skills/` に**追加**して読むパス | [公式] | △ `custom_skill_paths_not_supported` | AT-0103-06 |
| ルートに `SKILL.md` だけのプラグイン | 1つの Skill として読み込む | [公式] | △ `single_skill_plugin_not_supported` | AT-0103-06 |
| インストール済みプラグイン | `~/.claude/plugins/` の下（キャッシュの場所は公式資料に記載なし） | [実機] ADR 0001 §2.3 | × `plugin: only_named_plugin_roots`。キャッシュを総当たりしない（ADR 0001 §3） | AT-0103-08、AT-0103-11 |
| enterprise | managed settings ディレクトリの `.claude/skills/` | [公式]（macOS のパスは記載なし） | × `path_unconfirmed` | AT-0103-08 |
| bundled | Claude Code 組み込み。`/skills` に出ない | [公式] | × `not_listable` | AT-0103-08 |
| MCP | MCP サーバーが提供する Skill | [公式] | × `not_supported` | AT-0103-08 |
| `.claude/commands/` | 古い形式。同名なら Skill が勝つ | [公式] | △ project・追加ディレクトリで見つけたら未走査として記録（中身は読まない） | AT-0103-07 |

## 2. 名前と優先順位

| 項目 | Claude Code | 根拠 | Scriptfy v0.1 |
|---|---|---|---|
| 呼び出しの名前 | ディレクトリ名。frontmatter の `name` があればその値 | [公式] | `invocation_name`（壊れた frontmatter など、分からないときは `null`） |
| `name` がディレクトリ名と違うとき | ディレクトリ名でも呼べる | [公式・要約] | フォルダ名も競合の判定に使う |
| enterprise・personal・project の同名 | enterprise > personal > project | [公式] | personal を `runs`、project を `shadowed`（enterprise は未対応） |
| 追加ディレクトリとの同名 | 追加ディレクトリ側が `/<フォルダ名>:<skill>` になる（v2.1.309 以降） | [公式] | `prefixed` |
| 追加ディレクトリどうし | 先に追加したほうが勝ち、もう一方は接頭辞付き | [公式] | 先のものを `runs`、後を `prefixed` |
| 追加ディレクトリのフォルダ名が重なる | 親フォルダの名前から接頭辞を作る | [公式・要約] | `unknown`（接頭辞を推測しない） |
| 同期の短い名前 | `/<name>` と `/anthropic-skills:<name>`。短い名前がほかとぶつかると、ほかが使う | [公式] | `full_name_only` |
| プラグイン | `/<plugin>:<skill>` の名前空間。ほかのスコープとはぶつからない | [公式] | ほかのスコープとは比べない。同じプラグイン名どうしは `unknown` |
| 同じスコープの中で名前が重なる | 記載なし | [未確認] | `unknown`、`winner: null` |
| 読み込まれた Skill の一覧 | `/skills`（対話画面）。`-p` の stream-json の init イベントの `skills`（記載なし） | [公式] / [実機] 2.1.333 | `scriptfy.crosscheck` で照合（手順書） |

## 3. 版による変化への備え

- 公式資料にない構造（同期の階層、manifest、init イベント）に依存する部分は、照合の手順（`docs/procedures/skills-crosscheck.md`）で版が変わるたびに確かめる。
- Claude Code の版は、照合の結果の `claude_code_version` に残る。
