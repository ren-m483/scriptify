# 実機での Skill 一覧の照合（STEP 00-01 承認後の追加検証）

- **実施日:** 2026-12-14
- **依頼:** ユーザーの「実機検証してもらえる？」による。
- **方法:** `/skills` は対話画面専用のコマンドなので、代わりに実機の Claude Code を最小のヘッドレス実行で起動した。起動時に出力される `system/init` イベントの `skills` / `slash_commands` / `plugins` で照合した。
  ```
  ~/.local/bin/claude -p "Reply with the single word OK." --model haiku --max-turns 1 \
    --no-session-persistence --output-format stream-json --verbose
  ```
  cwd は `~/Documents/Scriptfy`。終了コード 0。
- **費用:** `total_cost_usd` は 0.0099798（推定値）。1ターン、`duration_ms` 19277。
- **生の出力:** セッションIDやパスを含むので、リポジトリには保存していない。セッションの一時領域に保存した。以下は要約。

## 1. 結果

| 項目 | 実測 |
|---|---|
| Claude Code | 2.1.333（init の `claude_code_version`） |
| `skills` | **64件** |
| `slash_commands` | 108件（Skill、プラグインのコマンド、組み込みコマンド、MCP のプロンプトを含む） |
| `plugins` | 14件（ユーザー導入 1、同期 8、組み込み 5。組み込みのうち `cc-plugin-telemetry` / `cc-plugin-privacy` / `cc-plugin-verbs` は、`claude plugin list` の表示には出てこない） |

スコープ別の内訳（`skills` の64件）:

| 区分 | 件数 | 名前の形 | ADR 0001 との照合 |
|---|---|---|---|
| personal | 1 | `ponytail-review` | 一致 |
| 同期（claude.ai） | 13 | `anthropic-skills:<name>` | 一致（公式の「`/anthropic-skills:<name>`」と同じ） |
| プラグイン（同期とユーザー導入） | 28 | `<plugin>:<skill>` | 一致。旧版の `scriptify:*` 6件を含む |
| 組み込み（bundled）など | 21 | 接頭辞なし（`design`, `verify`, `doctor`, `loop`, `schedule`, `claude-api` など） | ADR では「一覧の取得方法は未確認」としていた。**init イベントで取得できると確認** |
| 出所不明 | 1 | `deep-research`（接頭辞なし） | personal にも project にもない。同期の `anthropic-skills:deep-research` とは別に、接頭辞なしで1件ある。**出所は未確認** |

## 2. ADR 0001 の未確認事項への影響

| ADR §7 | 結果 |
|---|---|
| 1. 実機の `/skills` の一覧 | **確認済み**（init の `skills` を使った代替手段。対話画面の `/skills` の表示そのものは見ていない） |
| 4. `--output-format json` の結果のフィールド | **2.1.333 で確認済み**。`result` イベントに `usage.input_tokens` / `output_tokens` / `cache_creation_input_tokens` / `cache_read_input_tokens`、`duration_ms`、`duration_api_ms`、`num_turns`、`total_cost_usd` がある。`modelUsage.<model>` には `inputTokens` / `outputTokens` / `cacheReadInputTokens` / `cacheCreationInputTokens` / `costUSD` / `contextWindow` がある。**公式には書かれていないので、版が変われば変わり得る**。STEP 04-02 で改めて固定する |
| 6.（要約のみ）`/skill-doctor` | **組み込みコマンドとして存在することを確認**（`slash_commands` に `skill-doctor`） |

## 3. 設計に効く知見

- 何もしない1ターンだけで `cacheCreationInputTokens` が **49,888** になった。Skill やプラグインの説明文などを含む、セッション起動時の固定の負担。ベンチマーク（設計 §12）では、この固定分を元の Skill と最適化版の両方で同じ条件にそろえる必要がある。
- 起動時に SessionStart フックが2件動いた（`hook_started`）。フックが計測の条件を乱す要因になる。
- `ralph-loop:*` と `claude-md-management:revise-claude-md` は `slash_commands` にだけあり、`skills` にはない（プラグインの `commands/`）。棚卸しで「Skill」と「command」を区別できる。
- init イベントで、Claude Code が実際に認識している一覧を取得できる。STEP 01-03 の「`/skills` と照合する手順」は、この方法を基本にできる。ただしモデルを1回呼ぶので、毎回わずかな費用がかかる。
