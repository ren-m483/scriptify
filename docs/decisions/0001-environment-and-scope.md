# ADR 0001: 対象環境・公式仕様・v0.1/v0.2 の対応範囲

- **STEP:** 00-01（公式仕様・既存OSS・対象環境の調査）
- **作成日:** 2026-12-14
- **状態:** **承認済み（2026-12-14、ユーザー）。** §3 読み書きの範囲、§4 v0.1/v0.2 の範囲、§9 決定事項を含む。課題2（iCloud）と課題5（Docker）は未決定のまま後続の STEP へ引き継ぐ。
- **関連:** `docs/01_Scriptfy_設計書.md`、`docs/02_Scriptfy_実装計画書.md`、`docs/research/competitive-analysis.md`、`docs/research/support-matrix.md`、`docs/evidence/STEP-00-01/`

## 0. 表記ルール

| 記号 | 意味 |
|---|---|
| **[実機]** | この端末で読み取り専用コマンドを実行して確認した事実 |
| **[公式]** | 公式資料の本文を取得して確認した事実（本文がそのまま取れた部分） |
| **[公式・要約]** | 公式ページが長く、取得ツールの要約でしか確認できなかった部分。実装前に再確認が必要 |
| **[未確認]** | 確認できなかった。推測で補わない |
| **[提案]** | 本ADRの提案。ユーザー承認で確定する |

個人のパス（ユーザー名）は `~` に置き換え、claude.ai の同期バケットIDは `<bucket>` に伏せた。

## 1. 対象環境（実機）

| 項目 | 結果 | 補足・影響 |
|---|---|---|
| OS | [実機] macOS 26.6.2（Build 25G83）、Darwin 25.6.0 | |
| CPU | [実機] x86_64（Intel Core i5-1038NG7、4コア） | Apple Silicon ではない。arm64 は未検証 |
| Linux | [未確認] この端末にLinuxホストなし | 設計の対象OS「macOS / Linux」の Linux 側は未検証のまま |
| Claude Code（PATH先頭） | [実機] `~/.local/bin/claude` → **2.1.333**（ネイティブ版） | 互換性表にはこの版を記録 |
| Claude Code（別系統） | [実機] `/usr/local/bin/claude` → **2.1.156**（npm版、旧） | 2つの版が共存。PATH順で結果が変わるので、計測・E2Eでは絶対パスで版を固定する必要あり |
| Python（既定 `python3`） | [実機] **3.8.8**（Anaconda、PATH先頭） | 設計の最低要件 3.11 を満たさない。必ず版を指定して起動する必要あり |
| Python 3.11 | [実機] **未導入** | 設計「まず3.11と3.12で検証」は現状では不可 |
| Python 3.12 / 3.13 / 3.14 / 3.15 | [実機] 3.12.13、3.13.18、3.14.9（uv管理）、3.14.6、3.15.2（Homebrew） | |
| uv | [実機] 0.13.5 | 3.11 の導入は可能だが、依存のインストールは本STEPで禁止のため実施していない |
| Git（PATH先頭） | [実機] `/usr/local/bin/git` **2.15.0**（2017年版） | 古い。Apple版 `/usr/bin/git` 2.50.1 もある。どちらを使うか明示が必要 |
| gh | [実機] 2.106.0、ログイン済み | OSS調査の読み取り検索だけに使った |
| Docker | [実機] Docker Desktop **3.3.3**、Engine/CLI **20.10.6**（2021年4月ビルド）。デーモンは稼働中 | 2021年版で古い。VMはメモリ約2 GB・4 CPU・cgroup v1・seccomp default |
| その他のコンテナ実行環境 | [実機] podman / colima / OrbStack / lima / nerdctl はなし | |
| ShellCheck | [実機] 未導入 | v0.3（STEP 05-02）で必要 |
| Node.js | [実機] v20.20.2 | Scriptfy本体には不要（参考） |
| ディスク | [実機] 空き 18 GiB（使用率96%） | コンテナイメージやvenvで不足するおそれ |
| リポジトリ位置 | [実機] `~/Documents/Scriptfy` は **ホームディレクトリ全体を対象にした既存のGitリポジトリ**（top-level が `~`）の中にある | **重大。** §6 課題1 |
| iCloud | [実機] `~/Documents` は iCloud Drive の「デスクトップと書類」同期の対象（CloudDocs 内に `Documents` へのリンクあり） | §6 課題2 |
| 設計文書の位置 | [実機] 調査時はリポジトリ直下にあった。その後ユーザーが `docs/` 配下へ移した（ハッシュは移す前と一致） | §6 課題3（解決済み） |

