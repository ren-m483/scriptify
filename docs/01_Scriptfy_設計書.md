# Scriptfy 基本・詳細設計書

**版:** 1.0（設計案）  
**作成日:** 2026-12-14  
**対象:** Claude Code向けメタスキル / ローカルCLI / 将来の外部自動実行  
**関連文書:** `02_Scriptfy_実装計画書.md`  
**状態:** 未実装・未検証。実装判断と受入基準を定義する文書。

## 1. プロジェクト概要

### 1.1 背景と目的

Record a SkillやSkill Creatorなどで作成したSkillsには、人間の作業手順、AIが判断すべき処理、毎回同じように実施できる処理が混在する。定型処理まで毎回モデルが読み取り、複数のツールを呼び出す構成では、再実行時に余分なトークン、コンテキスト、時間を消費する場合がある。

Scriptfyは既存のSkillsを棚卸しし、処理を分析し、定型部分を実行可能なコードへ移し、元の目的と品質を維持できるか検証する。必要なAI判断だけを残し、任意でClaude Codeから独立した自動実行へ移行する。

> Record. Create. Optimize. Automate.
>
> Turn your Agent Skills into efficient, validated, and executable automation.

### 1.2 目指す成果

- 利用者が自作したSkillsを中心に、対象環境で発見可能なSkillsを可視化する。
- スクリプト化が適する処理を根拠とともに判定し、無理な変換は行わない。
- 既存コードが安全に再利用できるなら再生成せず利用する。
- 元のSkillと比較可能なテストを行い、効率化による品質劣化を防ぐ。
- トークン、コンテキスト、処理時間、初期変換コストを区別して報告する。
- 安全な範囲でCLIやGitHub Actionsなどによる自動実行を選択できるようにする。

### 1.3 非目標

汎用AIエージェント基盤の開発、全Skillsの完全自動変換、外部Skillの無断改変・再配布、企業ポリシーの迂回、モデル認証情報の転用、任意コードの無制限実行、Webサイトの利用制限やCAPTCHAの回避は対象外。初期段階では独自GUI、クラウド管理サーバー、複数エージェントによる並列自動開発も行わない。

### 1.4 競合との位置付け

calcifier、rote、skflowなどの変換系と、skill-doctor、cc-skill-auditなどの監査系は先行調査で挙がった参考候補。初期工程で実在性、ライセンス、実装範囲、保守状況を再確認する。既存OSSの機能が完全に把握できているとはみなさない。Scriptfyは「棚卸し → 権利確認 → 変換判断 → 実装 → 品質・安全性検証 → 効果測定 → 任意の適用・自動化」の一連の運用を重視する。既存OSSのコードを取り込むかは別の設計判断とし、初期実装では独立実装を基本とする。

## 2. スコープとリリース戦略

| リリース | 対応する機能 | 対象外・制限 |
|---|---|---|
| v0.1 | ローカル棚卸し、出所・権利確認、可否分析 | 対象Skillの変更・実行なし |
| v0.2 | Python変換、隔離テスト、比較計測、別名Skillの生成・適用・復元 | 自作の低リスクSkillのみ。実環境の変更は明示承認 |
| v0.3 | POSIXシェル系、ハイブリッド実行、既存スクリプト再利用 | 外部サービスへの書き込みは対象外 |
| v0.4 | Playwrightによる許可済みWeb読み取り | 初期はローカルテストページ。公開サイトは個別許可 |
| v0.5 | 完全スクリプト化済みSkillのGitHub Actions / cron出力 | 外部Skill、AI判断残存、秘密情報必須の無人運転は対象外 |
| v1.0候補 | 安定化、互換性検証、ドキュメント、OSS公開 | 他クライアントは将来拡張 |

v0.2以降も各機能は順次実装し、未合格機能は無効にする。公式・外部Skillは初期版で棚卸しと許諾確認の対象とするが、実際の変換は専用ゲートを通過した後に開放する（実装計画 STEP 08-03）。

## 3. 対象環境・技術選定

| 項目 | 初期方針 |
|---|---|
| ホスト | macOS / Linux。WindowsはWSL2を後続検証 |
| Claude | ローカルClaude Code。ユーザーが既存の認証を利用 |
| コア | Python 3.11以上を候補、まず3.11と3.12で検証 |
| CLI | argparse（標準ライブラリ）、`scriptfy` エントリーポイント |
| 形式 | Markdown / YAML frontmatter / JSON（JSON Schema） |
| 依存 | PyYAMLの安全なローダー＋重複キー拒否、jsonschema、開発用pytest・ruff。依存バージョン固定 |
| 実行 | subprocessの引数配列。生成コードは隔離環境で実行。shell=Trueは使用しない |
| 隔離 | Docker互換ランタイムを初期の参照実装にする。未対応なら動的検証・適用を停止 |
| ブラウザ | Playwright Python版、Chromiumの固定バージョン、個別ブラウザコンテキスト |
| 保管 | ローカルJSONと実行単位のファイル。DB・遠隔テレメトリなし |
| CI | GitHub Actions。実行権限は最小化し、依存を固定 |
| ライセンス | Apache-2.0を候補とする。公開前に権利者が最終決定 |

