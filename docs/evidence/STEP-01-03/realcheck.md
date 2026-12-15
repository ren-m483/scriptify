# 実機での照合（STEP 01-03、AT-0103-13）

- **実施日:** 2026-12-15
- **許可:** ユーザーが「実行する」を選択（`~/.claude/skills` の読み取り専用の棚卸し、Claude Code の1回の起動、照合）
- **手順:** `docs/procedures/skills-crosscheck.md` のとおり。作業フォルダはセッションの一時領域（リポジトリと iCloud の外、Git の外）
- **生の出力:** セッション ID、パス、同期のバケット ID を含むため、リポジトリには置かず一時領域に残した。以下は件数と、公開されている名前だけ
- **Claude Code:** 2.1.333（`~/.local/bin/claude`、init イベントの `claude_code_version`）

## 1. 実施したこと

| # | 操作 | 結果 |
|---|---|---|
| 1 | `~/.claude/skills` の状態を記録（全項目の種類・サイズ・更新時刻・権限・ファイルの SHA-256） | 425 項目 |
| 2 | `scriptfy inventory --personal-root ~/.claude/skills --format json --output <work>/inventory.json` | 終了コード 0。要約 1,242 バイト、全体 29,541 バイト（16 KiB を超えるため、ファイル保存が必要だった） |
| 3 | 状態を再び記録 | 425 項目、**手順 1 と完全に一致** |
| 4 | `claude -p "Reply with the single word OK." --model haiku --max-turns 1 --no-session-persistence --output-format stream-json --verbose`（作業フォルダで実行） | 終了コード 0。1 ターン、`total_cost_usd` 0.0096（推定値）。init イベントの `skills` は 66 件 |
| 5 | 状態を再び記録 | **673 項目に増えた（Claude Code が起動時に同期した。下記 §3）** |
| 6 | 2回目の棚卸し（同じコマンド）と、その前後の状態の記録 | 終了コード 0。全体 37,781 バイト。前後の 673 項目は**完全に一致**。手順 5 とも一致 |
| 7 | `python -m scriptfy.crosscheck` で、2つの棚卸しそれぞれと手順 4 の一覧を照合 | 下記 §2 |

**Scriptfy による変更: なし**（2回の棚卸しとも、前後の状態が完全に一致）。

## 2. 照合の結果

| 項目 | 1回目の棚卸し（同期の前） | 2回目の棚卸し（同期の後） |
|---|---|---|
| ルート | personal（scanned、1件）、synced（scanned、13件、manifest ok） | personal（1件）、synced（15件、manifest ok） |
| `coverage.status` | complete（未走査 0、除外 2: `.trash`・`.staging`） | complete（同じ） |
| frontmatter・警告 | すべて `valid`、警告なし | すべて `valid`、警告なし |
| `evidence` | 同期の 13 件すべてに manifest の `source`（`anthropic`、`anthropic-example`） | 15 件すべて |
| 競合 | なし | なし |
| **一致（matched）** | **14 / 14** | **16 / 16** |
| Scriptfy にだけある | 0 | 0 |
| 比べられない | 0 | 0 |
| Claude Code にだけある: 指定していないプラグイン（`plugin_not_named`） | 26 | 26 |
| Claude Code にだけある: 指定したルートの外（`not_in_named_roots`） | 26 | 24 |

1回目の `not_in_named_roots` のうち2件は `anthropic-skills:android-widget-builder` と `anthropic-skills:iphone-widget-builder`。Claude Code が起動時の同期で追加した Skill で、2回目の棚卸しでは Scriptfy も見つけて一致した。

2回目の `not_in_named_roots` の 24 件は、すべて接頭辞のない名前（`artifact-capabilities`、`artifact-diagramming`、`batch`、`claude-api`、`claude-approvals`、`code-review`、`dataviz`、`debug`、`deep-research`、`design`、`design-sync`、`doctor`、`fewer-permission-prompts`、`loop`、`plugin-authoring`、`run`、`run-skill-generator`、`schedule`、`simplify`、`slides`、`update-config`、`verify`、`whiteboard`、`workflow-authoring`）。personal・同期のフォルダにはないので、組み込み（bundled）などと推定する。**出所は確かめていない [未確認]**（00-01 で出所不明とした `deep-research` も同じ）。

## 3. 分かったこと（設計への影響）

1. **Claude Code は起動のたびに `~/.claude/skills/synced/` を書き換える。** 今回は既存のバケットの中に 248 項目が増え、4 項目（バケットのフォルダ、`.last-complete-round`、`.staging`、1ファイル）が変わった。棚卸しと Claude Code の一覧を比べるときは、Claude Code を起動した**後**に棚卸しする必要がある（手順書を直す。§4）。また、ベンチマーク（STEP 04-02）などで Claude Code を起動すると、同期 Skill の構成ハッシュが変わりうる。「原本が変わっていない」の確認は、同期 Skill を対象から外すか、Claude Code の同期による変化として分けて記録する必要がある。
2. **実際の personal ルートの出力は 16 KiB を大きく超える**（15 件の同期 Skill で 37,781 バイト）。`--output` を前倒しした判断は必要だった。
3. 同期の `<bucket>/` の階層・manifest・`.staging` の構造は、2.1.333 で STEP 00-01 のときと変わっていない。

## 4. 手順書への反映

- 手順の順序を「Claude Code を起動 → 棚卸し」に変えた（同期による差を避けるため）。`docs/procedures/skills-crosscheck.md` を参照。
