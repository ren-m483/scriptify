# 手順: Scriptfy の棚卸しと Claude Code の Skill 一覧の照合（STEP 01-03）

Claude Code が実際に読み込んだ Skill の一覧と、Scriptfy の棚卸しの結果を突き合わせる。Claude Code の版が変わったとき、同期やプラグインの構造が変わっていないかを確かめるのに使う。

## 前提と注意

- **利用者の許可を得てから行う。** 利用者の実際の `~/.claude/skills` を読み（読み取り専用）、Claude Code を1回起動する（モデルを1回呼ぶので、わずかな費用がかかる。2.1.333 の実績は 1 ターン約 0.01 USD）。
- 結果は一時領域に置き、リポジトリに入れない。セッション ID、パス、同期のバケット ID が含まれるため。証拠には件数と、公開されている名前（公式の同期 Skill、プラグイン）だけを書く。
- Claude Code の `/skills` は対話画面専用のため、代わりに `-p` の `--output-format stream-json --verbose` の `system/init` イベントの `skills` を使う（STEP 00-01 で 2.1.333 について確認。公式資料には書かれていない）。
- Scriptfy は Claude Code を起動しない。手順 1 は利用者（または利用者の許可を得た開発者）が実行する。

## 手順

`<work>` は、リポジトリと iCloud の外の、空の作業フォルダ（例: セッションの一時領域）。

Claude Code は起動のたびに `~/.claude/skills/synced/` を同期で書き換える（2026-12-15 に実機で確認。`docs/evidence/STEP-01-03/realcheck.md`）。そのため、**Claude Code を起動してから棚卸しする。**

1. **Claude Code の一覧を取る**（`<work>` で実行し、project の Skill を混ぜない）:
   ```bash
   cd <work> && claude -p "Reply with the single word OK." --model haiku --max-turns 1 \
     --no-session-persistence --output-format stream-json --verbose > <work>/events.jsonl
   ```
2. **棚卸しの前の状態を記録する**（`~/.claude/skills` のファイルの一覧・サイズ・更新時刻・SHA-256）。
3. **棚卸し**（読み取り専用。プラグインは指定しない限り読まない）:
   ```bash
   scriptfy inventory --personal-root ~/.claude/skills --format json --output <work>/inventory.json
   ```
   標準出力の要約の `roots` と `coverage.scopes_not_checked` を確かめる。
4. **照合する**:
   ```bash
   python -m scriptfy.crosscheck --report <work>/inventory.json --events <work>/events.jsonl
   ```
5. **棚卸しの後の状態を記録し、手順 2 と同じことを確かめる。**（Claude Code の同期による変化と、Scriptfy による変化を分けるため、手順 1 の前後ではなく、手順 3 の前後を比べる）

## 結果の読み方

| 項目 | 意味 | 期待 |
|---|---|---|
| `matched` | 両方にある名前 | personal と同期の Skill のうち、`status: ok` で名前が分かるものすべて |
| `only_in_claude_code` の `plugin_not_named` | 指定していないプラグインの Skill | 正常（`--plugin-root` で指定していない） |
| `only_in_claude_code` の `not_in_named_roots` | 組み込み（bundled）、enterprise、MCP、名前の付け方が違うものなど | 1件ずつ出所を確かめる。personal・同期の Skill がここに出たら、Scriptfy の認識の誤り |
| `only_in_scriptfy` | Scriptfy は見つけたが Claude Code の一覧にない | 0 件が期待。出たら、Claude Code が読み込まない理由（frontmatter、予約名など）を調べる |
| `not_comparable` | `status` が `ok` でない、名前が分からない、競合で別の名前になる | 件数と理由を記録する |
