# Changelog

新しい順。日付・版・変更点。

## 0.5.0 — 2026-12-10

### 追加
- npx で入れられるようにした（package.json と cli/scriptify-skills.mjs。Node.js の標準機能だけで動く）
  - `install`：Claude Code（~/.claude/skills）と Codex（~/.agents/skills）に入れる。`--target`・`--project`・`--skills`・`--dry-run`
  - `list`・`uninstall`（`--yes` を付けたときだけ、scriptify が入れたフォルダだけを消す）
  - `zip`：Claude のアプリにアップロードできる zip をスキルごとに作る
  - 同じ名前の別のスキルは上書きしない（`--force` で上書き）。入れたスキルには LICENSE と目印のファイルを付ける
- README：インストールの方法を「zip」「npx」「組織に配る」を中心に書き直した（プラグインはその他の方法として残した）

### 変更
- 行動テストの採点：zip や npx で入れた場合（スキル名に「scriptify:」が付かない）も、scriptify のスキルとして判定する
- bump-version.py：package.json の版もそろえる

## 0.4.0 — 2026-12-10

### 追加
- adopting-third-party-skills：他の人のスキルを、ライセンスを確かめてから別名の自分用の版にする（fork_skill.py）。出どころの記録（UPSTREAM.json・ATTRIBUTION.md）と、元のスキルの変化を確かめる check_upstream.py
- finding-repeated-requests：会話の記録から、言い回しが似た依頼を数えて、スキルにする候補を出す（find_repeated_requests.py。了承を得てから、利用者の依頼の文だけを読む。--redact で伏せ字）
- 棚卸し：持ち主（自作・Anthropic・作者名・不明）と書き換えの可否の列。自分の作者名は `~/.config/scriptify/config.json` の `my_names` か環境変数 `SCRIPTIFY_MY_NAMES`
- 棚卸し：スキルの種類（手順型・心構え型・参照型・混合）と、1回あたりの削減上限（式は judgement-criteria.md の3章）
- 棚卸し：`--compare` で前回の結果と比べる（増えた・なくなった・新しく High になったスキル）。SKILL.md に月1回の定期的な棚卸しの手順
- outline_skill.py：候補スキルの見出し・番号付きの手順・コマンドだけを出し、本文を全部読まずに工程を判定できるようにする
- 行動テスト（tests/skill-evals/）：Claude Code を scriptify あり・なしで動かして採点する。採点の仕組みは AI を呼ばないテストで確認
- 完成例（examples/git-workspace/）：superpowers の2つのスキルを、棚卸し → 設計 → 計画 → 実装まで通しで行った例。使用時に読む量 3,549 → 371 トークン
- 棚卸し報告の見本（references/example-audit-report.md）
- README.en.md（英語版）
- 各 SKILL.md に license と「最後に書くこと」（確かめていないこと・リスク）を追加。棚卸しのスキルに argument-hint（quick / standard / deep）
- measure_tokens.py：`--old` に複数のファイルを指定できる（複数のスキルを1つにまとめた場合）

### 変更
- 棚卸しの点数：コードの行数ではなく、コマンドの行数で数える（説明用のコード例で点数が上がらないように）。心構え型は大きく下げる
- 棚卸しの既定（standard）は、High と Medium の上位10件だけを表に載せる
- measure_tokens.py の差の表示を「32 減」「5 増」の形にした
- README を利用者向けに書き直した（できること・インストール・使い方・安全のための約束・よくある質問）。開発者向けの内容は CONTRIBUTING.md に移した
- 旧形式のコマンド（commands/）を削除した。Claude のアプリにマーケットプレイスから入れると、同じスキルが一覧に二重に並ぶため。Claude Code ではスキル名で呼び出せる
- scripts/build-plugin.py：Claude のアプリにアップロードできる scriptify.plugin を作る

## 0.3.2 — 2026-12-10

GitHub Actions（Ubuntu・Windows・macOS × Python 3.9・3.12 の6通り）で初めて全テストを実行し、見つかった問題を修正。6通りすべて成功。

### 修正
- PowerShell の部品：試し実行で前の工程の出力を読もうとして失敗していた。読む前に試し実行を終える
- PowerShell の部品・定期実行の登録・解除：エラー時の Write-Error が "Stop" の設定で例外になり、終了コードが 2 ではなく 1 になっていた。標準エラーへの書き込みに変更
- 各コマンド（scan_skills・scaffold_layers・check_conventions・measure_tokens・set-owner・bump-version）が、英語版Windows（cp1252）で日本語を表示しようとして止まっていた。表示できない文字は置き換えて続ける
- set-owner.py：GitHub のユーザー名（URL）と作者名を別々に指定できる（--author）

### CI
- リポジトリを Git の通常の形式（SHA-1）で作り直し、コード取得を GitHub 標準の actions/checkout に戻した（SHA-256 形式では actions/checkout が動かなかったため）
- ubuntu-latest（Ubuntu 26.04）に Python 3.9 がないため ubuntu-24.04 に固定
- Windows の確認手順のスクリプトを英数字だけで書く（BOM なしで保存されるため）

## 0.3.1 — 2026-12-09

### 修正
- 規約チェック（R8）が、確認の「逆」（`if not args.execute:` の中で削除する、`if args.no_execute:` など）を合格にしていた問題を修正。条件が素直に「--execute が付いている」ことを表すときだけガードとみなす。`or` を含む条件もガードにしない
- 正しいガードの誤検知を修正：PowerShell の `if ($Execute -and ...)`・`if (!$Execute) { exit }`、AppleScript の `is true`・`= true`・`and` 付き
- 複数行の description（YAML の `>`・`|`、字下げした続きの行、引用符つき）を読めず、常時読み込まれる量を少なく見積もっていた問題を修正（scan_skills.py・measure_tokens.py）

