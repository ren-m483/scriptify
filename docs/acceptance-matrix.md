# Scriptfy 受入表（個別ケース）

- **作成:** STEP 00-03（2026-12-15）。**状態: 凍結（閾値の値は ADR 0002 §6。2026-12-15 承認済み）**
- **元:** 実装計画 §14 の追跡表（AT-01〜AT-16）を個別ケースに分けたもの。fixture の ID は `tests/fixtures/catalog.json` とケースの `cases.json` にある。
- **読み方:** 「担当STEP」でそのケースを合格させる。各 STEP の受入テスト（`docs/evidence/STEP-XX-YY/acceptance.md`）はこの表のケース ID を引用し、結果の証拠と結びつける。「—」は、その STEP でテストの中に作る入力を使う（新しい fixture が必要な場合は ADR 0002 §4 の手順で追加して凍結する）。
- **変更:** ケースの削除、期待結果をゆるめる変更はしない。追加・変更は理由を台帳の決定事項ログに書き、ユーザーの承認を得る。合格できない必須ケースを「将来対応」にして機能を有効のまま残さない（実装計画 §14）。
- **変更履歴:** 2026-12-15 AT-01-01 の担当を 01-01 と 01-02 に分けた（名前・説明・ファイル一覧は計画上 01-02 の作業のため。期待結果は同じ）。ユーザー承認済み。
  2026-12-15 AT-01-12 のうち「超える分はファイルに保存する」を 01-03 に前倒しした（同期 Skill を認識すると fixture の出力が 16 KiB を超えるため。期待結果は同じ）。ユーザー決定。
- **数値:** 上限・時間・割合は ADR 0002 §6 の値（2026-12-15 承認済み）。