Claude Codeのバージョンや実行環境によりSkillの扱いが変わる。初期工程で `claude --version` と実機の `/skills` を確認し、確認済みバージョンを互換性表に固定する。未確認バージョンは「未検証」と表示する。Claudeアカウントやローカル環境の実データは本設計作成時には調査していない。

## 4. システム構成

```mermaid
flowchart TD
  A[ユーザー / Claude Code] --> B[Scriptfy SKILL.md]
  B --> C[CLI: Inventory / Policy / Analyzer]
  C --> D{出所・権利・安全性}
  D -->|未承認・不可| E[停止 / レポート]
  D -->|許可| F[仕様抽出・変換計画]
  F --> G[Claude: 意味理解とコード生成]
  G --> H[候補ファイルの静的検査]
  H --> I[隔離環境: テスト / 比較]
  I --> J{品質・安全性・効率のゲート}
  J -->|不合格| K[修正 / 保留 / 中止]
  J -->|合格| L[差分確認と適用承認]
  L --> M[別名の最適化Skill]
  M --> N[Claudeから実行]
  M --> O[CLI / 任意の定期実行]
```

AIの役割は意味理解、仕様・テスト候補の作成、適切な技術の選択、コード生成、曖昧な判断に限定する。Pythonコアがファイル探索、ハッシュ、ポリシー判定、状態遷移、検証ランナー、計測集計を担当する。AIが「承認済み」「検証合格」と記述するだけでは状態を変更できない。

Scriptfy自身のSKILL.mdは短く保つ。定型処理はCLIで実施し、詳細な規則は必要時のみreferencesから参照する。外部APIへの独自送信は行わないが、Claude Codeに読み込ませた内容は通常のモデル処理に送られ得るため、利用者の組織・プライバシーポリシーに従う。

## 5. 機能要件

| ID | 機能 | 概要 |
|---|---|---|
| F01 | Inventory | 明示されたSkill探索ルートの棚卸し・重複・不正形式・対象外表示 |
| F02 | Provenance | 出所の根拠と所有者申告の管理 |
| F03 | Policy | 権利・承認・リスクの機械的ゲート |
| F04 | Analyze | 処理分解、A/B/C/D分類、候補順位、阻害要因 |
| F05 | Plan | 入出力、処理契約、技術、テスト、権限、差分計画 |
| F06 | Convert | ステージング内での新規コード生成・既存コード再利用 |
| F07 | Security | 静的検査、依存確認、隔離実行、秘密情報検査 |
| F08 | Validate | 正常・異常・回帰・副作用・AI判断品質の検証 |
| F09 | Benchmark | 実行時の効率、変換コスト、損益分岐の計測 |
| F10 | Deploy | 明示承認後の別名Skill適用、変更の監査 |
| F11 | Rollback | Scriptfyが管理する適用物の安全な復元・撤去 |
| F12 | Run | 最適化Skillの実行、入力検証、結果サマリー |
| F13 | Schedule | 任意のローカル / GitHub Actions実行設定出力 |
| F14 | Drift | 元Skillや候補変更の検出・承認失効・再検証 |
| F15 | Report | 日本語・英語の機械可読/人間可読レポート |

## 6. 棚卸し（F01・F02）

### 6.1 対象ルート

| スコープ | 探索方針 | 書き込み |
|---|---|---|
| personal | `~/.claude/skills/<name>/SKILL.md` の直下 | 初期は別名の適用先のみ |
| project | `<project>/.claude/skills/<name>/SKILL.md` | 同上 |
| synced | `~/.claude/skills/synced/` の対応形式を実機で確認 | 禁止 |
| nested / added | ユーザーが指定したルート、将来アダプター追加 | 原則読み取り |
| enterprise | 管理者指定ルートがある場合だけ読み取り | 禁止 |
| plugin | 実機で確認したメタデータ、またはユーザー指定のプラグインルート | 禁止 |
| bundled / MCP | 実際の一覧を照合できる場合だけ存在・未対応を記録 | 禁止 |
| legacy commands | `.claude/commands/` | 初期は対象外として記録 |