### 追加
- R8 のチェック対象に `os.rmdir`・`os.replace`・`shutil.move`・`.rmdir()`・`subprocess` での rm / del などを追加。規約に「チェックするのはこの一覧だけ」と明記

## 0.3.0 — 2026-12-09

### 修正
- 日本語Windowsで `run_all.py` が文字化けし、`UnicodeEncodeError` で止まる不具合を修正。Pythonの部品を UTF-8 モードで起動し、表示できない文字は置き換えて止まらないようにした。定期実行は `-X utf8` 付きで登録する
- テストの補助も子プロセスを UTF-8 で動かすようにし、CI の Windows でテストの判定が化けないようにした
- Macの部品（AppleScript）のエラーが「人の確認が必要」（終了コード1）と扱われていたのを、エラー（2）として扱うようにした

### 追加
- 規約チェックが、送信・削除らしき処理が `--execute` の確認の内側にあるかを判定する（`guards.py`）。説明文やコメントに execute と書くだけでは合格しない。Python は構文解析、PowerShell・AppleScript は括弧や if の対応を数える簡易判定
- AppleScript のひな形に `--execute` の確認と、人の確認が必要なときの `REVIEW:` の約束を追加
- `measure_tokens.py`：置き換え前後の SKILL.md を比べ、読み込み量の差と月あたりの推定削減量を出す
- 試し実行（`--dry-run`）では、このOSで動かない工程を飛ばして最後まで流れを確認できる
- CI：手動での再実行、失敗時の生成物・ログの保存、Windows での日本語表示と定期実行の登録内容の確認、macOS での AppleScript の確認

### 変更
- 棚卸しの利用回数で、プラグインのスキル（「プラグイン名:スキル名」）と同じ名前の個人スキルを区別する。一致するスキルがなかった名前の件数も表示する
- 規約 R2・R5・R6・R8 を更新（UTF-8 モード、Shift_JIS のファイルは encoding="cp932" と明示、AppleScript の終了コード、ガードの書き方）

### 確認
- Python 3.9.25 と 3.13 で全テストが通ることを確認（Linux）。Windows・macOS は CI で確認する

### v0.2.0 で生成したツールの移行
1. v0.3.0 の `scaffold_layers.py` で同じ `--name` と `--steps` を指定し、空のフォルダに骨組みを作る
2. 作った骨組みの `common.py`・`run_all.py`・`scheduler/register_win.ps1` を既存のツールにコピーし、定期実行を登録し直す
3. Mac の部品は、新しいひな形を参考に `isExecute` の確認を加える（送信・削除がある場合）
4. encoding を指定せずに Shift_JIS のファイルを読んでいた部品は、`encoding="cp932"` を明示する（UTF-8 モードでは既定が UTF-8 になるため）
5. `check_conventions.py` でエラーが0件になることを確かめる

## 0.2.0 — 2026-12-09

### 修正
- `run_all.py --from 2` が工程を1つも実行せずに成功扱いになる不具合を修正。番号は整数で比べ、存在しない番号はエラー（終了コード2）にした
- 生成する `.ps1` を BOM 付き UTF-8 で保存し、PowerShell の出力を UTF-8 に固定。日本語の Windows PowerShell 5.1 での文字化けを防ぐ

### 追加
- `common.py`：`confirm_execute`（`--execute` のときだけ元に戻せない操作を許可）、`already_done` / `mark_done`（同じ日の2回実行を防ぐ、`--rerun` でやり直し）、`now`（設定のタイムゾーン。データがない Windows でも Asia/Tokyo は UTC+9 で動く）
- 規約チェック：PowerShell の終了コード、.ps1 の BOM、送信・削除らしき処理の `--execute` 確認、`# scriptify: ignore[規約番号]` による対象外指定
- 棚卸し：`--mode quick|standard|deep`、`--usage-days N`（Claude Code の会話記録から利用回数を数える。中身は出力しない）、常時／使用時のトークン量の区別
- 定期実行：設定（`run_at_hhmm`・`run_on_weekdays`）から登録する `register_win.ps1` / `unregister_win.ps1` / `register_mac.py`。Python の場所は登録時に調べる
- 判定基準・設計書テンプレートに「操作するアプリの種類・版（新しいOutlookかどうか）」を追加
- `scripts/set-owner.py`、`scripts/bump-version.py`、GitHub Actions（Ubuntu・Windows・macOS × Python 3.9・3.12）

### 変更
- 規約チェックの誤検知を修正：環境変数名（`env:API_KEY` など）を秘密情報と判定しない、複数行に分けた `open(` を構文解析で正しく判定する
- 棚卸しのキーワードを英語は単語単位で数える（"checklist" を check・list と数えない）

### v0.1.0 で生成したツールの移行
部品（`NN_*.py` など）と `config/` はそのまま使えます。
1. v0.2.0 の `scaffold_layers.py` で同じ `--name` と `--steps` を指定し、空のフォルダに骨組みを作る
2. 作った骨組みの `common.py`・`run_all.py`・`scheduler/` を、既存のツールにコピーする
3. 既存の `.ps1` を BOM 付き UTF-8 で保存し直す（`check_conventions.py` で確認できる）
4. `config/settings.json` に `timezone`・`run_at_hhmm`・`run_on_weekdays` を追加し、定期実行を登録し直す（古い .plist は解除する）

## 0.1.0 — 2026-12-09
- 最初の版。4つのスキル（棚卸し・設計・計画・実装）、骨組みの生成、規約チェック
