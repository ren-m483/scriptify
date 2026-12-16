# Scriptfy 開発ステータス台帳

状態の定義（実装計画 §3.2）: `NOT_STARTED / IN_PROGRESS / PASS_PENDING_APPROVAL / APPROVED / FAILED / BLOCKED`
承認者の確認後だけ `APPROVED` にする。未承認の STEP が前提になる後続の工程は開始しない。

最終更新: 2026-12-16（STEP 03-01 承認）

| STEP | 名称 | 依存先 | 状態 | 実施日 | 証拠パス | 残課題 | 承認者 |
|---|---|---|---|---|---|---|---|
| 00-01 | 公式仕様・既存OSS・対象環境の調査 | — | APPROVED | 2026-12-14 | docs/evidence/STEP-00-01/ | 承認後に追加で実施: /skills の実機照合（skills-realcheck.md）。iCloud は D-7 で受容。Docker は D-8 で更新を決定 | ユーザー（2026-12-14） |
| 00-02 | リポジトリと最小品質基盤 | 00-01 | APPROVED | 2026-12-14 | docs/evidence/STEP-00-02/ | 引き継ぎ: README がない（前倒しするかは未回答）、CI なし、カバレッジ計測なし | ユーザー（2026-12-14） |
| 00-03 | テストfixtureと安全方針の確定 | 00-02 | APPROVED | 2026-12-15 | docs/evidence/STEP-00-03/ | 引き継ぎ: 05-01・06-01 の fixture は未作成、README（未回答）、CI、カバレッジ、イメージ取得は 03-04 で別途承認 | ユーザー（2026-12-15） |
| 01-01 | 明示ルートのSkill検出 | 00-03 | APPROVED | 2026-12-15 | docs/evidence/STEP-01-01/ | AT-01-01 の名前・説明・ファイル一覧は 01-02 へ引き継ぎ（承認済み）。YAML の読み方は PyYAML に決定（01-02） | ユーザー（2026-12-15） |
| 01-02 | frontmatter・ハッシュ・安全なファイル列挙 | 01-01 | APPROVED | 2026-12-15 | docs/evidence/STEP-01-02/ | AT-01-01 の残りも合格。出力が 16 KiB に届きやすい（23件で 13,560 バイト。01-04 で要約・保存を提案）。Claude Code の frontmatter の読み方は未確認（01-03 で照合） | ユーザー（2026-12-15） |
| 01-03 | personal/project・同期/プラグインの認識 | 01-02 | APPROVED | 2026-12-15 | docs/evidence/STEP-01-03/ | 実機照合 16/16 一致。Claude Code は起動のたびに同期 Skill を書き換える（G5・F14 の扱いを後の STEP で決める）。実機の出力は 37 KB で --output が必須 | ユーザー（2026-12-15） |
| 01-04 | 一覧表示と棚卸し品質検証 | 01-03 | APPROVED | 2026-12-15 | docs/evidence/STEP-01-04/ | 受入 11/11。100件の中央値 0.227 秒。**テストの不具合で実ホームを読み取った事故あり（report.md。修正・ガード追加済み）**。実機での要約の大きさは未測定 | ユーザー（2026-12-15） |
| 02-01 | 出所分類とユーザー申告 | 01-04 | APPROVED | 2026-12-15 | docs/evidence/STEP-02-01/ | 受入 16/16、550 passed、ミューテーション 14/14。引き継ぎ: 根拠が読めないと unknown 側（Git remote は読まない）、対話の確認は強い境界ではない、`declare` の pty テストは macOS のみ。計画との食い違い 1 件（Scriptfy 自身の除外を 02-01 で実装。report.md） | ユーザー（2026-12-15） |
| 02-02 | 権利判定と操作別承認ゲート | 02-01 | APPROVED | 2026-12-15 | docs/evidence/STEP-02-02/ | 受入 23/23、788 passed、ミューテーション 23/23。引き継ぎ: ライセンスの認識は既知の許容的 5 種類だけ（ほかは unknown で止まる）、利用規約・Git remote・組織ポリシーは読まない、対話の確認は強い境界ではない、`plan_hash`・`candidate_hash` を作る処理は 03 以降、`approve` の pty テストは macOS のみ。report.md の「この STEP で決めたこと」1〜12 は承認済み | ユーザー（2026-12-15） |
| 02-03 | 処理分解・A/B/C/D判定・変換順位 | 02-02 | APPROVED | 2026-12-15 | docs/evidence/STEP-02-03/ | 受入 21/21（AT-05-01〜07 を含む）、1090 passed、ミューテーション 26/27（1 件は同値の変異）。引き継ぎ: 分析の質は分析者次第（合成例だけで確認。実際の Claude の分析は 02-04 以降）、人の確認の記録がない、頻度の言葉の対応と点数の帯は設計の初期案のまま。report.md の「この STEP で決めたこと」1〜11 を承認済み | |
| 02-04 | Claude Codeから棚卸し・分析を起動（v0.1） | 02-03 | APPROVED | 2026-12-15 | docs/evidence/STEP-02-04/ | 1201 passed、ミューテーション 30/31（1 件は二重の防御による同値）、実機 E2E 6 回（1.146 USD）。E2E でヒアドキュメント渡しが Claude Code の安全検査に拒否され、Write 経由に変更。凡例の修正後の E2E は未再実行。引き継ぎ: 実際の利用者の Skill では未確認（停止点 v0.1 の (a)/(b) を利用者が決める）、Skill の指示の遵守は Claude 次第、分析の質は 1 件・1 モデルだけ。report.md「この STEP で決めたこと」1〜8 を承認（2026-12-15）。停止点 v0.1 は (a) 合成 fixture での確認を停止点の確認とみなして 03-01 へ進む（変換対象候補は csv-sales-summary の 1 件）と決定 | |
| 03-01 | 最初の変換計画とベースライン凍結 | 02-04 | APPROVED | 2026-12-15 | docs/evidence/STEP-03-01/ | 受入 20/20（AT-05-08〜10 を含む）、1449 passed、ミューテーション 30/30（最初は 26、生存 4 件にテストを追加）。plan check/freeze/verify と approve --plan を追加。**利用者の端末での承認による実際の凍結は未実施**（03-02 の前に行う）、元 Skill は実行していない（04-01・04-02）。引き継ぎ: 計画の内容は Claude が書いた（利用者の確認）、R10 の検証 K01・K02 は 03-03・03-04 で実装、R04 の生成側ケースが 1 件・region 空欄のケースなし、独立ケースの ID に名前の手がかり。report.md「この STEP で決めたこと」1〜10 も承認 | ユーザー（2026-12-16） |
| 03-02 | Python候補生成と実行契約 | 03-01 | NOT_STARTED | | | | |
| 03-03 | 静的セキュリティ検査 | 03-02 | NOT_STARTED | | | | |
| 03-04 | 隔離ランナーの構築・スクリプト単体実行 | 03-03 | NOT_STARTED | | | Docker は 4.102.0 / 29.10.1 に更新済み。CLI を止めてもコンテナは止まらないので、時間切れ時は docker kill / rm -f で止める（docker-update.md §3） | |
| 04-01 | 元版との回帰・品質検証 | 03-04 | NOT_STARTED | | | | |
| 04-02 | 計測アダプターと比較ベンチマーク | 04-01 | NOT_STARTED | | | usage のフィールドは公式に書かれていない。`--bare` は API キーが前提 | |
| 04-03 | 別名Skillの適用・競合対策 | 04-02 | NOT_STARTED | | | `-scriptfy` を付けると64文字を超える場合がある | |
| 04-04 | 復元・変更検知・失敗時停止 | 04-03 | NOT_STARTED | | | | |
| 04-05 | 自作Skill 1件で実機E2E（v0.2） | 04-04 | NOT_STARTED | | | | |
| 05-01 | 既存スクリプトの安全な再利用 | 04-05 | NOT_STARTED | | | | |
| 05-02 | POSIX Shell変換 | 05-01 | NOT_STARTED | | | ShellCheck が未導入 | |
| 05-03 | AI判断を残すハイブリッド（v0.3） | 05-02 | NOT_STARTED | | | | |
| 06-01 | ローカルWeb fixtureによるブラウザ変換 | 05-03 | NOT_STARTED | | | | |
| 06-02 | 許可された公開Webの読み取り（v0.4） | 06-01 | NOT_STARTED | | | | |
| 07-01 | 自動化適格性判定とworkflow生成 | 06-02 | NOT_STARTED | | | | |
| 07-02 | テストリポジトリで手動GitHub Actions | 07-01 | NOT_STARTED | | | | |
| 07-03 | スケジュールとcronの検証（v0.5） | 07-02 | NOT_STARTED | | | schedule のタイムゾーン指定は要約でしか確認していない | |
| 08-01 | 環境互換性・インストール/アンインストール | 07-03 | NOT_STARTED | | | Linux と arm64 の実機がない | |
| 08-02 | セキュリティ総合レビュー | 08-01 | NOT_STARTED | | | | |
| 08-03 | 許諾確認済み外部Skill 1件で検証 | 08-02 | NOT_STARTED | | | | |
| 08-04 | リリース候補の総合E2Eと運用改善 | 08-03 | NOT_STARTED | | | | |
| 09-01 | 公開ドキュメント・名称・ライセンス | 08-04 | NOT_STARTED | | | リポジトリ名 scriptify と製品名 Scriptfy が一致しない。商標は未調査 | |
| 09-02 | クリーン環境で配布物検証 | 09-01 | NOT_STARTED | | | | |
| 09-03 | ユーザー承認後のGitHub公開 | 09-02 | NOT_STARTED | | | | |