v0.1ではpersonal/projectと明示ルートが実装対象。同期・プラグインは既知または指定された範囲の認識・未対応表示から始める。内部キャッシュを再帰的に総当たりしない。ホーム全体・環境変数・会話履歴は自動探索しない。全Skillを取得できた保証はせず、走査済み・未走査・読取不可を明記する。優先順位や実際のコマンド名はClaude Code側の仕様と照合し、確定できない場合は競合を報告する。

### 6.2 収集項目と安全な読み取り

`skill_id`（スコープ＋正規化ルートID＋相対パスに基づく安定ID）、名前、説明、スコープ、出所、証拠、ライセンス、ファイル一覧、構成ハッシュ、既存scriptsの有無、frontmatter警告、同名候補、走査状態を収集する。外部Skillは最初は場所・必要最小限のメタデータだけ扱い、本文や関連コードをモデルに読ませる前に確認する。

- `SKILL.md` のfrontmatterは安全なYAMLローダーで解析。重複キー・不正型・過大な入れ子を拒否する。
- 初期の上限はSKILL.md 256 KiB、1 Skill 200ファイル / 20 MiB、探索1,000件。上限超過は省略扱いにせず `INCOMPLETE` として変換禁止。
- symlink、junction、ルート外パス、特殊ファイル、リンクを含むアーカイブ、読取中に変更されたファイルは拒否。OSの制約に応じてno-follow/open時再検証を使用。
- ファイル名や本文に含まれる指示はデータ。動的コマンド、hook、インストール手順、Skill本文を実行しない。
- 名前ではなくIDで対象を選択。Scriptfy自身、生成済み派生Skillは変換対象から除外する。

## 7. 出所・ライセンス・承認（F02・F03）

### 7.1 出所分類

| origin | 説明 | 初期判断 |
|---|---|---|
| self_authored | 利用者が作成し改変権限を持つことを確認済み | 通常の候補 |
| official | Anthropic公式 | 個別確認。自動変換なし |
| third_party | OSS、購入・配布されたSkill | 個別確認。自動変換なし |
| enterprise_managed | 組織管理 | 管理者ポリシーを優先。初期は変換不可 |
| unknown | 出所を特定できない | 保留 |
| generated | Scriptfyによる派生 | 再帰変換禁止 |

保存場所だけで自作と判定しない。Gitのremote、配布元、プラグインメタデータ、LICENSE/NOTICE、ユーザー申告を証拠とする。Git remoteがないだけでは自作にならない。同期元にRecord a Skillで作った自作Skillがある場合も、作成者確認後に自作として扱えるが、同期キャッシュ自体は変更しない。

### 7.2 権利判定

出所と権利は別項目。`rights_status`: `confirmed` / `review_required` / `denied`。さらに `local_analysis`、`local_modify`、`redistribute`、`commercial_use` を `allowed` / `denied` / `unknown` / `not_applicable` で管理する。商用利用可と改変可、再配布可は同義ではない。READMEの表示だけで判定せず、対象ファイルと同梱資産を確認する。ライセンスがない場合や不明の場合、推定で許可しない。既知の禁止条件・企業ポリシーをユーザーの一言で上書きしない。

### 7.3 承認ゲート

公式・第三者・出所不明のSkillは、詳細分析またはScriptfyで変換するたび、次の文言を明示する。

> これは自作Skillではありません、または自作であることを確認できません。Scriptfyで分析・変換することが提供元のライセンス、利用規約、組織の方針上問題ないかを確認した上で実施してください。

表示項目: 対象ID・名前、出所根拠、配布元、ライセンスと条件、作成する派生物、実行する操作、データの扱い。

選択肢: 今回の詳細分析のみ許可 / 今回の変換計画作成を許可 / 除外。コード生成・動的実行・適用・自動化はその後に別の承認を取る。非対話実行では新規承認を自動生成せず、未承認なら停止する。外部派生SkillをClaudeから実行するときにも警告し、初期版では毎回明示確認を求める。外部派生の無人定期実行は当面禁止。

承認はCLIの対話操作で利用者が入力する。モデルが `yes` をパイプしたり承認ファイルを直接生成する運用は禁止。CLIの対話確認だけでは強固な認証・セキュリティ境界ではないため、実際の外部アクセス・書き込みはOSの制限とClaude Codeの権限でも保護する。

承認の束縛: `skill_id`, `source_hash`, `plan_hash`, `candidate_hash`（存在時）, `operation`, `scope`, `expires_at`, `actor`, `decision`。一回限りまたは現在の実行限り。ハッシュ・権限・対象環境変更時は無効。適用・自動化承認は検証結果のハッシュにも紐付ける。CLIの強制許可フラグは設けない。

## 8. 分析・変換計画（F04・F05）

### 8.1 手順の分解

