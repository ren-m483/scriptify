# scriptify

[![test](https://github.com/ren-m483/scriptify/actions/workflows/test.yml/badge.svg)](https://github.com/ren-m483/scriptify/actions/workflows/test.yml)

**AIエージェントのSkillsを棚卸しし、毎回AIがやっている「決まった処理」をスクリプトに置き換えて、トークン消費を減らすためのスキル集です。**

Claude Code・Codexなど、[Agent Skills](https://agentskills.io) に対応したエージェントで使えます。

## How it works

Skillsは便利な一方で、AIが毎回手順書を読み、日付を調べ、ファイルを開き、アプリを操作する…という決まった処理にもトークンを使っています。scriptify は次の4段階で、その部分をスクリプトに移します。

```
/scriptify-audit   棚卸し → 工程ごとに S(スクリプト化) / H(分担) / A(AIに残す) を判定 → 提案
/scriptify-design  選んだスキルの多層構造スクリプトの詳細設計書
/scriptify-plan    実装計画書（下の層から順に、確認方法つき）
/scriptify-build   骨組みを自動生成し、計画書どおりに実装・確認
```

各スキルは次のスキルを指定して終わるので、続けて使えば一連の流れになります。

## 多層構造（L0〜L4）

どのスキルも同じ5層で設計します。修正する場所がすぐ分かり、途中から再実行できます。

```
L4 定期実行     scheduler/         run_all を呼ぶだけ
L3 一括実行     run_all.py         L1→L2 を順に呼ぶ（--dry-run / --from NN）
L2 検証・通知   NN_check_*.py      ルールでチェック。問題があれば止めて報告
L1 部品        NN_*.py / *.ps1    1本1役割。単体で実行・テストできる
L0 設定・素材   config/            宛先・文面など。ここだけ直せば済む
```

終了コードは全層共通で `0=成功 / 1=人の確認が必要 / 2=エラー` です。

## 安全機能

| 機能 | 使い方 | 内容 |
|---|---|---|
| 試し実行 | `--dry-run` | 外部に何もせず、何をするかだけ表示 |
| 確認モード | （既定） / `--execute` | 送信・削除などは `--execute` を付けたときだけ実行。付けなければ「行いませんでした」と表示 |
| 2回実行の防止 | （既定） / `--rerun` | 同じ日に済んだ処理はもう一度行わない。`--rerun` でやり直す |
| 途中から再開 | `--from 2` | 2番目の工程から実行。存在しない番号はエラー |
| タイムゾーン | `config/settings.json` の `timezone` | 既定は Asia/Tokyo。データのない Windows でも動く |
| 文字コード | （自動） | 部品の間は UTF-8。日本語Windowsでも文字化けせず、表示できない文字があっても止まらない |

`--execute` の確認は、Python・PowerShell・AppleScript のどの部品でも同じ考え方です。規約チェック（`check_conventions.py`）が、送信・削除らしき処理が確認の内側にあるかを確かめます。

## コーディング規約

scriptify が作るスクリプトは、すべて同じ規約で書かれます（`skills/building-layered-scripts/references/coding-standards.md`）。

| 項目 | 主な内容 |
|---|---|
| 実装ルール | 標準ライブラリのみ、相対パス、UTF-8、終了コード0/1/2、全部品に dry-run、元に戻せない操作は `--execute` のときだけ、秘密情報を書かない、`shell=True` 禁止 |
| 命名規則 | 部品は `NN_動詞_対象`、L2は `check` で始める、OS別は `_win` / `_mac`、関数は動詞から、設定キーは単位を名前に入れる |
| コメント | ファイル先頭に「役割・入力・出力・終了コード・使い方・変更する場所」、本文は「なぜ」を書く、`TODO(scriptify)` は完成時0件 |
| ユーザーファースト | エラーは「何が起きたか＋どうすればよいか＋どこを直すか」、スタックトレースはログへ、設定の不足はまとめて知らせる、`--help` に実例 |
| リファクタリング | 関数40行・ファイル200行・重複を目安に、機能変更と分けて、外から見える約束を変えずに行う |
| ベストプラクティス | 1部品1役割、計算と入出力を分ける、部品ごとのテスト、型ヒント、例外を握りつぶさない |

機械的に確かめられる項目は `check_conventions.py` が自動でチェックします。

```bash
python3 skills/building-layered-scripts/scripts/check_conventions.py ./telework-mail           # 実装中
python3 skills/building-layered-scripts/scripts/check_conventions.py ./telework-mail --strict  # 完成前（TODO残りもエラー）
```

骨組み（`scaffold_layers.py`）は最初から規約どおりに生成されるので、生成直後のチェックはエラー0件で、残りは埋めるべき `TODO(scriptify)` だけになります。

## Before / After（テレワーク開始メールの例）

**Before**：AIが毎回、日付と曜日を調べ、Outlookを起動し、テンプレートを探して下書きを作り、日付を入れて、利用者に知らせる。

**After**：AIは `python3 run_all.py` を実行し、終了コードを見るだけ。

```
telework-mail/
├─ config/settings.json, templates/start.txt     L0
├─ common.py                                     設定・ログ・エラー表示・通知の共通部品
├─ 01_build_mail.py                              L1 日付・曜日を入れて本文と宛先を作る
├─ 02_draft_outlook_win.ps1 / _mac.applescript   L1 Outlookで下書きを作る（送信はしない）
├─ 03_check_notify.py                            L2 内容をチェックして通知
├─ run_all.py                                    L3
└─ scheduler/                                    L4 設定の時刻・曜日で実行（登録・解除）
```

詳しくは [examples/](examples/README.md) を参照してください。削減できるトークン量はスキルによって大きく違うため、`/scriptify-build` の最後に `measure_tokens.py` で読み込み量の差と月あたりの推定削減量を出し、あわせて新旧を同じ依頼で実行して実測します。

## Install

### Claude Code

```
/plugin marketplace add ren-m483/scriptify
/plugin install scriptify@scriptify
```

### Codex

```
codex plugin marketplace add ren-m483/scriptify
codex plugin add scriptify
```

### そのほかのエージェント

`skills/` 内のフォルダを、そのエージェントのスキル用フォルダ（例：`~/.agents/skills/`）にコピーします。スキルに対応していないエージェントでは、[AGENTS.md](AGENTS.md) をプロジェクトに置いてください。

## Commands

| コマンド | スキル | 内容 |
|---|---|---|
| `/scriptify-audit` | auditing-skills-for-scripts | 棚卸しと提案 |
| `/scriptify-design` | designing-layered-scripts | 詳細設計書 |
| `/scriptify-plan` | writing-scriptify-plans | 実装計画書 |
| `/scriptify-build` | building-layered-scripts | 実装 |

コマンドがないエージェントでは、「スキルを棚卸しして、スクリプト化できるところを探して」のように頼めば同じスキルが使われます。

## Modes

棚卸しの深さを選べます。

| モード | 内容 |
|---|---|
| `quick` | 上位5件だけ判定 |
| `standard`（既定） | High と Medium を判定 |
| `deep` | 全件、参照ファイルまで読む |

`/scriptify-audit deep` のように指定するか、環境変数 `SCRIPTIFY_MODE`、または `~/.config/scriptify/config.json`（`{"mode": "quick"}`）で既定を変えられます。

棚卸しで「利用回数を見て」と頼むと、Claude Code の会話記録から直近30日のスキルの利用回数を数え（`--usage-days 30`）、「1回あたりの量 × 回数」で優先度を付けます。数えるのは回数だけで、会話の中身は出力しません。

## 定期実行

生成されるツールの `scheduler/` で登録・解除します。時刻と曜日は `config/settings.json` の `run_at_hhmm`・`run_on_weekdays` の1か所で決めます。

```bash
powershell -ExecutionPolicy Bypass -File scheduler\register_win.ps1 -DryRun   # Windows：内容の確認
powershell -ExecutionPolicy Bypass -File scheduler\register_win.ps1           # 登録（--execute なし）
python3 scheduler/register_mac.py --dry-run                                    # macOS：内容の確認
python3 scheduler/register_mac.py                                              # 登録
```

Python の場所とフォルダの場所は登録時に調べて書き込みます。フォルダを移動したら登録し直してください。Outlook を操作するツールは、ログオン中だけ実行する設定で登録されます。新しいOutlook（New Outlook for Windows）は COM で操作できないため、クラシック版が必要です。

## What's inside

```
skills/
├─ auditing-skills-for-scripts/   SKILL.md, scripts/scan_skills.py, references/judgement-criteria.md
├─ designing-layered-scripts/     SKILL.md, references/layered-architecture.md, references/example-telework-mail.md, templates/detailed-design.md
├─ writing-scriptify-plans/       SKILL.md, templates/implementation-plan.md
└─ building-layered-scripts/      SKILL.md, scripts/scaffold_layers.py, scripts/check_conventions.py, scripts/guards.py,
                                  scripts/measure_tokens.py, references/coding-standards.md
commands/      Claude Code用のスラッシュコマンド
scripts/       公開用の補助（set-owner.py：名前の置き換え、bump-version.py：バージョン更新）
.github/       GitHub Actions（Ubuntu・Windows・macOS × Python 3.9・3.12）
CHANGELOG.md   変更履歴と、旧版で作ったツールの移行手順
.claude-plugin/ .codex-plugin/    各エージェント用のプラグイン定義
tests/         形式・サイズ・スクリプトのテスト
examples/      設計例
```

成果物は、作業中のプロジェクトの `docs/scriptify/` に保存されます（監査報告、`specs/` に設計書、`plans/` に計画書）。

## Philosophy

- **AIにしかできないことだけをAIに残す。** 判断と文章生成はAI、それ以外はスクリプト
- **scriptify自身もスクリプトを使う。** 棚卸しと骨組みの生成はスクリプトが行い、AIは結果だけを読む
- **常時読み込みのフックは使わない。** 起動のたびにトークンを使うため、必要なときだけスキルを呼び出す
- **元に戻せない操作は既定で止める。** 送信・削除などは「下書き＋通知」を既定にし、`--execute` と人の確認がそろったときだけ実行する
- **外部ライブラリに依存しない。** Python 3 の標準ライブラリだけで動く

## FAQ

**どのスキルでもスクリプト化できますか？**
いいえ。文章の作成や毎回違う判断が中心のスキルは「A（AIに残す）」と判定され、提案から外れます。

**今あるスキルは書き換えられますか？**
設計と計画の段階では書き換えません。実装の最後に新しいSKILL.mdに置き換え、旧版は `SKILL.old.md` として残します。

**スコアはどのくらい正確ですか？**
`scan_skills.py` のスコアは、手順の数やキーワードから出した目安です。最終的な判定は、AIが候補スキルの本文を読んで工程ごとに行います。

## Testing

```bash
python3 -m unittest discover -s tests   # 各改善のテスト（Windows・macOS 専用のテストはそのOSでだけ動く）
python3 tests/test_scripts.py           # scan_skills.py・scaffold_layers.py・check_conventions.py の基本動作
bash tests/test-skill-size.sh           # SKILL.md が 20,000 バイト未満
bash tests/test-skill-layout.sh         # name/description の形式、開発用ファイルの混入
```

GitHub に push すると、同じテストが Ubuntu・Windows・macOS で自動で実行されます。

## 公開の手順

```bash
python3 scripts/set-owner.py --owner <GitHubのユーザー名> --author <作者名>   # 仮の名前を置き換える（フォークして公開する場合）
python3 scripts/bump-version.py 0.4.0                      # 次の版を出すとき（3つの定義をまとめて更新）
```

変更点は CHANGELOG.md に書き足してください。

## License

MIT