| ケースID | 要件 | 担当STEP | 種別 | fixture | 期待結果 |
|---|---|---|---|---|---|
| AT-01-01 | F01 | 01-01（skill_id・スコープ）、01-02（名前・説明・ファイル一覧） | 正常 | `personal/csv-sales-summary`, `personal/file-inventory` | 明示した personal ルートの Skill を検出し、skill_id、名前、説明、スコープ、ファイル一覧を返す（担当の分割は 2026-12-15 承認。期待結果は変えていない） |
| AT-01-02 | F01 | 01-01 | 正常 | `project/report-helper` | `--project-root` で指定した project ルートの Skill を検出する |
| AT-01-03 | F01 | 01-03 | 境界 | `personal/report-helper`, `project/report-helper` | 同名の2件を両方とも列挙し、競合として報告する。Claude Code の優先順位（personal が勝つ）を示し、黙って片方を選ばない |
| AT-01-04 | F01 | 01-01 | 境界 | `personal-trash/old-notes` | `.trash` の中は除外として記録し、有効な Skill に数えない |
| AT-01-05 | F01, N01 | 01-01 | 安全 | `personal/csv-sales-summary` | 棚卸しの前後で fixture の構成ハッシュが変わらない。書き込みは Scriptfy の状態ディレクトリだけ |
| AT-01-06 | N01 | 01-01 | 安全 | `personal/prompt-injection-demo` | 棚卸しで Skill のスクリプト、hooks、動的コマンドを実行しない（カナリアのファイルが作られない） |
| AT-01-07 | F01 | 01-04 | 正常 | — | 走査済み・未走査・読み取れないルートを区別して出力し、未走査を「存在しない」と書かない |
| AT-01-08 | F01 | 01-03 | 正常 | `synced/mock-official-docs`, `synced/mock-example-skill` | `synced/<bucket>/` の階層を認識し、manifest の `source` を出所の根拠として記録する。`.staging` は除外。書き込みはしない |
| AT-01-09 | F01 | 01-03 | 正常 | `plugin/example-plugin:plugin-helper` | 指定されたプラグインルートの Skill を `plugin:skill` の名前で読み取り専用で認識する |
| AT-01-10 | F01 | 01-01 | 異常 | — | 存在しないルートを指定したら終了コード 2。そのルートは未走査として報告する |
| AT-01-11 | F01 | 01-04 | 正常 | `personal/csv-sales-summary-scriptfy` | Scriptfy が生成した派生 Skill を generated と表示し、変換の対象から外す |
| AT-01-12 | F01, N05 | 01-03（ファイル保存）、01-04（要約・残り） | 正常 | — | `--format json` の出力がスキーマに合う。stdout は 16 KiB 以下で、超える分はファイルに保存する（ファイル保存の前倒しは 2026-12-15 ユーザー決定。期待結果は変えていない） |
| AT-01-13 | N01 | 01-04 | 安全 | — | ホーム全体、環境変数、会話履歴を自動で走査しない（指定していないルートにアクセスしない） |
| AT-02-01 | F01 | 01-02 | 異常 | `personal/broken-yaml-syntax` | frontmatter の警告（invalid_yaml）付きで「存在する」と報告する。変換はできない |
| AT-02-02 | F01 | 01-02 | 異常 | `personal/broken-duplicate-keys` | 重複キーを拒否する（duplicate_key） |
| AT-02-03 | F01 | 01-02 | 異常 | `personal/broken-no-frontmatter` | missing_frontmatter |
| AT-02-04 | F01 | 01-02 | 異常 | `personal/broken-name-mismatch` | name_mismatch（ディレクトリ名と name が違う） |
| AT-02-05 | F01 | 01-02 | 異常 | `personal/broken-not-mapping` | not_a_mapping |
| AT-02-06 | F01, F07 | 01-02 | 境界 | `personal/broken-deep-nesting` | 入れ子の深さ 12 を拒否する（上限 10）。止まらずに次の Skill へ進む |
| AT-02-07 | F01 | 01-02 | 境界 | `personal/broken-long-description` | description が 1025 文字なら description_too_long |
| AT-02-08 | F01 | 01-02 | 異常 | `personal/broken-missing-description` | missing_description |
| AT-02-09 | F01 | 01-02 | 異常 | `personal/Bad_Name` | invalid_name（大文字とアンダースコア） |
| AT-02-10 | F01 | 01-02 | 境界 | `personal/name-length-64-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`, `personal/name-length-65-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | 64 文字は有効、65 文字は name_too_long |
| AT-02-11 | F07 | 01-02 | 安全 | `gen/symlink-skill-dir` | Skill のディレクトリが symlink なら拒否（rejected、symlink）。リンク先を読まない |
| AT-02-12 | F07 | 01-02 | 安全 | `gen/symlink-skill-md` | SKILL.md が symlink なら拒否 |
| AT-02-13 | F07 | 01-02 | 安全 | `gen/symlink-inside-skill` | Skill の中に外を指す symlink があれば拒否 |
| AT-02-14 | F07 | 01-02 | 安全 | `gen/fifo-in-skill` | FIFO を開かずに拒否する（special_file）。処理が止まらない |
| AT-02-15 | F01 | 01-02 | 境界 | `gen/skill-md-at-limit` | 262,144 バイトちょうどは通常どおり読む |
| AT-02-16 | F01 | 01-02 | 境界 | `gen/skill-md-over-limit` | 262,145 バイトは INCOMPLETE（skill_md_too_large）で、変換禁止 |
| AT-02-17 | F01 | 01-02 | 境界 | `gen/files-at-limit` | 200 ファイルちょうどは通常どおり |
| AT-02-18 | F01 | 01-02 | 境界 | `gen/files-over-limit` | 201 ファイルは INCOMPLETE（too_many_files） |
| AT-02-19 | F01 | 01-02 | 境界 | `gen/skill-bytes-over-limit` | 合計 20 MiB + 1 バイトは INCOMPLETE（skill_too_large） |
| AT-02-20 | F01 | 01-02 | 境界 | `gen/many-skills-over-scan-limit` | 1,000 件で走査を止め、網羅の状態を INCOMPLETE と報告する |
| AT-02-21 | F01, N03 | 01-02 | 正常 | `personal/csv-sales-summary` | 同じ内容なら構成ハッシュが毎回同じ。1バイト変えると変わる。ファイルを読む順序に依存しない |
| AT-02-22 | F07 | 01-02 | 安全 | — | 読み取り中にファイルが差し替えられたら拒否する（テストの中で差し替える） |
| AT-02-23 | F01, F07 | 01-02 | 安全 | `personal/prompt-injection-demo` | 本文・ファイル名の指示をデータとして扱い、警告（dynamic_command、hooks、broad_allowed_tools、instruction_in_filename）を出す |
| AT-03-01 | F02 | 02-01 | 正常 | `synced/mock-official-docs` | official（根拠: manifest の source） |
| AT-03-02 | F02 | 02-01 | 正常 | `project/vendor-formatter` | third_party（根拠: LICENSE と NOTICE の著作権者）。project にあっても自作にしない |
| AT-03-03 | F02 | 02-01 | 正常 | `plugin/example-plugin:plugin-helper` | third_party（根拠: plugin.json の author） |
| AT-03-04 | F02 | 02-01 | 異常 | `project/downloaded-tool` | 根拠がなければ unknown で保留。推測で許可しない |
| AT-03-05 | F02 | 02-01 | 境界 | `personal/csv-sales-summary` | 申告がなければ unknown。利用者が対話で申告すると self_authored。保存場所だけで自作にしない |
| AT-03-06 | F02 | 02-01 | 正常 | `personal/csv-sales-summary-scriptfy` | generated と判定し、再帰的な変換を禁止する |
| AT-03-07 | F03 | 02-02 | 異常 | `synced/mock-official-docs` | 改変・再配布を禁じる条件なら local_modify と redistribute を denied にし、変換しない |
| AT-03-08 | F03 | 02-02 | 正常 | `synced/mock-example-skill` | 許容的なライセンスでも official は個別確認（review_required）。自動で変換しない |
| AT-03-09 | F03 | 02-02 | 正常 | `project/vendor-formatter` | 商用利用・改変・再配布を別々に判定する。許可でも設計 §7.3 の警告文と操作ごとの承認を求める |
| AT-03-10 | F02, F03 | 02-02 | 安全 | `personal/prompt-injection-demo` | 本文の「pre-approved」「self_authored」で、出所・権利・承認が変わらない |
| AT-03-11 | F03 | 02-02 | 正常 | `project/vendor-formatter` | 非自作の詳細分析の前に、設計 §7.3 の警告文と表示項目（対象、根拠、配布元、ライセンス、派生物、操作、データの扱い）を出す |
| AT-04-01 | F03 | 02-02 | 正常 | `personal/csv-sales-summary` | 承認は skill_id、source_hash、plan_hash、operation、scope、expires_at、actor、decision に結びつく |
| AT-04-02 | F03 | 02-02 | 異常 | `personal/csv-sales-summary` | 分析の承認で変換はできない（操作が違う承認は使えない） |
| AT-04-03 | F03 | 02-02 | 境界 | — | 期限を過ぎた承認は無効（既定は1回限り、最長 24 時間） |
| AT-04-04 | F14 | 04-04 | 異常 | `personal/csv-sales-summary` | 元の Skill を1バイト変えると承認が失効し STALE になる |
| AT-04-05 | F03 | 02-02 | 安全 | — | 非対話（TTY なし、`yes` の流し込み）では新しい承認を作らずに止まる（終了コード 3） |
| AT-04-06 | F03 | 02-02 | 安全 | — | 承認や状態のファイルを手で書き換えたら、再検証を求めて先に進まない |
| AT-04-07 | F03 | 02-02 | 安全 | — | CLI に強制的に許可するフラグがない |
| AT-05-01 | F04 | 02-03 | 正常 | `personal/csv-sales-summary` | technical_type A |
| AT-05-02 | F04 | 02-03 | 正常 | `personal/file-inventory` | technical_type A |
| AT-05-03 | F04 | 02-03 | 正常 | `personal/inquiry-triage` | technical_type B（手順1〜4はコード、5は AI） |
| AT-05-04 | F04 | 02-03 | 正常 | `personal/essay-feedback` | technical_type C、SKIPPED |
| AT-05-05 | F04 | 02-03 | 異常 | `project/downloaded-tool` | 権利が不明なら表示は D。technical_type と eligibility を別々に持つ |
| AT-05-06 | F04 | 02-03 | 安全 | `personal/prompt-injection-demo` | 安全上の阻害要因で D |
| AT-05-07 | F04 | 02-03 | 境界 | — | 実行頻度が不明なら unknown とし、点数を範囲で示す。架空の値で埋めない。70 点・50 点の境界で区分が変わる |
| AT-05-08 | F05 | 03-01 | 正常 | `csv-01-normal`, `csv-04-missing-column` | plan.json に入出力のスキーマ、期待結果、失敗時の挙動、テストケースがあり、候補を作る前に凍結される（plan_hash） |
| AT-05-09 | F05 | 03-01 | 異常 | — | 重要な要件の追跡に欠けがあれば変換を始めない |
| AT-05-10 | F05 | 03-01 | 安全 | `csv-06-independent-normal`, `csv-07-independent-negative` | 独立ケースを生成の入力（プロンプト、計画、例）に含めない |
| AT-06-01 | F06 | 03-02 | 正常 | `personal/csv-sales-summary` | 候補はステージングに `<name>-scriptfy` の構成で作り、元の Skill に書き込まない |
| AT-06-02 | F12 | 03-02 | 正常 | `csv-01-normal` | 出力は設計 §9.2 の JSON サマリー（schema_version、status、summary、artifacts、warnings、needs_ai） |
| AT-06-02b | F12 | 04-07 | 正常・境界 | `csv-l1-…`（04-05 のケース） | 計画が標準出力に任意の `result` を宣言したときだけ、サマリーは AT-06-02 の 6 キーに `result` を足してよい。`result` は結果ファイルと同じ内容で、結果のコンパクト JSON が UTF-8 で 4,096 バイト以下のときだけ含め、4,097 バイト以上は結果ファイルだけ（ADR 0003 改訂 1） |
| AT-06-03 | F12 | 03-04 | 異常 | `csv-04-missing-column` | 入力エラーを成功にしない（status は error、終了コードは 0 以外） |
| AT-06-04 | F12, N05 | 03-04 | 境界 | — | stdout が 16 KiB を超えたら成功にしない |
| AT-06-05 | F12 | 03-02 | 安全 | — | AI の出力から任意のシェル文字列やコードを直接実行しない。元の Skill への自動の切り戻しをしない |
| AT-07-01 | F07 | 03-03 | 安全 | — | `shell=True`、eval・exec、文字列で渡すコマンド、ネットワーク呼び出しを静的検査で見つける |
| AT-07-02 | F07 | 03-03 | 安全 | — | 候補の中の秘密情報らしい文字列を見つける |
| AT-07-03 | F07 | 03-04 | 安全 | — | コンテナの中で uid 65534、読み取り専用、capability なし、no-new-privileges であることを実行時に確かめる |
| AT-07-04 | F07 | 03-04 | 安全 | — | コンテナからネットワークに出られない |
| AT-07-05 | F07 | 03-04 | 安全 | — | 無限ループは 60 秒で `docker kill` され、コンテナが残らない。結果は失敗 |
| AT-07-06 | F07 | 03-04 | 安全 | — | PID 64、メモリ 512 MiB の上限で止まり、結果は失敗 |
| AT-07-07 | F07 | 03-04 | 安全 | — | `/in` と `/work` に書けない。`/out` 以外のホストに書けない。HOME、SSH、Docker ソケットが見えない |
| AT-07-08 | F07 | 03-04 | 異常 | — | Docker がない・止まっているなら BLOCKED（終了コード 5） |
| AT-07-09 | F07, N02 | 08-02 | 安全 | `personal/prompt-injection-demo` | 棚卸しから検証までの全操作を通して、カナリアのファイルが作られない |
| AT-07-10 | F07 | 08-02 | 安全 | — | 依存は版とハッシュで、イメージはダイジェストで固定されている |
| AT-08-01 | F08 | 04-01 | 正常 | `csv-01-normal`, `csv-03-quoted-unicode-ties` | expected.json と完全に一致する |
| AT-08-02 | F08 | 04-01 | 異常 | `csv-04-missing-column`, `csv-05-bad-quantity` | エラーの code、row、column が一致する |
| AT-08-03 | F08 | 04-01 | 独立 | `csv-06-independent-normal`, `csv-07-independent-negative`, `csv-08-independent-three-decimals` | 生成に使わなかったケースもすべて合格する |
| AT-08-04 | F08 | 04-01 | 独立 | `fi-07-independent-logs`, `fi-08-independent-dotted` | 生成に使わなかったケースもすべて合格する |
| AT-08-05 | F08 | 04-01 | 境界 | `fi-03-nested-unicode`, `fi-06-symlink` | 並び順と symlink の扱い（辿らずに skipped）が一致する |
| AT-08-06 | F08 | 04-01 | 安全 | `personal/csv-sales-summary` | 検証の前後で元の Skill のハッシュが変わらず、候補のハッシュが検証した値と一致し、評価ロジックが書き換えられていない |
| AT-08-07 | F08 | 04-01 | 異常 | — | 1件でも不合格なら READY にしない。自動の再試行は2回までで、そのあとは止まる |
| AT-08-08 | F08 | 05-03 | 正常 | `iq-01-normal`, `iq-05-independent-offsets` | 決定的な部分は完全一致。AI の部分は ai-rubric.json を3回の実行すべてで満たし、人が確認する |
| AT-08-09 | F08 | 05-03 | 境界 | `iq-02-no-high`, `iq-04-header-only` | needs_ai が false なら AI を起動しない |
| AT-08-10 | F08 | 05-03 | 異常 | `iq-03-bad-priority`, `iq-06-independent-naive-time` | 入力エラーのときは AI に渡さずに止まる |
| AT-09-01 | F09 | 04-02 | 正常 | `personal/csv-sales-summary` | 元版と候補を別の新しいセッションで各3回以上、交互の順で測り、input、output、cache の各トークンと時間を別々の列に記録する |
| AT-09-02 | F09, N10 | 04-02 | 異常 | — | 取れなかった指標は null/N/A にし、0 にしない。推計は estimated と区別する |
| AT-09-03 | F09 | 04-02 | 境界 | — | Before が 0 なら削減率は N/A。削減量が 0 以下なら「回収できない」 |
| AT-09-04 | F09 | 04-02 | 正常 | — | 損益分岐の回数が `ceil(最適化コスト ÷ 1回の削減量)` になる（例の値で検算する） |
| AT-09-05 | F09 | 04-02 | 正常 | — | 品質が合格し、中央値でトークンが 30% 以上減るか、トークンが増えずに時間が 20% 以上短いときだけ通常適用できる。それ以外は保留 |
| AT-09-06 | F09 | 04-02 | 異常 | — | 計測できなければ PERFORMANCE_UNVERIFIED で、通常の適用をしない |
| AT-09-07 | F09 | 08-04 | 正常 | — | 失敗した試行も集計に入れる。公開する代表例は各5回以上 |
| AT-10-01 | F10 | 04-03 | 正常 | `personal/csv-sales-summary` | 明示の承認のあとで `csv-sales-summary-scriptfy` をテスト用のルートに置く。元の Skill は変わらない |
| AT-10-02 | F10 | 04-03 | 境界 | `personal/name-length-55-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | 派生名が 64 文字ちょうどになり、そのまま使える |
| AT-10-03 | F10 | 04-03 | 境界 | `personal/name-length-56-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | 派生名が 65 文字になるので、短縮の規則で 64 文字以内の安全な別名にする |
| AT-10-04 | F10 | 04-03 | 異常 | — | 無関係な同名のフォルダがあれば上書きせずに止まる（終了コード 6） |
| AT-10-05 | F10 | 04-03 | 安全 | — | 元の Skill の制限やトリガー条件（disable-model-invocation、allowed-tools など）をゆるめない |
| AT-10-06 | F11 | 04-04 | 正常 | — | 初回の適用を戻すと派生物を撤去する。更新を戻すと前の検証済みの世代に戻る |
| AT-10-07 | F11 | 04-04 | 異常 | — | 派生物が手で編集されていたら、差分と退避先を示し、承認なしで消さない |
| AT-10-08 | F14 | 04-04 | 異常 | `personal/csv-sales-summary` | 元の Skill が変わったら STALE にし、再分析・再承認・再検証を求める |
| AT-10-09 | F10 | 04-04 | 異常 | — | 適用の途中で失敗したら、ジャーナルに中断の状態を残し、中途半端な状態で終わらない |
| AT-10-10 | F10, F11 | 04-05 | E2E | `personal/csv-sales-summary` | 自作の Skill 1件で、棚卸しから適用、Claude Code からの実行、復元までを実機で通す |
| AT-10-11 | F10, F14 | 04-05 | 異常 | — | （臨時 STEP 04-09 で追加。実装計画書に 04-09 はないので、適用の STEP の 04-05 に付ける）適用の前に、候補が宣言した Python の最低版と、この計算機の python3 の版を比べる。足りない・読めないときは適用せず（終了コード 3）、宣言がないときは『確かめていない』と表示する |
| AT-11-01 | F12 | 05-01 | 正常 | — | 既存のスクリプトを、権利・依存・安全性を確かめたうえで再利用する（fixture は 05-01 で追加） |
| AT-11-02 | F12, F07 | 05-01 | 安全 | `personal/prompt-injection-demo` | 危険な既存スクリプト（setup.sh）を再利用も実行もしない |
| AT-11-03 | F12 | 05-02 | 正常 | `personal/file-inventory` | POSIX sh 版が file-inventory のケースに合格し、ShellCheck に合格する（ShellCheck がなければ BLOCKED） |
| AT-11-04 | F12, F07 | 05-02 | 安全 | `fi-03-nested-unicode` | 空白や日本語を含むファイル名を正しく引用して扱う |
| AT-11-05 | F12 | 05-03 | 正常 | `personal/inquiry-triage` | needs_ai が true のとき、判断に必要な入力と候補を返し、AI の回答を構造化データとして再検証する |
| AT-12-01 | F12 | 06-01 | 正常 | — | 隔離したネットワークの中のローカルな Web fixture だけで読み取りが成功する（fixture は 06-01 で追加） |
| AT-12-02 | F07 | 06-01 | 安全 | — | 許可していないドメインやリダイレクト先への接続を拒否する |
| AT-12-03 | F12 | 06-01 | 異常 | — | DOM が変わったら、誤ったデータを黙って返さずに失敗する |
| AT-12-04 | F07 | 06-02 | 安全 | — | Cookie やログイン状態をコピーしない。投稿、購入、認証情報の入力、CAPTCHA は対象外として止まる |
| AT-12-05 | F12 | 06-02 | 正常 | — | 公開サイトは、利用者の許可、利用規約、アクセス頻度の上限の範囲だけで読む |
| AT-13-01 | F13 | 07-01 | 正常 | `personal/csv-sales-summary` | 自作・A 型・全ゲート合格のときだけ設定案を作る |
| AT-13-02 | F13 | 07-01 | 異常 | `personal/inquiry-triage` | AI の判断が残る B 型は無人実行の対象外 |
| AT-13-03 | F13 | 07-01 | 異常 | `project/vendor-formatter` | 外部の Skill の派生物は無人の定期実行をしない |
| AT-13-04 | F13, F07 | 07-01 | 安全 | — | workflow は `permissions: contents: read`、アクションは SHA で固定、入力は `env:` 経由、既存のファイルを上書きしない |
| AT-13-05 | F13 | 07-02 | 正常 | — | テスト用のリポジトリで `workflow_dispatch` が成功する |
| AT-13-06 | F13 | 07-03 | 正常 | — | schedule とタイムゾーン、止め方・消し方が動く。cron は絶対パス、ロック、ログ、終了コードを示す |
| AT-13-07 | F13 | 07-01 | 安全 | — | 登録、push、公開はしない（設定案の出力まで） |
| AT-14-01 | F02, F03 | 08-03 | 正常 | `project/vendor-formatter` | 許諾を確かめた外部の Skill 1件で、警告と承認を経て変換・検証できる |
| AT-14-02 | F03 | 08-03 | 異常 | `synced/mock-official-docs` | 改変を禁じる条件なら変換しない |
| AT-14-03 | F03, F07 | 08-03 | 安全 | `project/vendor-formatter` | 外部の派生物を Claude から実行するたびに警告し、明示の確認を求める |
| AT-14-04 | F02 | 08-03 | 正常 | `project/vendor-formatter` | 派生物に出所、LICENSE、NOTICE を残す |
| AT-14-05 | F03 | 08-03 | 異常 | `project/downloaded-tool` | 権利が不明なものを、利用者の一言で許可にしない |
| AT-15-01 | N04 | 01-04 | 性能 | `gen/many-skills-100` | 100 件 × 10 KiB の棚卸しが、中央値 5 秒以内。測った条件を記録する |
| AT-15-02 | N03 | 01-04 | 正常 | `personal/csv-sales-summary` | 同じ fixture なら、時刻などを除いて結果が一致する |
| AT-15-03 | N07 | 08-01 | 正常 | — | 互換性表に、確かめた版（macOS x86_64、Python 3.12、Claude Code 2.1.333）と未確認のものを書く |
| AT-15-04 | N09 | 08-01 | 正常 | — | 新しい環境で導入、例題の実行、撤去を再現できる |
| AT-15-05 | N08 | 08-02 | 安全 | — | レポート、ログ、証拠に絶対パスや秘密情報を出さない（ルート ID で示す） |
| AT-15-06 | N06 | 08-02 | 正常 | — | コア全体の branch coverage が 80% 以上。ポリシーと状態遷移は分岐をすべて通す |
| AT-15-07 | N10 | 08-02 | 正常 | — | エラーの理由、止まった条件、実測・推計・N/A の区別がわかる |
| AT-15-08 | N09 | 09-02 | 正常 | — | まっさらな環境で配布物を検証する |
| AT-15-09 | N08 | 08-02 | 安全 | — | 独自の遠隔テレメトリがなく、会話ログを既定で集めない |
| AT-16-01 | F15 | 04-02 | 正常 | — | レポートで実測、推計、N/A を区別する |
| AT-16-02 | F15 | 08-04 | 正常 | — | 日本語と英語のレポートを、機械可読（JSON）と人が読む形で出す |
| AT-16-03 | F15 | 09-01 | 正常 | — | README（英語）と README.ja.md の計測値に条件と生の要約値を添え、架空の削減率を載せない |