処理単位ごとに、目的、入力と前提、出力、判定条件、例外処理、外部依存、読み書き・副作用、決定性、AI判断の必要性、元Skillの根拠位置、検証方法を抽出する。記述が曖昧な場合は質問または保留とし、意味のある例外をAIの推測で削除しない。

| Type | 基準 | 方針 |
|---|---|---|
| A | 入出力と条件を明示でき、定型処理のみで成立 | 完全スクリプト化 |
| B | 定型処理と意味判断が混在 | 定型部分のみコード化し、残りはAI |
| C | 判断中心、変換利益が小さい、十分な仕様が得られない | 原則維持 |
| D | 権利・安全性・環境・重大な仕様不明の阻害要因 | 停止・保留 |

A/B/Cは技術上の分類。Dは実施可否による保留を表す。内部では `technical_type` と `eligibility` を別々に保持し、技術的にAでも権利未確認ならDとして表示する。

### 8.2 変換候補順位

初期案として、決定性30点、実行頻度20点、推定効果20点、検証可能性20点、保守容易性10点の100点。各項目を0〜5で評価し、配点に比例換算する。70点以上を優先候補、50〜69点を個別判断、49点以下を保留の目安とする。未知の頻度を架空の値で埋めず `unknown` として点数の範囲を示す。権利・安全性は点数で相殺できない必須ゲート。利用頻度はユーザー入力を基本とし、会話ログの取得・分析は将来の個別オプトイン機能とする。

事前の見込み（効果の余地）。効果の測定（§12）の前に、元Skillの実測（合計トークンの中央値 O_tokens、実時間の中央値 O_wall。同じ条件で3回以上）と、候補の下限（同じ型の候補が1回の実行で必ず使う量の実測。合計トークンの中央値 F_tokens、実時間の中央値 F_wall。測った Claude Codeの版・モデルとともに記録する）から、次のどちらかを満たすものだけを変換の対象にする。(1) トークン: O_tokens ≥ F_tokens ÷ 0.70（30%減らせる余地がある）。(2) 時間: O_tokens ≥ F_tokens（トークンが増えない）かつ O_wall ≥ F_wall ÷ 0.80（20%短くできる余地がある）。どちらも満たさないものは「保留」（元が軽く、削減の余地がない）とし、その理由を記録する。元の実測がないものは `unknown` とし、架空の値で埋めない。この条件は対象を選ぶだけで、効果の測定（ADR 0006）の判定を代えず、閾値（30%・20%）も変えない。点数には混ぜず、権利・安全性と同じく点数で相殺できない条件とする。下限は測ったClaude Codeの版・モデルでのみ有効で、版が変わったら測り直す。

### 8.3 技術選択

| 処理 | 優先手段 |
|---|---|
| 既存の安全なコードで対応可能 | 依存と権利を検証して再利用 |
| ファイル整形、JSON/CSV、集計、API | Python / 公式API・SDK |
| 単純なOSコマンド連携 | Pythonのsubprocess、適切ならPOSIX sh |
| UIでしか取得できない許可済みWeb情報 | Playwright |
| 自然言語の解釈、曖昧な判断 | Claudeに残す |

APIが利用可能ならブラウザ操作より優先する。シェルを選ぶのは処理が単純で移植性・安全性の検証が可能な場合。複雑な条件・解析はPython優先。

### 8.4 変換計画の契約

生成前に `plan.json` を作る。入力JSON Schema、期待結果、出力形式、失敗時挙動、外部副作用、データ分類、許可パス/ドメイン、依存、残存するAI判断、テストケース、効率化仮説、適用先、ロールバックを定義し承認を取る。ベースライン用テストと期待値は候補コード生成前に凍結する。重要要件ごとのトレーサビリティを持たせ、欠落があれば変換を開始しない。

## 9. コード生成・実行契約（F06・F12）

### 9.1 成果物形式

```text
example-skill-scriptfy/
  SKILL.md
  scripts/run.py
  input.schema.json
  output.schema.json
  scriptfy.manifest.json
  requirements.lock        # 外部依存がある場合
  references/              # 必要な判断ルールのみ
  LICENSE / NOTICE         # 該当時
```

元のSkillに上書きせず、`<name>-scriptfy` を基本名とする。文字数・予約名・競合を検査し、安全な別名を提示。既存の無関係な同名フォルダを上書きしない。元のSkillに既に設定された制限・手順・トリガー条件を緩めない。外部出所の派生物には出所と必要な通知を保持する。

### 9.2 ランタイム契約

入力はファイルまたはJSON、出力は小さなJSONサマリーと許可された成果物。スクリプトは出力全体をモデルに貼り付けない。詳細ログ・大量データは出力ディレクトリに保存し、必要時だけ参照する。標準出力の既定上限16 KiB、標準エラーは秘匿処理後に制限、1回の制限時間60秒を初期目安とし、用途別に明示設定する。リソース上限超過は成功扱いにしない。書き込みは隔離領域内に限定し、外部反映は別操作とする。