## 2. Skill の探索場所・同期・プラグイン（公式と実機の対照）

### 2.1 探索場所と名前の優先順位

| スコープ | 公式仕様 | この端末の実機状況 |
|---|---|---|
| personal | [公式] `~/.claude/skills/<skill-name>/SKILL.md` | [実機] 自作Skill 1件（`ponytail-review`）。シンボリックリンクなし。ほかに `.trash/`（27項目）と `synced/` がある |
| project | [公式] `.claude/skills/<skill-name>/SKILL.md`。開始ディレクトリから親を順に遡ってリポジトリのルートまで | [実機] Scriptfy に `.claude/` はない。ただしGitのルートが `~` なので、遡る範囲がホーム全体になる（§6 課題1） |
| nested | [公式] `<subdir>/.claude/skills/...`。そのサブディレクトリを最初に読み書きした時点で読み込む | 未調査（ホーム全体を走査しない方針のため） |
| additional dir | [公式] `--add-dir` で渡したディレクトリの `.claude/skills/` | — |
| enterprise | [公式] managed settings ディレクトリ内の `.claude/skills/`。managed settings の場所は macOS では `/Library/Application Support/ClaudeCode/`、Linux では `/etc/claude-code/`。Skill の macOS 用パスはページに明記なし | [実機] `/Library/Application Support/ClaudeCode` は存在しない |
| plugin | [公式] `<plugin>/skills/<name>/SKILL.md`。`/plugin-name:skill-name` の名前で呼ぶ | [実機] §2.3 |
| claude.ai 同期 | [公式] セッション開始時に `~/.claude/skills/synced/` へダウンロードし、作業中は約10分ごと、待機中は約40分ごとに確認する。v2.1.273 以降で、claude.ai へのログインが必要。**ダウンロードのみ**で、ローカルでの編集は次の同期で上書きされる。`syncClaudeAiSkills: false` で止められる | [実機] §2.2 |
| legacy commands | [公式] `.claude/commands/` も引き続き動く。同名のときは Skill が優先 | [実機] `~/.claude/commands` はない |
| bundled / MCP | [公式] 同名の場合はユーザーのSkillが bundled を置き換える（予約名は除く）。MCPのSkillは `-p` では使えない | 一覧の取得方法は [未確認] |

名前が衝突したときの優先順位は [公式] **enterprise > personal > project**。plugin は名前空間が付くので両方とも読み込まれる。Skill と command では Skill が勝つ。追加ディレクトリの Skill が衝突すると接頭辞が付く。

### 2.2 同期Skill（実機で見えた構造）

```
~/.claude/skills/synced/
  .bucket-<bucket>            # 空ファイル
  <bucket>/
    manifest.json             # {lastUpdated, skills[{skillId,name,description,source,updatedAt}]}
    .staging/  .last-complete-round
    <skill-name>/SKILL.md (+ LICENSE.txt ほか)
```

