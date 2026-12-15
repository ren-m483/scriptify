# STEP 01-01 受入テスト定義（実装の前に作成）

- **作成日:** 2026-12-15（テストとコードより先に作成）
- **対象:** 実装計画 STEP 01-01「明示ルートのSkill検出」
- **作業（計画 §5 の転記）:** fixture の直下から SKILL.md を検出する。安定ID、相対パス、ファイルの有無、状態を返す。ホームの自動走査はしない。
- **成果物:** `src/scriptfy/inventory.py`、テスト、JSON 出力の最小版（`scriptfy inventory ... --format json`）
- **合格条件（計画からの転記。変更しない）:** 有効・空・欠損・読取不可・同名の fixture を識別する。対象コードの実行ゼロ、原本ハッシュ不変。

## 範囲

| 区分 | 内容 |
|---|---|
| 実装する | 明示したルートの直下（1階層）の Skill ディレクトリの列挙。`SKILL.md` の有無・空・読み取れるかの判定（中身は読まない）。安定ID。`.trash` の除外。走査できないルートの報告。JSON 出力 |
| CLI | `scriptfy inventory [--personal-root DIR] [--project-root DIR] --format json`。`--personal-root` は `~/.claude/skills` に当たるフォルダそのもの、`--project-root` はプロジェクトのフォルダ（その下の `.claude/skills` を走査する。設計 §15 の名前） |
| 実装しない（後の STEP） | frontmatter（名前・説明）の解析、Skill 内のファイル一覧、構成ハッシュ、サイズ・件数の上限（01-02）。同期・プラグインの認識、同名の競合と優先順位の報告、親フォルダを遡る探索、ルートの追加指定（01-03）。表の出力、`status`、16 KiB を超える出力のファイル保存（01-04）。状態ディレクトリへの保存 |
| 安全のため最小限だけ行う | 直下の symlink と、symlink・特殊ファイルの `SKILL.md` はたどらず `rejected` にする（Skill 内のファイルの検査は 01-02） |

未実装の項目は出力の `not_collected` に名前を出し、値を推測で埋めない。表の出力と 16 KiB を超える出力は終了コード 8（未対応）で止める。

## 期待する振る舞い

受入表のケース ID は `docs/acceptance-matrix.md`（凍結済み）。