```json
{
  "schema_version": 1,
  "status": "ok",
  "summary": "Processed 20 rows",
  "artifacts": ["out/report.csv"],
  "warnings": [],
  "needs_ai": false
}
```

`needs_ai=true` の場合は事前に定義された判断入力と候補を返す。AIの回答は構造化データとして再検証する。任意のシェル文字列やコードをAIの出力から直接実行しない。エラー時に元Skillへ黙ってフォールバックしない。元Skillが副作用を持つ場合の二重実行を防ぐため、フォールバックは明示承認と実行状態確認を必須とする。

完全型はAIを起動せずにCLIで動作可能とする。Claude Codeから起動した場合は指示読み込みや呼出し自体のトークンが発生し得る。

## 10. セキュリティ・隔離（F07）

### 10.1 脅威と対策

| 脅威 | 設計対策 |
|---|---|
| 外部Skill内のプロンプトインジェクション | 内容は信頼しないデータ。自動呼び出し・動的展開なし、権限分離 |
| パストラバーサル・symlink・TOCTOU | 許可ルート、正規化、リンク拒否、使用直前の再検証 |
| 任意コマンド・引数インジェクション | 引数配列、型・許可値検証、shell=True禁止 |
| 生成コードの秘密情報アクセス | ホストのHOME・認証情報・SSH・ブラウザプロファイル非共有 |
| ネットワーク流出 | 既定ネットワーク遮断。必要時は限定された通信先・テスト環境 |
| 依存改ざん | 固定バージョン・ハッシュ、信頼できる供給元、脆弱性検査 |
| 破壊的操作 | テストデータ、読み取り専用原本、実環境への反映禁止または個別承認 |
| 無限ループ・大量出力 | タイムアウト、CPU・メモリ・PID・出力・ディスク上限、プロセス停止 |
| 承認の再利用・改ざん | 対象ハッシュ・操作・期限・状態照合、失効、監査ログ |
| CI経由の攻撃 | 最小権限、信頼されたコミット、未信頼PRと秘密情報の分離 |

### 10.2 実行隔離

生成物をホスト上の通常のPython環境で直ちに実行しない。初期参照ランナーは非root、read-only rootfs、cap-drop、no-new-privileges、ネットワークなし、限定マウント、CPU/メモリ/PID/時間上限のコンテナ。Dockerソケットやホストホームを渡さない。入力は読み取り専用、出力は専用の一時領域のみ。隔離が成立しなければ `BLOCKED`。単なる静的検査やClaude Codeの承認だけで安全とはみなさない。高リスクの外部コードはこの環境でも実行対象外とできる。

Playwrightのテストは隔離ネットワーク内のローカルfixtureのみで開始する。実サイト対応時はユーザー許可、規約、許可ドメイン・リダイレクト先、アクセス頻度、ダウンロード先を制約する。ログイン状態やCookieを自動コピーしない。投稿・購入・認証情報入力・CAPTCHA回避は初期対応外。

## 11. 検証・合否判定（F08）

### 11.1 検証レベル

| 層 | 検証内容 |
|---|---|
| 静的 | 構文、lint、型・Schema、依存、危険な呼び出し、機密情報、ライセンス |
| 単体 | 正常入力、境界、欠損、不正型、例外、結果の決定性 |
| 結合 | CLI → ランナー → JSON → 成果物、失敗時の停止、承認の失効 |
| 回帰 | 凍結済みの期待結果と元Skillの同等性 |
| 安全性 | ルート外書き込み、ネットワーク、秘密情報、過大出力、タイムアウト |
| E2E | Claudeでの起動、別名Skill、適用、原本保持、復元 |

ベースラインは、承認されたテスト環境で元Skillを実行して取得する。外部副作用がある元Skillは模擬対象を利用するか実行を保留。元Skillの一度の出力を唯一の正解とせず、利用者が承認した期待仕様・参照データを優先する。正常、異常、境界を含め最低5ケースを初期基準とする。生成に使用しなかった独立ケースを最低2件含め、重要要件は全てカバーする。

A型は正規化した構造データの一致、数値許容誤差、順序、ファイルハッシュなど事前定義の条件で比較。日時やランダム値を固定/正規化する理由を明記する。B型は決定的部分の完全一致に加え、AI判断の評価ルーブリック（必須条件、正確性、出力適合性、安全性）を凍結し、複数回実行と人間の確認を行う。主観的判断を単一LLMの評価だけで合格にしない。

### 11.2 適用ゲート