- [実機] 13件。manifest の `source` は `anthropic` が4件、`anthropic-example` が9件。利用者がアップロードした同期Skillは0件。
- [実機] 公式資料には `synced/` までしか書かれていないが、実機ではその下に **`<bucket>/` がもう1階層ある**。アダプター（STEP 01-03）はこの階層に対応する必要がある。この構造は公式に書かれていないため、版によって変わり得る [未確認]。
- [実機] 同じ Anthropic 製の Skill でもライセンスは一律ではない。`docx` / `pdf` / `pptx` / `xlsx` / `skill-creator` は Apache-2.0 で、`built-in-browser` / `chrome-browser` / `computer-use` は「© Anthropic, PBC. All rights reserved.」の独自条件。frontmatter に `license` がある Skill とない Skill もある。**「公式だから同じ扱い」にはできない**ので、設計 §7.2 の「対象ファイルと同梱資産を個別に確認する」方針を裏付ける結果。
- [公式] フォルダ名 `synced` と名前 `anthropic-skills` / `anthropic-skills:*` は予約されている。

### 2.3 プラグイン（実機）

`claude plugin list` の出力 [実機]:

| 区分 | プラグイン |
|---|---|
| Installed（user） | `unslop@heydamir` |
| Synced from claude.ai | `skill-workshop`、**`scriptify` 0.4.0**、`superpowers` 7.1.0、`claude-md-management` 1.0.0、`claude-code-setup` 1.0.1、`frontend-design` 1.1.1、`ralph-loop` 1.0.1、`security-guidance` 2.0.25 |
| Built-in | `cc-plugin-agents-md`、`cc-plugin-easel`、`cc-plugin-plugin-authoring` |

- [実機] 同期プラグインは `~/.claude/plugins/synced/<bucket>/<uuid or name>/` に置かれ、隣の `*.meta.json` に `marketplace_kind` が入っている。値は `account_uploads`（「My Uploads」、利用者がアップロードしたもの）と `other_catalog`（`anthropic-plugin-directory`）。**この場所と形式は、今回読んだ公式ページには書かれていない** [未確認]。
- [実機] `account_uploads` はアップロードした人を示すだけで、作者を示すものではない。出所判定（STEP 02-01）では「自作の根拠の一つ」として使い、作者は利用者に確認する。
- [公式] プラグインのSkillは `plugin:skill` の名前空間。`${CLAUDE_PLUGIN_DATA}` は `~/.claude/plugins/data/<id>/`。インストール済みプラグインのキャッシュの場所は公式ページに書かれていない [未確認]。実機では `~/.claude/plugins/cache/<marketplace>/<plugin>/<sha>/`。
- [公式] `claude plugin validate`、`claude plugin list`、`claude plugin details`（構成要素の一覧と**予測トークンコスト**）、`claude plugin eval`（**プラグインなしのベースライン**と比べる評価）がある（`claude plugin --help` [実機]）。

### 2.4 frontmatter・名前

| 項目 | Agent Skills 仕様 [公式] | Claude Code [公式] |
|---|---|---|
| name | 必須。1〜64文字、`a-z0-9-`、先頭と末尾にハイフン不可、`--` 不可、ディレクトリ名と一致 | 任意。省略するとディレクトリ名 |
| description | 必須。1〜1024文字 | 推奨。`when_to_use` と合わせて一覧では1,536文字で切られる |
| license / compatibility(≤500) / metadata / allowed-tools(実験的) | 任意 | 受け付けるが動作には使わない（allowed-tools は使う） |
| Claude Code 独自 | — | `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`, `hooks`, `paths`, `shell` |
| 未知のフィールド | 規定なし | **黙って無視** |
| YAMLが壊れている場合 | 規定なし | **フィールドなしで読み込まれる** |
| 大きさの目安 | 本文は500行未満・5,000トークン未満を推奨。参照は1階層まで | 500行未満を推奨（上限ではない） |