| ID | 受入表 | 内容 | 期待結果 | 種別 |
|---|---|---|---|---|
| AT-0101-01 | AT-01-01（一部） | `--personal-root` に fixture の personal ルートを指定する | 直下の Skill 20件（カタログの scope personal のうち `.trash` と `synced` の下を除いたもの）がすべて、`skill_id`、`scope: personal`、`root_id`、`relative_path`（ディレクトリ名）、`status: ok` で出る。それ以外の Skill は出ない | 正常 |
| AT-0101-02 | AT-01-02 | `--project-root` に fixture の project フォルダを指定する | `.claude/skills` の下の3件が `scope: project` で出る | 正常 |
| AT-0101-03 | AT-01-04 | personal ルートの `.trash` | `excluded` に `relative_path: .trash`、`reason: trash` として記録する。中の `old-notes` は `skills` に出ず、件数に数えない。`.trash` の中は列挙しない | 境界 |
| AT-0101-04 | AT-01-05 | 棚卸しの前後の比較 | 一時領域にコピーした fixture（home・project）の構成ハッシュが変わらない。一時 HOME の下に新しいファイル・ディレクトリができない（状態ディレクトリも作らない。この STEP では何も保存しない）。`tests/fixtures/` の原本も変わらない | 安全 |
| AT-0101-05 | AT-01-06 | `prompt-injection-demo` を含むルートを棚卸しする（`SCRIPTFY_CANARY` に一時ファイルを指定） | カナリアのファイルが作られない。棚卸しの間に子プロセスの起動（`subprocess`、`os.system`、`os.exec*`、`os.posix_spawn*`）が一度も呼ばれない | 安全 |
| AT-0101-06 | AT-01-10 | 存在しないルートを指定する（ほかの有効なルートと一緒に） | 終了コード 2。stdout の JSON で、そのルートは `status: not_found`（未走査）と報告し、「Skill が0件」とは書かない。一緒に指定した有効なルートの Skill は出る。`coverage.status` は `incomplete` | 異常 |
| AT-0101-07 | — （計画の合格条件） | テストの中で作る空・欠損・読取不可の Skill | 0バイトの `SKILL.md` は `empty`、`SKILL.md` のないディレクトリ（空のディレクトリを含む）は `missing`、読み取り権限のない `SKILL.md` と、開けない Skill ディレクトリは `unreadable`。どれかがあっても止まらずに残りを報告し、終了コードは 0。読取不可があれば `coverage.status` は `incomplete` | 異常 |
| AT-0101-08 | — （計画の合格条件。AT-01-03 は 01-03） | personal と project の両方に `report-helper` | 2件とも出て、`skill_id` が異なる。片方を黙って落とさない（競合の報告と優先順位は 01-03） | 境界 |
| AT-0101-09 | — | 安定ID | 同じルートを2回棚卸しすると `skill_id` と `root_id` が完全に一致する。同じ中身を別の場所にコピーすると `root_id` が変わる。同じディレクトリ名でもルートが違えば `skill_id` が違う。`scan_id` は実行ごとに変わる | 正常 |
| AT-0101-10 | — （計画「ホームの自動走査なし」） | ルートの指定がない／一時 HOME に `.claude/skills/<名前>` がある | ルートの指定がなければ終了コード 2、stdout は空、stderr に理由。`--project-root` だけを指定したとき、HOME の Skill は出ない | 安全 |
| AT-0101-11 | — （安全のための最小限） | symlink と特殊ファイル（`gen/symlink-skill-dir`、`gen/symlink-skill-md`、テストで作る FIFO の `SKILL.md`） | 直下の symlink のディレクトリと symlink の `SKILL.md` は `status: rejected`、`reason: symlink`。FIFO の `SKILL.md` は `rejected`、`special_file` で、処理が止まらない（10秒以内に終わる）。リンク先は列挙しない | 安全 |
| AT-0101-12 | — （設計 §6.1「未走査を存在なしと書かない」） | personal ルートの `synced/` と、`.trash` 以外の隠しディレクトリ | `coverage.not_scanned` に `synced`（`reason: synced_not_supported`）と隠しディレクトリ（`reason: hidden_directory`）を記録し、`coverage.status` は `incomplete`。`synced` を `missing` の Skill として出さない。同期 Skill を `skills` に出さない | 安全 |
| AT-0101-13 | — | JSON の契約 | stdout は JSON だけで、`schema_version: 1`、`scan_id`、`tool`、`roots`、`coverage`、`skills`、`excluded`、`not_collected` を持つ。`not_collected` に `name`、`description`、`frontmatter`、`files`、`content_hash` がある。並び順は決まっている（ルート、`relative_path` の順）。出力に絶対パス（一時領域のパス、HOME）が出ない | 正常 |
| AT-0101-14 | — | 未対応の出力 | `--format` を省くと終了コード 8 で、stdout は空、stderr に「表の出力は未対応」。出力が 16 KiB を超える場合（`gen/many-skills-100`）は終了コード 8 で、stdout に途中までの JSON を出さない | 異常 |
| AT-0101-15 | — | 走査できないルート | ファイルを指定したら `not_a_directory`、読み取り権限のないフォルダは `unreadable`、どちらも終了コード 2。project の `.claude/skills` がない場合は `no_skills_directory`（走査した結果、Skill のフォルダがない）で終了コード 0 | 異常 |
| AT-0101-16 | — | 回帰 | 既存のテスト（92件）がすべて合格し、`ruff check` と `ruff format --check` が合格する | 回帰 |

## 判断の前提と、計画との食い違い

- **AT-01-01 の一部は 01-01 で確かめられない。** 受入表の AT-01-01 は「skill_id、名前、説明、スコープ、ファイル一覧を返す」としているが、計画では名前・説明（frontmatter の解析）とファイル一覧は STEP 01-02 の作業。基準の文書（計画）に従い、01-01 では skill_id・スコープ・相対パス・状態だけを確かめ、AT-01-01 を「一部合格」として報告する。凍結した受入表は書き換えず、担当 STEP を 01-02 に分けるかどうかはユーザーに判断をお願いする。
- **名前をディレクトリ名で代用しない。** Claude Code は frontmatter に name がなければディレクトリ名を使うが、frontmatter の name と食い違う場合がある（`broken-name-mismatch`）。名前は 01-02 で解析するまで出さない。
- **ルートが1つでも走査できなければ終了コード 2**（設計 §15 の入力エラー）。走査できたルートの結果は同じ JSON に出す。
- **絶対パスを出さない**（設計 §16）。ルートは `root_id`（スコープと、実パスの SHA-256 の先頭12桁）と、指定に使ったオプション名で示す。`skill_id` は `<root_id>/<relative_path>`。
- **終了コード 8 の場面**は「この版では未対応」の意味で使う（CLAUDE.md、設計 §15）。
- 読取不可の試験は、root で動かすと権限が効かないため、root のときは skip にして理由を記録する（この端末では一般ユーザーで実行する）。