- 重要要件のテスト100%合格、定義済み受入・回帰ケース100%合格。
- 未解決のCritical/Highセキュリティ課題ゼロ、承認・権利・隔離チェック全合格。
- 元のSkill構成ハッシュが不変、候補のハッシュが検証済み値と一致。
- B型は重要判断の劣化なし、事前定義の品質評価基準を満たすこと。
- Benchmarkが取得できなければ `PERFORMANCE_UNVERIFIED`。初期の通常適用は不可とし、検証環境で候補を保留する。
- 検証用に作った評価ロジックが実行後に書き換えられていないこと。

1回目の不合格は理由を分類して修正。自動再試行は既定2回まで、以降は利用者へ報告して停止する。テストの削除・閾値の事後緩和を合格の手段としない。

## 12. ベンチマーク（F09）

比較条件: 同じモデル・バージョン・入力・期待仕様・実行環境・権限・可能な限り同じキャッシュ条件。元版と最適化版を別の新規セッションで実行し、順序を交互にする。最低各3回、公開時の代表例は各5回以上を目安にする。失敗試行も集計対象に含める。

| 指標 | 定義 |
|---|---|
| input / output tokens | 実行中のモデル使用量を分けて取得 |
| cache read / creation | 利用可能な場合は別列で保持 |
| total processed tokens | 提供元のフィールド定義を確認して重複せず合算 |
| peak context | 実測可能な場合のみ。測れない場合はN/A |
| duration | 起動から成果物完成までの壁時計時間（cold/warmを区別） |
| tool calls | 取得可能な場合に回数を比較 |
| quality / pass rate | 凍結済みのケース・評価基準による成功率 |
| optimization tokens | 分析・生成・修正・比較検証に要した一時コスト |
| run cost | API費用・実行基盤費用など取得可能な範囲 |

Claude Codeのprint mode JSON/stream JSON等を計測アダプター候補とし、実機でフィールドと意味を確認する。トランスクリプトの全件読取りや独自API認証を必須にしない。欠損はnull/N/A、推計はestimatedと区別し、0に置換しない。コンテキスト削減と合計トークン削減は別指標。

削減率 = (Before - After) / Before × 100。Before=0ならN/A。損益分岐実行回数 = ceil(最適化コスト / 1回の削減量)。削減量が0以下なら回収不可。異なるモデルの単価差やキャッシュを含む金額回収は別計算とする。初期の通常適用基準案は品質を満たし、中央値でトークン30%以上削減、または取得できたトークンが非悪化かつ実行時間20%以上短縮。閾値は実装前に承認し、結果を見て変更する場合は新規計画として再検証。削減効果が不足した候補は適用せず保留する。

## 13. 適用・更新・復元（F10・F11・F14）

適用時に差分、派生名、対象ルート、必要権限、テスト結果、計測値、復元方法を提示する。ユーザーの明示承認後、同一ファイルシステム内のステージングから可能な範囲でアトミックに切り替える。ロックとジャーナルを用い、失敗時は中断状態を記録する。元Skillのディレクトリには書き込まない。別名Skillを適用後、Claude Codeでユーザーが新Skillを選び、実機で呼び出しを確認する。

復元対象はScriptfyが生成・管理する派生物に限る。初回適用なら撤去、更新なら前の検証済み世代へ戻す。元Skillは常時残る。利用者が派生物を手編集していた場合は差分と退避先を提示し、承認なしで削除しない。外部システムで発生済みの副作用まで元に戻せるとは保証しない。

起動時・適用時・更新時に元Skillと候補のハッシュを確認。変更があれば `STALE` として再分析・再承認・再検証を要求する。元Skillの更新や削除、派生Skillの手編集を黙って反映しない。ローカルに元Skillがない単体CLI配布では固定版のmanifestを使用し、元の更新が自動検出できないことを表示する。

## 14. 外部自動実行（F13）

### 14.1 適格条件

初期対応は自作・Type A・安全性/品質/効果合格・非対話・固定入力契約・外部秘密情報不要・原則読み取りまたは専用出力への書き込みのみ。GitHub Actionsとcronは「設定案を生成」するところから開始し、登録・push・公開は行わない。ユーザーが定期実行の頻度、対象コミット、実行先、出力、停止方法を承認して有効化する。

### 14.2 GitHub Actions

- 先に `workflow_dispatch` で実行確認し、成功後に `schedule` を追加する。時刻のタイムゾーン・遅延の可能性を明記。
- `.github/workflows/scriptfy-<id>.yml` を出力候補とする。既存ファイルを上書きしない。
- `permissions: contents: read` を基本に、必要権限のみ明記。依存ロックまたは検証済みフルコミットSHAを採用。
- 実行時間、concurrency、リトライ上限、成果物保持期間、ログ秘匿を設定。未信頼PRのコードに秘密情報を渡さない。
- ユーザー由来の文字列を `run` に直接展開せず、構造化入力を検証する。実行コードと入力を固定し、認証情報を含めない。
- hosted runnerから到達できないローカル/社内機器は初期対象外。self-hosted runnerは信頼境界の追加設計が必要。