**影響:**
- Scriptfy の厳格なパーサー（重複キーの拒否など）は Claude Code より厳しい。壊れたYAMLの Skill も Claude Code 上では「動いている」ので、棚卸しでは「存在しない」と扱わず、`frontmatter警告付きで存在` と報告する。
- 派生名 `<name>-scriptfy`（9文字追加）は、元の名前が **56文字を超えると64文字の上限を超える**。安全な別名の規則が必要（STEP 04-03）。
- claude.ai にアップロードする場合は仕様にあるフィールド以外がエラーになる [公式]。派生Skillを claude.ai に同期させる用途は対象外としておく。

### 2.5 引数・手動起動・読み込み

- [公式] `/scriptfy inventory` のように、メッセージの先頭に書くと起動する。引数は `$ARGUMENTS`、`$0`/`$1`、`$ARGUMENTS[N]`、`arguments:` で付けた名前で受け取る。区切りはシェルと同じ規則。
- [公式] `-p` モードでも、ユーザーが起動するSkillは使える（プロンプトの先頭に `/skill-name`）。ただし `-p` では**先頭の1件だけ**が読み込まれる。
- [公式] 起動時に読み込まれるのは description だけで、本文は呼び出したときに1つのメッセージとして入り、そのまま残る。補助ファイルは参照したときだけ読む。scripts は「読み込まれず、実行される」。
- [公式] Skill のディレクトリはライブ監視されている。表示されないときは `/reload-skills`。
- [公式] 本文の `` !`command` `` は送信前に実行される。`disableSkillShellExecution: true` で無効にできる。**Scriptfy の SKILL.md ではこの機能を使わない [提案]**（設定によって動かなくなるうえ、安全面の確認対象も増えるため）。
- [公式・要約] `/skill-doctor`、`skillOverrides`、`skillListingBudgetFraction` はページ後半の要約でしか確認できていない。

### 2.6 計測（ベンチマーク）

- [公式] `--output-format json|stream-json`、`--max-budget-usd`、`--no-session-persistence`、`--max-turns`、`--setting-sources`、`--disable-slash-commands`、`--json-schema`。
- [公式] JSON の結果で名前が書かれているのは `result`、`session_id`、`total_cost_usd`（モデル別の内訳あり。フィールド名は記載なし）、`structured_output` だけ。**`usage` の中身（input/output/cache の各トークン数）、`duration_ms`、`num_turns` は公式ページに書かれていない** [未確認]。STEP 04-02 で実際の出力を見て確認する（設計 §12 と一致）。
- [公式] `--bare` は**サブスクリプションのログインを使わず `ANTHROPIC_API_KEY` を使う**。サブスクリプション利用者の環境では、`--bare` による条件そろえは使えない可能性がある。
- [実機] `claude plugin details` の「予測トークンコスト」と `claude plugin eval` の「ベースラインとの比較」は、Scriptfy の比較計測の補助や照合に使えそうな公式機能。採用するかは STEP 04-02 で判断する（今回は評価していない）。

### 2.7 隔離

- [公式] Claude Code の Bash サンドボックスは「**security boundary ではない**」と明記されている。ファイルの読み取りはほぼ制限されず、Read/Edit/Write/WebFetch はサンドボックスの外で動く。公式は「コンテナかVMを使う」よう勧めている。→ **設計 §10.2 の「Docker互換コンテナを参照ランナーにする」方針と一致する。**
- [実機] Docker 20.10.6 には、設計が求める `--read-only`、`--cap-drop`、`--security-opt no-new-privileges`、`--network none`、`--pids-limit`、`--memory`、`--user` などのオプションがある [未確認：今回は実際にコンテナを起動して確かめていない。イメージの取得（ダウンロード）も行っていない]。
- Docker Desktop と Engine が2021年版のままで、現在のセキュリティ修正が入っていない可能性が高い。**隔離の土台として使う前に更新するかどうか、ユーザーの判断が必要**（§6 課題5）。

### 2.8 GitHub Actions

