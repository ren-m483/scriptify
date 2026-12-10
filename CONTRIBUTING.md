# 開発に参加する方へ

scriptify を直したり、機能を足したりするときの手順です。使い方は [README.md](README.md) を見てください。
エージェント（Claude Code・Codex など）で作業するときの決まりは [AGENTS.md](AGENTS.md) にあります。

## リポジトリの構成

```
skills/
├─ auditing-skills-for-scripts/   ① 棚卸し     SKILL.md, scripts/（scan_skills・skill_profile・outline_skill）,
│                                               references/（judgement-criteria・example-audit-report）
├─ designing-layered-scripts/     ② 詳細設計   SKILL.md, references/（層の標準・設計例）, templates/detailed-design.md
├─ writing-scriptify-plans/       ③ 実装計画   SKILL.md, templates/implementation-plan.md
├─ building-layered-scripts/      ④ 実装       SKILL.md, scripts/（骨組みの生成・規約チェック・ガード判定・削減量の測定）,
                                               references/coding-standards.md
├─ adopting-third-party-skills/   他の人のスキルを自分用の版にする  scripts/（fork_skill・check_upstream）
└─ finding-repeated-requests/     繰り返している依頼を探す          scripts/find_repeated_requests.py
.claude-plugin/   Claude（アプリ・Claude Code）用のプラグイン定義とマーケットプレイス定義
.codex-plugin/    Codex 用のプラグイン定義
scripts/          公開用の補助（build-plugin.py・set-owner.py・bump-version.py）
cli/              npx で使うインストーラー（scriptify-skills.mjs。外部パッケージなし）
package.json      npm 用の定義（公開するのは cli/・skills/・LICENSE・README だけ）
tests/            テスト（skill-evals/ は AI を実際に呼ぶ行動テスト）
.github/          GitHub Actions（Ubuntu・Windows・macOS × Python 3.9・3.12）
examples/         完成例（git-workspace：棚卸し〜実装までの通しの例）
```

## コーディング規約

scriptify が作るスクリプトは、すべて [coding-standards.md](skills/building-layered-scripts/references/coding-standards.md) に従います。
機械的に確かめられる項目は `check_conventions.py` が自動でチェックします。

| 項目 | 主な内容 |
|---|---|
| 実装ルール | 標準ライブラリのみ、相対パス、文字コードの明示、終了コード 0/1/2、全部品に試し実行、送信・削除は `--execute` のときだけ、秘密情報を書かない |
| 命名規則 | 部品は `NN_動詞_対象`、チェックは `check` で始める、OS別は `_win` / `_mac` |
| コメント | ファイル先頭に「役割・入力・出力・終了コード・使い方」、本文は「なぜ」を書く |
| ユーザーファースト | エラーは「何が起きたか＋どうすればよいか＋どこを直すか」、詳細はログへ |
| リファクタリング | 機能の変更と分け、終了コード・中間ファイル・設定キー・引数は変えない |

## テスト

変更したら、すべて実行してください。push すると GitHub Actions でも6通り（3つのOS × 2つの Python）で実行されます。

```bash
python3 -m unittest discover -s tests   # Windows・macOS 専用のテストは、そのOSでだけ動きます
python3 tests/test_scripts.py
bash tests/test-skill-size.sh           # SKILL.md が 20,000 バイト未満
bash tests/test-skill-layout.sh         # スキルの名前・説明文・license・「最後に書くこと」の有無
```

### 行動テスト（AIを実際に呼ぶ）

スキルの文章を変えたときは、Claude Code にサインインした環境で行動テストも実行してください。scriptify あり・なしで同じ依頼をし、スキルの使い方・スクリプトの実行・了承の取り方を採点します。

```bash
python3 tests/skill-evals/run_evals.py              # すべての場面（1場面につき AI を2回呼びます）
python3 tests/skill-evals/run_evals.py --only audit-uses-scanner --repeat 3
```

GitHub では、Actions の画面から手動で実行したときだけ動きます（リポジトリの Secrets に `ANTHROPIC_API_KEY` が必要）。採点の仕組み自体は `tests/test_v040_evals.py` で、AIを呼ばずに確かめています。

## 新しい版を出す

1. 版を上げる：`python3 scripts/bump-version.py 0.5.0`（プラグイン定義と package.json をまとめて更新）
2. [CHANGELOG.md](CHANGELOG.md) に変更点を書く
3. テストをすべて実行して、push する
4. GitHub Actions がすべて成功したことを確かめる
5. 配るファイルを作る：`node cli/scriptify-skills.mjs zip --out dist/skills`（スキルごとの zip）、`python3 scripts/build-plugin.py`（`dist/scriptify.plugin`）
6. GitHub の Releases で新しいリリースを作り、`dist/skills/*.zip` と `dist/scriptify.plugin` を添付する
7. npm に公開する：`npm login` のあと `npm publish`（初回は npm のアカウントが必要。`npm pack --dry-run` で中身を確かめてから）

マーケットプレイスから入れている人は、Claude Code なら `/plugin marketplace update scriptify` で新しい版を受け取れます。

## このリポジトリをフォークして公開する場合

プラグイン定義・README・ライセンスにある GitHub のユーザー名と作者名を置き換えます。

```bash
python3 scripts/set-owner.py --owner <GitHubのユーザー名> --author <作者名>
```

置き換える対象は、各ファイルの `YOUR_NAME` です。このリポジトリでは置き換え済みなので、フォークした場合は先に元の名前を `YOUR_NAME` に戻してから実行してください。