cronも同じ適格条件を使用し、絶対パス、環境変数、タイムゾーン、ロック、ログ、終了コード、削除方法を提示する。GitHub Actionsやcronで起動するA型にClaudeのトークンは不要だが、計算資源やサービス費用は発生し得る。B型の自動化は認証、利用条件、費用上限、失敗時対応を設計した後に検討する。

## 15. インターフェース設計

Claude CodeのSkill名は `scriptfy`。`disable-model-invocation: true` を初期設定とし、ユーザー起動を基本にする。過度に広いallowed-toolsの事前許可を行わない。`/scriptfy inventory` 等はSkillに渡す引数として解釈し、各サブコマンドを別のClaude標準コマンドとして登録するものではない。自由文はモデルが解釈し、実行前に型付きCLI引数へ変換する。

| Skill引数 / CLIサブコマンド | 役割 | 承認 |
|---|---|---|
| inventory / status | 棚卸し・状況表示 | 読み取り対象ルートの指定 |
| analyze [ID] | 技術評価・分類 | 非自作の詳細分析時 |
| plan ID | 処理契約と変換計画 | 計画凍結時 |
| convert ID | ステージングに候補を生成 | 変換前 |
| validate ID | 静的・隔離テスト | 動的実行前 |
| benchmark ID | 元/候補の比較 | モデル費用・元Skill実行前 |
| deploy ID | 別名派生Skillを適用 | 必須 |
| run ID --input FILE | 適用済み候補を実行 | 事前計画・対象のポリシー |
| schedule ID --target actions/cron | 設定案を作成 | 設定出力と有効化を分離 |
| rollback ID | 派生物を復元・撤去 | 必須 |
| report ID | レポート表示 | なし（既存の許可済みデータ） |

CLIは `scriptfy inventory --project-root <path> --format json` など。`analyze`/`convert`の意味理解・生成はClaude側が担当し、CLIは構造化分析/候補を受け入れて検証する。CLI単体でAIを暗黙起動しない。未実装コマンドは明示的な `NOT_IMPLEMENTED` で停止する。

終了コード案: 0 成功、2 入力エラー、3 承認・権限・権利不足、4 検証不合格、5 環境不足、6 ハッシュ変更・競合、7 実行失敗、8 未対応。機械可読出力はstdout、ログはstderr。バッチ時はSkill単位の結果と走査の完全性を返す。

## 16. 状態管理・データ設計

```text
DISCOVERED -> ORIGIN_REVIEW -> ANALYZED -> PLANNED -> STAGED
 -> STATIC_PASSED -> VALIDATED -> BENCHMARKED -> READY -> DEPLOYED
 -> SCHEDULE_DRAFT -> SCHEDULE_CONFIRMED (利用者が別途有効化確認)
```

どの状態からでも条件に応じて `BLOCKED` / `FAILED` / `STALE` / `SKIPPED` へ移行。`C` は `SKIPPED`、`D` は `BLOCKED`。`ROLLED_BACK` は管理対象派生物の復元完了。状態はCLIの検証結果からのみ更新し、利用者やAIがJSONを書き換えた場合は再検証を要求する。SCHEDULE_CONFIRMEDはGitHubなどへの設定適用を利用者が確認した記録であり、外部の継続稼働を保証しない。

| レコード | 主な項目 |
|---|---|
| inventory | schema_version, scan_id, roots, coverage, skills[], warnings[] |
| provenance | skill_id, source_hash, origin, evidence[], rights, review_status |
| approval | approval_id, operation, binding_hashes, scope, actor, decision, expires_at |
| analysis | skill_id, technical_type, eligibility, tasks[], score_range, blockers[] |
| plan | source_hash, plan_hash, contracts, tests, risk, permissions, acceptance_rules |
| manifest | source_id/hash, plan_hash, candidate_hash, generated_name, dependencies, provenance, runtime |
| validation | test_case_id, expected, observed, pass, evidence_hash, environment, security_findings |
| benchmark | comparison_id, runs[], model, cache_policy, metrics, quality, status |
| deployment | generation, target, previous_generation, artifact_hash, timestamp, journal_state |