- [公式] `GITHUB_TOKEN` は既定で読み取りのみにする。アクションはフルSHAで固定する（lockfile があればそちらを優先）。`run:` に式を直接展開せず `env:` を経由する。`pull_request_target` は避ける。self-hosted runner は公開リポジトリではほぼ使わない。
- [公式・要約] `schedule` は既定でUTC、任意で IANA タイムゾーンを指定できる。最短5分間隔。混雑時には遅れたり実行されなかったりする。既定ブランチだけで動く。公開リポジトリでは60日間更新がないと無効になる。`workflow_dispatch` の inputs は最大25個。→ 設計 §14.2 と矛盾はない。タイムゾーンを指定できる点は STEP 07-03 で本文を再確認する。

## 3. Skill の読み取り・書き込み範囲 [提案・要承認]

| 対象 | v0.1 読み取り | v0.1 書き込み | v0.2 書き込み |
|---|---|---|---|
| 明示されたルート（fixture、テスト用のSkillルート） | ○ | ×（Scriptfy の作業領域だけ） | ○ 派生物 `<name>-scriptfy` をテスト用ルートにだけ置く |
| personal `~/.claude/skills/<name>/` | ○（利用者がルートを指定した場合） | × | 原則 ×。STEP 04-05 で個別に承認された1件だけ |
| project `<root>/.claude/skills/<name>/` | ○（`--project-root` で指定） | × | テスト用のプロジェクトだけ |
| synced `~/.claude/skills/synced/<bucket>/` | ○ manifest と最小限のメタデータ、存在の確認だけ | **禁止** | **禁止** |
| plugin（`~/.claude/plugins/**`） | △ `claude plugin list` の結果、または利用者が指定したプラグインルートのメタデータだけ。キャッシュを総当たりで走査しない | **禁止** | **禁止** |
| enterprise / managed | ○ 存在すれば | **禁止** | **禁止** |
| `.trash/`、`.staging/` | × 対象外として記録 | 禁止 | 禁止 |
| 会話ログ（`~/.claude/projects/`、`history.jsonl`）、`~/.claude.json`、`settings*.json` の値、`sessions/`、`security/` | **読まない** | 禁止 | 禁止 |
| Scriptfy の状態 `~/.local/state/scriptfy/` | — | ○（0700/0600） | ○ |
| 元の Skill のディレクトリ | ○ | **禁止** | **禁止** |

v0.1 では「ホーム全体の自動走査はしない」「未走査を『存在しない』と書かない」を守る（設計 §6.1 のまま）。

## 4. v0.1 / v0.2 の対応範囲 [提案・要承認]

詳細は `docs/research/support-matrix.md`。

- **v0.1（棚卸し・出所・可否）:** macOS x86_64、**Python 3.12（決定。§9 D-3）**、Claude Code 2.1.333。personal / project / 明示ルートを実装する。synced は `<bucket>` 階層を含めて読み取り専用で認識する。plugin は `claude plugin list` の結果をもとに「認識・未対応」として表示する。
- **v0.2（Python変換・隔離検証・比較・適用・復元）:** 上記に加えて Docker による隔離が必須。Docker を更新しない場合は STEP 03-04 で BLOCKED になる可能性がある。計測はまず `--output-format json` の実際の出力を確認してから設計する。
- **v0.1/v0.2 で対象外:** Linux 実機、Windows/WSL2、Apple Silicon、Python 3.11 と 3.13 以降（未検証として表示）、enterprise / bundled / MCP Skill の変換。

## 5. 独自実装の方針 [提案]

- `trailofbits/calcifier`（MIT、Python、2026-10 作成）は Scriptfy の「変換」と目的がかなり近い。ただし設計 §1.4 に従い**コードは取り込まず独自に実装する**。STEP 00-02 より前に、calcifier の README・docs を読んで差分（出所・権利のゲート、ハッシュで縛る承認、隔離した回帰検証、損益分岐の計測、復元）を確認し直すことを勧める。
- `skill-flow/skflow` には**ライセンスが設定されていない**ので、コードを参考にすることも避ける。
- **利用者の既存プラグイン `scriptify`（ren-m483/scriptify、MIT、v0.4.0）** は廃止し、すべて削除したうえで Scriptfy を新しい Skill として作り直す（§9 D-1）。旧版のコードは再利用しない。

