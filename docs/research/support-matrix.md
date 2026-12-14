# 対応・未対応表（STEP 00-01 時点の提案）

**状態:** 提案（ユーザー承認待ち）。「対応予定」は計画であり、実装済みでも検証済みでもない。
記号: ◎ 対応予定（実機の前提を確認済み） / ○ 対応予定（前提の一部が未確認） / △ 認識と表示のみ / × 対象外 / ? 未確認

## 1. 環境

| 項目 | v0.1 | v0.2 | 根拠・条件 |
|---|---|---|---|
| macOS 26.x / x86_64 | ◎ | ○ | 実機。v0.2 は Docker の扱いの決定次第 |
| macOS / arm64 | ? | ? | 実機がない |
| Linux | ? | ? | 実機がない。Docker の Linux コンテナは隔離用で、ホストの検証にはならない |
| Windows / WSL2 | × | × | 設計で後続の対象 |
| Python 3.12 | ◎ | ◎ | 3.12.13 が導入済み。**唯一の検証対象（決定 D-3）** |
| Python 3.13 以降 | × | × | 未検証として表示（D-3） |
| Python 3.11 | × | × | 導入しない（D-3） |
| Claude Code 2.1.333（ネイティブ版） | ◎ | ○ | 実機 |
| Claude Code 2.1.156（npm 版） | × | × | 未検証として表示 |
| Docker Desktop 3.3.3 / Engine 20.10.6 | — | ? | 起動しての確認はしていない。更新するかは承認待ち |

## 2. Skill のスコープ

| スコープ | v0.1 棚卸し | v0.1 分析 | v0.2 変換 | 書き込み |
|---|---|---|---|---|
| 明示ルート / fixture | ◎ | ◎ | ◎（自作・低リスクのみ） | テスト用ルートだけ |
| personal | ◎ | ◎（自作のみ） | ○（04-05 で承認された1件） | 承認された派生物だけ |
| project | ◎ | ◎（自作のみ） | ○（テスト用プロジェクト） | テスト用だけ |
| synced（`synced/<bucket>/`） | △ 読み取り専用で認識。manifest の `source` を出所の根拠に使う | △ 出所の確認後、利用者の承認を得た分析だけ | × | 禁止 |
| plugin | △ `claude plugin list` の結果、または指定されたルートのメタデータ | × | × | 禁止 |
| enterprise | △ 存在するときだけ | × | × | 禁止 |
| bundled / MCP | △ 一覧を照合できるときだけ | × | × | 禁止 |
| `.claude/commands/` | △ 対象外として記録 | × | × | 禁止 |
| nested / `--add-dir` | ○ 利用者が指定したルートとしてだけ扱う | ○ | × | 禁止 |

## 3. 機能（設計の F01〜F15）

| ID | v0.1 | v0.2 | 補足 |
|---|---|---|---|
| F01 Inventory | ◎ | ◎ | 壊れたYAMLは「警告付きで存在」と表示（Claude Code はフィールドなしで読み込むため） |
| F02 Provenance | ◎ | ◎ | 根拠: Git remote、LICENSE、synced manifest の `source`、plugin `.meta.json` の `marketplace_kind`、利用者の申告 |
| F03 Policy | ◎ | ◎ | |
| F04 Analyze | ◎ | ◎ | |
| F05 Plan | × | ◎ | |
| F06 Convert | × | ◎ | Python のみ |
| F07 Security | 静的な読み取り安全性 | ○ | 隔離は Docker の扱い次第 |
| F08 Validate | × | ○ | |
| F09 Benchmark | × | ○ | usage のフィールドは公式に書かれていない。実測で確認する |
| F10 Deploy | × | ○ | テスト用ルートを優先 |
| F11 Rollback | × | ○ | |
| F12 Run | × | ○ | |
| F13 Schedule | × | × | v0.5 |
| F14 Drift | × | ○ | |
| F15 Report | ○（日本語） | ○（日本語・英語） | |

## 4. Claude Code の機能で前提にするもの・しないもの

| 機能 | 扱い | 根拠 |
|---|---|---|
| `/scriptfy <subcommand>` を引数として渡す | 前提にする | [公式] `$ARGUMENTS` |
| `disable-model-invocation: true` | 前提にする | [公式] |
| `` !`command` `` による動的な注入 | **使わない** | `disableSkillShellExecution` で動かなくなる。安全性の確認対象も増える |
| `allowed-tools` での事前許可 | 最小限にする | 設計 §15 |
| `claude -p "/skill"` での E2E | ○ | [公式] 先頭の1件だけが読み込まれる |
| `--bare` | 前提にしない | API キーが前提 |
| Claude Code のサンドボックスを隔離として使う | **使わない** | [公式]「security boundary ではない」 |
| `claude plugin details` / `eval` | 計測の補助候補 | [実機 --help]。採用は 04-02 で判断 |