合計: 35 STEP（APPROVED 12、NOT_STARTED 23）

## 決定事項ログ

| 日付 | 決定 | 根拠 | 状態 |
|---|---|---|---|
| 2026-12-15 | STEP 02-04 を PASS_PENDING_APPROVAL にする。報告の「この STEP で決めたこと」1〜8 と、停止点 v0.1 の (a)/(b) の承認待ち。計画・設計の矛盾は見つからなかった。実機 E2E は利用者の承認のもとで 6 回（当初 4 回＋ヒアドキュメントの失敗後の再実行 2 回）、合計 1.146 USD | 受入 20/20（AT-0204-18 は E2E の 6 回目で合格）、1201 passed、ミューテーション 30/31 | 承認待ち |
| 2026-12-16 | STEP 03-01 を APPROVED にする。report.md「この STEP で決めたこと」1〜10 もこのまま採用。元 Skill の実行を 04-01・04-02 に回す扱い（決定 5）を承認。利用者の端末での承認による実際の凍結は、03-02 の開始前に行う | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | STEP 03-01 を PASS_PENDING_APPROVAL にする。報告の「この STEP で決めたこと」1〜10 の承認待ち。計画・設計の矛盾は見つからなかった。元 Skill の実行は計画の合格条件を「テスト領域のみ・承認済み」と読み、実測は 04-01・04-02 に回した（決定 5） | 受入 20/20、1449 passed、ミューテーション 30/30 | 承認待ち |
| 2026-12-15 | STEP 03-01 を開始する | ユーザー指示 | 実施 |
| 2026-12-15 | STEP 02-04 を承認する。停止点 v0.1 は (a)（合成 fixture での確認を停止点の確認とみなし、03-01 へ進む。変換対象候補は csv-sales-summary の 1 件）。実際の自作 Skill での棚卸しは行わない | ユーザー指示「承認して (a) で進む」 | 実施（コミットは未実施・承認待ち）。03-01 は未開始 |
| 2026-12-15 | STEP 02-04 を開始する | ユーザー指示 | 実施 |
| 2026-12-15 | STEP 02-03 を PASS_PENDING_APPROVAL にする。報告の「この STEP で決めたこと」1〜11 を利用者が承認した（承認前の記録: PASS_PENDING_APPROVAL）。計画・設計の矛盾は見つからなかった。分析は Claude が行い Scriptfy は検証するだけ（本文を読まず AI を呼ばない）、設計 §8.1 の「C: 変換利益が小さい」は型でなく点数の区分 hold で表した | 受入 21/21、1090 passed、ミューテーション 26/27 | 承認済み |
| 2026-12-15 | STEP 02-03 を開始する | ユーザー指示 | 実施 |
| 2026-12-15 | STEP 02-02 を APPROVED にする。report.md「この STEP で決めたこと」1〜12 もこのまま採用。`plan_hash`・`candidate_hash` を作る処理は 03 以降とし、それまで `approve` は null で記録する | ユーザー承認 | 決定 |
| 2026-12-15 | STEP 02-02 を PASS_PENDING_APPROVAL にする。報告の「この STEP で決めたこと」1〜12 の承認待ち。計画・設計の矛盾は見つからなかった。`plan_hash`・`candidate_hash` を作る処理は 03 以降のため、`approve` は今は null で記録し、`convert` の承認は作れない（8） | 受入 23/23、788 passed、ミューテーション 23/23 | 承認待ち |
| 2026-12-15 | STEP 02-02 を開始する | ユーザー指示 | 実施 |
| 2026-12-15 | STEP 02-01 を APPROVED にする。report.md「この STEP で決めたこと」1〜12 もこのまま採用。Scriptfy 自身の除外を 02-01 で実装したこと（01-04 の report との食い違い）も承認 | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | STEP 02-01 を PASS_PENDING_APPROVAL にする。報告の「この STEP で決めたこと」1〜12 の承認待ち。Scriptfy 自身の除外は、01-04 の report（02-04）ではなく計画 02-01 に従い今回実装した | 受入 16/16、550 passed | 承認待ち |
| 2026-12-15 | STEP 02-01 を開始する。LICENSE/NOTICE の著作権者や plugin.json の作者（第三者の根拠）があるSkillに「自作」の申告があった場合は、別の文言での追加確認を求めたうえで許可し、「根拠を上書きした」と記録する（後の権利判定では必ず個別確認）。公式の根拠と矛盾する申告は、計画どおり常に停止 | ユーザーが選択（02-01 の開始時） | 決定 |
| 2026-12-15 | STEP 01-04 を APPROVED にする（444c2d4）。report.md「この STEP で決めたこと」1〜8 もこのまま採用。これで Phase 01（棚卸し）の 4 STEP がそろう | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | STEP 01-04 を実施し PASS_PENDING_APPROVAL にする。inventory の表（既定）、status（要約だけ・保存なし）、要約の項目、派生 Skill の判定、性能（100件で中央値 0.227 秒）。report.md「この STEP で決めたこと」1〜8 の承認を求める | docs/evidence/STEP-01-04/report.md | 承認 |
| 2026-12-15 | **事故:** STEP 01-04 の安全のテストが `monkeypatch.undo()` のあとに `HOME` を読み、実際のホームフォルダのファイルを読み取ってハッシュにした（書き込み・保存・出力なし。`~/Desktop` の下で止まり、プロセスを止めた）。テストを直し、`snapshot` に実ホームを読まないガードを加えた | docs/evidence/STEP-01-04/report.md「事故の報告」 | 報告済み・修正済み |
| 2026-12-15 | `scriptfy status` は「棚卸しの要約」（同じルートの指定で走査し、件数・重複・不完全・警告・網羅だけを表と JSON で出す。何も保存しない） | ユーザーが選択（01-04 の開始時） | 決定 |
| 2026-12-15 | AT-01-11 の派生 Skill は `scriptfy.manifest.json` で判定し、壊れていても変換の対象から外す。名前が `-scriptfy` で終わるだけなら警告 | ユーザーが選択（01-04 の開始時） | 決定 |
| 2026-12-15 | STEP 01-03 を APPROVED にする（4e7c768）。report.md 残課題 4 の決めごと（manifest の上限 1 MiB、壊れた frontmatter の呼び出しの名前は null など）もこのまま採用 | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | STEP 01-03 を実施し PASS_PENDING_APPROVAL にする。同期バケット・`--add-dir`・`--plugin-root`、競合と優先順位、調べていないスコープの一覧、照合の道具と手順、互換性表（docs/specs/compatibility.md） | docs/evidence/STEP-01-03/report.md | 承認 |
| 2026-12-15 | AT-01-12 のうち「16 KiB を超える分はファイルに保存する」を 01-04 から 01-03 へ前倒しし、`--output FILE` を実装する。要約の設計と表の出力は 01-04 のまま | 同期 Skill を認識すると fixture の出力が 16 KiB を超え、既存の CLI のテストが終了コード 8 になるため。ユーザーが「ファイル保存を前倒し」を選択 | 承認 |
| 2026-12-15 | 同期とプラグインの Skill も personal と同じ方法で読む（frontmatter、ファイル一覧、構成ハッシュ。実行せず、モデルに渡さず、書き込まない）。ADR 0001 §3 の「manifest と最小限のメタデータ」の解釈 | カタログの期待値（frontmatter・警告）と、競合・変更の検出に必要。ユーザーが選択 | 承認 |
| 2026-12-15 | 実機照合（`~/.claude/skills` の読み取り専用の棚卸しと、Claude Code の1回の起動）を行う | ユーザーの許可。docs/evidence/STEP-01-03/realcheck.md | 承認 |
| 2026-12-15 | STEP 01-02 を APPROVED にする（ab6232d）。report.md 残課題 3 の決めごと（空の frontmatter、ハードリンクは警告、broad_allowed_tools の範囲など）もこのまま採用 | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | STEP 01-02 を実施し PASS_PENDING_APPROVAL にする。frontmatter は PyYAML のイベントから自前で組み立て（型変換・別名・タグなし）、構成ハッシュ v1（docs/specs/inventory.md）、JSON Schema（schemas/inventory.schema.json） | docs/evidence/STEP-01-02/report.md | 承認 |
| 2026-12-15 | 実行時の依存に PyYAML 6.0.5（MIT、依存なし）を加える。版とハッシュを固定し、wheel だけを venv に導入。自前のパーサーは採らない | ユーザーが「PyYAML を使う」を選択。docs/evidence/STEP-01-02/yaml-decision.md | 承認 |
| 2026-12-15 | STEP 01-01 を APPROVED にする。受入表 AT-01-01 の担当を 01-01（skill_id・スコープ）と 01-02（名前・説明・ファイル一覧）に分ける（期待結果は不変） | ユーザーの「承認する」 | 承認 |
| 2026-12-15 | STEP 01-01 を実施し PASS_PENDING_APPROVAL にする。CLI は `scriptfy inventory --personal-root DIR --project-root DIR --format json`。ルートが1つでも走査できなければ終了コード 2、表の出力と 16 KiB を超える出力は終了コード 8（未対応）。この STEP では何も保存しない | docs/evidence/STEP-01-01/report.md | 承認 |
| 2026-12-15 | 受入表 AT-01-01 の「名前・説明・ファイル一覧」を 01-02 で確かめるよう分けることを提案（計画では 01-02 の作業）。凍結した受入表はまだ変えていない | docs/evidence/STEP-01-01/report.md 残課題 1 | **承認**（受入表に反映済み） |
| 2026-12-15 | STEP 00-03 を APPROVED にする。ADR 0002 §6 の閾値（[提案] の値を含む）と §7 の隔離方式を承認。コンテナイメージの取得は 03-04 の開始時に別途承認を得る | ユーザーの「承認します」 | 承認 |
| 2026-12-15 | ADR 0002（テスト方針・脅威モデル・閾値・隔離方式）を提案。fixture と受入表（140件）は凍結 | docs/decisions/0002-test-policy.md、docs/acceptance-matrix.md | **承認**（閾値・隔離方式を含む） |
| 2026-12-15 | fixture は `.claude` ではなく `dot-claude` の名前で保存する。Claude Code がサブディレクトリの `.claude/skills/` を自動で読み込むため（脅威 T-02）。pytest の収集・ruff の整形からも外す | ADR 0002 §2・§5 | 実施 |
| 2026-12-15 | ADR 0001 §2.4 の訂正: 派生名が 64 文字を超えるのは元の名前が 55 文字を超える場合（「56文字」は誤り） | ADR 0002 §8 | 訂正済み |
| 2026-12-14 | ADR 0001（環境・範囲）。§3 読み書きの範囲、§4 v0.1/v0.2 の範囲を含む | docs/decisions/0001-environment-and-scope.md、ユーザーの「承認する」 | 承認 |
| 2026-12-14 | STEP 00-01 を APPROVED にする | ユーザーの「承認する」 | 承認 |
| 2026-12-14 | D-5 GitHub（ren-m483/scriptify）への push を解禁する。実装計画の 00-02「GitHub公開の禁止」を、ユーザーの判断で変更 | ユーザーの「もうプッシュしていいよ」 | 決定（初回の push の内容は最終確認待ち） |
| 2026-12-14 | D-6 旧版は履歴ごと削除する。新しい1コミットで main を force push して置き換える（置き換え前の main は d82a491、13コミット） | ユーザーが「履歴ごと置き換え」を選択 | 決定 |
| 2026-12-14 | D-9 公開コミットの作成者は ren-webstep <support@ren-webstep.com>。このリポジトリのローカル設定にだけ指定する | ユーザーが選択（綴りは DNS で確認） | 決定 |
| 2026-12-14 | STEP 00-02 のうち「ローカルリポジトリの作成と初回の push」だけを、ユーザーの指示で前倒しする（`git init`、`.gitignore` に .DS_Store、docs/ のみ）。pyproject、CLI、venv などは 00-02 の承認後に行う | D-5・D-6 | 実施 |
| 2026-12-14 | D-7 作業場所は iCloud の内側（~/Documents/Scriptfy）のままでよい | ユーザーの「内側でいい」 | **廃止**（D-11 で置き換え） |
| 2026-12-14 | D-8 Docker Desktop を更新する。データは退避しない | ユーザーの「更新してほしい」と「そのまま更新」 | **完了**: 4.102.0 / Engine 29.10.1 に更新。データは件数で引き継ぎを確認。隔離オプションも実機で確認済み（docs/evidence/STEP-00-01/docker-update.md） |
| 2026-12-14 | 初回の push（force）を実施。main は d82a491 から 4cfacda（1コミット）に置き換わり、旧 test.yml も消えた | git push の結果 | 完了 |
| 2026-12-14 | D-10 開発用の venv は ~/.venvs/scriptfy（リポジトリと iCloud の外）に置く。iCloud が付ける hidden フラグで、リポジトリ内の .venv の editable install が壊れたため | docs/evidence/STEP-00-02/test-results.txt の D 節 | 確定（00-02 の承認） |
| 2026-12-14 | STEP 00-02 を APPROVED にする | ユーザーの「承認します」 | 承認 |
| 2026-12-14 | D-11 リポジトリを iCloud の外の ~/Projects/Scriptfy に移した（D-7 は廃止）。移動は同じボリューム内の mv。iCloud が付けた hidden フラグ（27件）を外し、venv の editable install を入れ直して、23 passed・lint 合格を確認 | ユーザーの「iCloud外に移しましょう」 | 完了 |
| 2026-12-14 | /skills の実機照合を前倒しで実施（init イベントで 64件を確認） | docs/evidence/STEP-00-01/skills-realcheck.md | 完了 |
| 2026-12-14 | D-1 旧 scriptify はすべて削除し、Scriptfy を新しい Skill として作り直す | ユーザー回答 | 決定 |
| 2026-12-14 | D-2 Git は旧 scriptify のリポジトリ（ren-m483/scriptify）を、中身をすべて削除したうえで使う | ユーザー回答 | 決定（手順は 00-02 で） |
| 2026-12-14 | D-3 検証に使う Python は 3.12 | ユーザー回答 | 決定 |
| 2026-12-14 | D-4 設計文書を docs/ 配下へ移した | ユーザーが実施。ハッシュは一致 | 完了 |