## 6. 設計上の課題・改善案

| # | 重要度 | 課題 | 提案 |
|---|---|---|---|
| 1 | **高** | Scriptfy の作業ディレクトリが、ホームディレクトリ全体のGitリポジトリ（`~`）の中にある。この親リポジトリには、ほかのプロジェクトの削除予定ファイルが大量にある。うっかり `git add` / `commit` すると親リポジトリに入る。さらに Claude Code の project Skill の探索がリポジトリのルート（`~`）まで遡る | STEP 00-02 で、Scriptfy 専用のリポジトリをどう作るか決める（入れ子の `git init` にするか、ホームのリポジトリ外へ移すか）。親リポジトリには触れない |
| 2 | 高 | `~/Documents` が iCloud で同期されている。venv、状態ファイル、fixture のハッシュ試験、読み取り中の変更検知（TOCTOU）試験が、iCloud によるファイルの退避（dataless）や同期の競合で不安定になるおそれ | リポジトリを iCloud の外（例: `~/dev/scriptfy`）に置く。または venv と状態ディレクトリだけでも外に置く |
| 3 | 中 | 設計文書が `docs/` ではなくリポジトリ直下にある（実装計画 §16 の前提と違う） | STEP 00-02 で `docs/` へ移すことを提案。今回は移していない |
| 4 | **高** | 利用者の既存プラグイン `scriptify`（棚卸し、トークン計測、第三者Skillの複製、上流の確認、繰り返し依頼の検出。MIT、GitHub 公開済み）が、設計書・計画書にまったく書かれていない。名前も `scriptfy` と `scriptify` でほぼ同じなので、`/scriptfy` と `/scriptify:*` が利用者とモデルの両方で混同されやすい | ① 関係を決める（後継・統合・別製品）。② 既存のコード（`scan_skills.py`、`measure_tokens.py` など）を再利用候補として権利と安全性を確認する（設計 §1.2「既存コードを再利用」）。③ 名称を見直すかどうか決める |
| 5 | 高 | Docker Desktop 3.3.3 / Engine 20.10.6 は2021年版。隔離の土台としての信頼性が低く、VMのメモリが約2 GB、ディスクの空きが18 GiB | 更新するか（ユーザーの作業、承認が必要）、別の実行環境を使うかを STEP 00-03 の隔離方式の承認時に決める。それまでコンテナを使う試験は未実施のまま扱う |
| 6 | 中 | Python 3.11 が入っていない。既定の `python3` は 3.8 | 検証対象を **3.12 と 3.13** に変えるか、uv で 3.11 を入れるか（依存の導入にあたるので承認が必要）を決める。どちらでも、インタープリターは絶対パスか `uv run --python` で固定する |
| 7 | 中 | Claude Code が2系統（2.1.333 と 2.1.156）、Git も2系統（2.15.0 と 2.50.1）ある | 互換性表と計測の記録に、実行ファイルの絶対パスと版を必ず残す |
| 8 | 中 | `--output-format json` の usage のフィールドが公式に書かれていない | 設計 §12 のとおり、STEP 04-02 で実際の出力から確かめる。フィールドがなければ N/A にする |
| 9 | 低 | `--bare` は API キーが前提で、サブスクリプションでは使えない | ベンチマークで条件をそろえる方法として、`--setting-sources` の指定、専用の作業ディレクトリ、`--no-session-persistence` の組み合わせを検討する |
| 10 | 低 | 派生名 `-scriptfy` を付けると64文字の上限を超える場合がある | 名前を縮める規則と、衝突したときの扱いを STEP 04-03 の設計に加える |
| 11 | 低 | 同期プラグインの置き場所と `.meta.json` は公式に書かれていない | 版に依存する [未確認] 情報として扱う。plugin の認識は `claude plugin list` の出力を優先する |
| 12 | 情報 | 調査中の 20:00:12 に `~/.claude/plugins/known_marketplaces.json` の `lastUpdated`（claude-plugins-official）が更新された。本調査のコマンドの実行時刻とは一致しない（`claude plugin list` は 20:04:45 に実行） | Claude Code 本体の自動更新と推定するが断定はしない。Scriptfy の試験で「原本が変わっていない」と判定する範囲から、Claude Code 自身が書き換える管理ファイルは外す |