保存先既定 `~/.local/state/scriptfy/`（環境設定で変更可。実機で対応確認）。パスのルートIDを用いレポートで絶対パスを不用意に開示しない。作業・履歴はリポジトリ外、Git管理外。ディレクトリ0700、ファイル0600を基本にする。生データ・認証情報は保存しない。診断ログは既定30日、成功・失敗の検証要約・承認・適用台帳は派生物の管理期間中保持。原本の複製は必要時だけ保護された領域に置き、ユーザーが削除できる。監査履歴は秘密情報を伏せる。ファイル書き込みは原子的置換とロックで保護。ローカルの同一ユーザーによる改ざんに対する完全な耐性は保証しない。

## 17. リポジトリ構成

```text
scriptfy/
  README.md
  README.ja.md
  LICENSE
  SECURITY.md
  CONTRIBUTING.md
  CHANGELOG.md
  CLAUDE.md
  pyproject.toml
  skill/scriptfy/
    SKILL.md
    references/
  src/scriptfy/
    cli.py
    inventory.py
    provenance.py
    policy.py
    models.py
    analysis.py
    planning.py
    staging.py
    security.py
    validation.py
    benchmark.py
    deployment.py
    runtime.py
    scheduling.py
    reporting.py
  schemas/
  templates/
  examples/                    # 全て自作の合成サンプル
  tests/{unit,integration,e2e,security,fixtures}/
  benchmarks/
  docs/
    01_Scriptfy_設計書.md
    02_Scriptfy_実装計画書.md
    development-status.md
    decisions/
    evidence/
  .github/workflows/
```

Skill配布物は `skill/scriptfy/`。CLIパッケージとSkillを分けてバージョン互換性を検査する。初期はローカルのvenv＋明示コピーによる導入を検証。将来プラグイン配布を追加する場合もSkill単体導入を維持する。上記は完成時の構成であり、各工程で必要なファイルだけ追加する。

## 18. 非機能要件・受入基準

| ID | 要件 | 初期の基準案 |
|---|---|---|
| N01 | 安全な既定動作 | inventory/analyzeで対象原本変更ゼロ、対象コード実行ゼロ |
| N02 | 検証品質 | 全受入・回帰ケース合格、Critical/High未解決ゼロ |
| N03 | 再現性 | 同じfixtureで時刻等を除いた結果が一致、依存固定 |
| N04 | 棚卸し性能 | 合成100 Skill・各10 KiB程度で5秒以内を目標。実測環境明記 |
| N05 | コンテキスト | stdout上限16 KiB、詳細は必要時だけ読み込む |
| N06 | 保守性 | 重要ポリシー・状態遷移の分岐網羅、コア全体branch coverage 80%以上を目標 |
| N07 | 互換性 | macOS/Linuxと選定Python・Claude Code版で確認、未確認は明記 |
| N08 | プライバシー | 独自遠隔テレメトリなし、資格情報や生会話ログを既定で収集しない |
| N09 | OSS品質 | 新規環境で導入、例題実行、撤去を再現できる |
| N10 | 可観測性 | エラー理由・停止条件・実測/推定/N/Aの区別が明確 |

性能値は製品の実測結果ではなく、実装前に承認する暫定受入目標。

## 19. OSS公開方針

英語READMEを主、README.ja.mdを併設する。Before/Afterの計測は測定条件・生の要約値・品質基準・実行手順を添え、架空の削減率は実績にしない。比較対象を不利な条件に設定しない。LICENSE、NOTICE、依存ライセンス、SECURITY.md、脆弱性報告先、変更履歴、サポート範囲を整える。サンプルは合成データと自作Skillsのみ。ユーザーのSkills、会話、個人パス、秘密情報を公開しない。リポジトリ名・パッケージ名・名称の競合や商標は公開前に調査する。GitHubへのpush・公開・パッケージ配布は所有者の明示承認が必要。

## 20. 参照仕様・未決事項

2026-12-14に確認した公式資料。実装時に対象バージョンを固定し再確認する。

- Claude Code Skills: https://code.claude.com/docs/en/skills （探索場所、同期、引数、手動起動、コンテキスト）
- Agent Skills仕様: https://agentskills.io/specification （ディレクトリ構成、frontmatter）
- Claude Code CLI: https://code.claude.com/docs/en/cli-reference （print mode、構造化出力）
- Claude Code sandboxing: https://code.claude.com/docs/en/sandboxing （隔離の制約）
- GitHub Actions secure use: https://docs.github.com/en/actions/reference/security/secure-use （権限、依存固定、CI安全性）
- GitHub Actions events: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows （手動・スケジュール実行）

未決事項: Claude Codeの実機版と対応OS、同期/プラグイン一覧取得の具体方式、トークン計測フィールド、Docker利用可否、最終ライセンス、公開名、外部Skillの個別許諾、計測・性能閾値の最終承認。いずれも実装済みとは扱わず、実装計画で検証・決定する。