**課題の状況（2026-12-14、ユーザーの回答後）:** 1 → D-2 で方針決定（具体的な手順は STEP 00-02 で決める）／2 → 未回答／3 → 解決（D-4）／4 → D-1 で決定／5 → 未回答／6 → D-3 で決定（3.12）。7〜12 は記録のみで、判断は不要。

## 7. 未確認事項（今回は確認できなかったもの）

1. 実機の `/skills` の一覧。対話画面のコマンドで、`claude -p` で実行すると利用者の利用枠を消費するため、実施していない。**利用者に対話画面で `/skills` を実行していただくか、`-p` で実行する許可が必要。**
2. コンテナを実際に起動して、`--read-only` / `--network none` などが効くかの確認（イメージのダウンロードが必要なため未実施）。
3. Linux、WSL2、Apple Silicon での動作。
4. `--output-format json` の結果に入るフィールドの実際の中身。
5. 「rote」という先行OSS候補の実体（同名のリポジトリは見つかったが、Skill の変換ツールとしては特定できなかった）。
6. 公式ページ後半の要約でしか確認できなかった部分（`skillOverrides`、`/skill-doctor`、説明文の予算、schedule のタイムゾーン）。
7. 名前「Scriptfy」の商標。PyPI と npm の `scriptfy` は未登録だった（404）。GitHub には無関係の小さな同名リポジトリが複数ある。
8. enterprise Skill の macOS での具体的なパス。

## 8. 参照資料（2026-12-14 取得）

- Claude Code Skills: https://code.claude.com/docs/en/skills
- Agent Skills Specification: https://agentskills.io/specification （版と日付の表記なし）
- Claude Code CLI reference: https://code.claude.com/docs/en/cli-reference
- Run programmatically (headless): https://code.claude.com/docs/en/headless
- Sandboxing: https://code.claude.com/docs/en/sandboxing, https://code.claude.com/docs/en/sandbox-reference
- Plugins reference: https://code.claude.com/docs/en/plugins-reference
- Settings: https://code.claude.com/docs/en/settings, https://code.claude.com/docs/en/managed-settings, https://code.claude.com/docs/en/settings-reference（後半は要約のみ）
- GitHub Actions secure use: https://docs.github.com/en/actions/reference/security/secure-use
- GitHub Actions events: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows（schedule / workflow_dispatch の節は要約のみ）

## 9. 決定事項（2026-12-14 ユーザー回答）

| ID | 決定 | 影響 |
|---|---|---|
| D-1 | 旧 `scriptify`（自作プラグイン）は**すべて削除**し、Scriptfy を**新しい Skill として一から作り直す** | 旧版のコードと文書は再利用しない（設計 §1.2 の「既存コードの再利用」は旧 scriptify には適用しない）。課題4の名前の混同は、旧版を撤去すれば解消する |
| D-2 | Git は、旧 scriptify で使っていたリポジトリ（GitHub `ren-m483/scriptify`）を使う。中身はすべて削除して作り直す | 手順と承認は STEP 00-02 以降で行う。下の「D-2 の注意点」を参照 |
| D-3 | 検証に使う Python は **3.12** | 3.11 は導入しない。3.13 以降は未検証として表示する。インタープリターは 3.12 に固定する（既定の `python3` は 3.8 なので使わない） |
| D-4 | 設計文書を `docs/` 配下へ移した（ユーザーが実施） | 実装計画 §16 の前提と一致した |

**D-2 の注意点（2026-12-14 に `gh api` で読み取り専用で確認。リポジトリには何も変更していない）:**

- リポジトリは**公開（public）**。ブランチは `main` のみで、コミットは13件。タグとリリースはない。`.github/workflows/test.yml` は有効（active）。
- 公開リポジトリなので、push した時点で開発途中の内容が公開される。実装計画では GitHub 公開は STEP 09-03 で、STEP 00-02 では禁止されている。→ **push するかどうか、いつ push するか、非公開にするかを、STEP 00-02 の開始前に決めておく必要がある。**
- ファイルを削除するコミットを作っても、旧版の**履歴（13コミット）は残る**。履歴まで消すには、履歴の書き換え（force push）かリポジトリの作り直しが必要で、どちらも元に戻せない操作になる。→ 実施する場合は個別に承認を得る。
- 旧版の `test.yml` は、push すると動く。新しい構成の最初のコミットで、削除するか置き換える必要がある。
- 旧版は claude.ai の「My Uploads」から、この端末へプラグインとして同期されている（`scriptify@synced`）。claude.ai 側から削除するのはユーザーの操作。削除するまでは、`/scriptify:*` の Skill がこのセッションにも読み込まれ続ける。
- リポジトリ名 `scriptify` と製品名 `Scriptfy` が一致しない。名前を変えるかどうかは STEP 09-01 で判断する。
- ローカルの `~/Documents/Scriptfy` は、いまはホームの Git リポジトリの中にあり（課題1）、しかも iCloud で同期されている（課題2）。どこに clone するか、どう初期化するかは STEP 00-02 で決める。

## 10. 承認後の追記（2026-12-14）

- §7 の1（/skills）と4（JSON のフィールド）は、実機で確認できた（`docs/evidence/STEP-00-01/skills-realcheck.md`）。`/skill-doctor` が組み込みコマンドとして存在することも確認した。新たな未確認事項として、接頭辞なしの `deep-research` の出所がある。
- 課題2（iCloud）は、いったんユーザーが受容した（D-7）。しかし STEP 00-02 で、iCloud が付ける hidden フラグによって venv が壊れる不具合が実際に起きたため、リポジトリを `~/Projects/Scriptfy` へ移した（D-11、**解決**）。§1 と §9 の `~/Documents/Scriptfy` は、調査した時点での記録。
- 課題5（Docker）は、ユーザーが更新を決めた（D-8）。最新版は 4.102.0（2026-12-07）で、Intel 版の配布は続いている。「現在と直前2つの macOS をサポート」と書かれているが、macOS 26 が対象に入るかは明記されていない。3.x から更新したときにデータが引き継がれるかは、公式には書かれていない。この端末には、ほかのプロジェクトのイメージ 59個（22.5 GB）とボリューム 16個がある。→ **更新済み**: 4.102.0 / Engine 29.10.1 / cgroup v2。データは件数で引き継ぎを確認。§2.7 で「未確認」としていた隔離オプションも、実機で動作を確認した（`docs/evidence/STEP-00-01/docker-update.md`）。

- **訂正（2026-12-15、STEP 00-03）:** §2.4 の「元の名前が56文字を超えると64文字の上限を超える」は誤り。`-scriptfy` は9文字なので、**55文字を超える**（56文字以上の）名前で上限を超える。詳細は ADR 0002 §8。

公式ページには、どれも更新日の表記がなかった。機能ごとに最低バージョンが書かれている（例: 同期 v2.1.273、サンドボックスの認証情報保護 v2.1.341）。実機の 2.1.333 は v2.1.341 より古いので、**v2.1.341 以降の機能は実機では使えない可能性がある** [未確認]。
