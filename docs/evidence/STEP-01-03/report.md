# STEP 01-03 完了報告

```text
対象STEP：01-03 personal/project・同期/プラグインの認識
状態：PASS_PENDING_APPROVAL
実装範囲：同期バケットの認識（manifest の source を出所の根拠に記録、.staging の除外）、--add-dir、--plugin-root、
          呼び出しの名前、同名の競合と Claude Code の優先順位、調べていないスコープの一覧、
          --output（16 KiB を超える出力のファイル保存。ユーザーの決定で 01-04 から前倒し）、
          Claude Code の一覧との照合の道具（scriptfy.crosscheck）と手順書、互換性表。
          enterprise・nested・project の親ディレクトリ・bundled・MCP・インストール済みプラグインの探索は対象外（出力に明記）。
          表の出力と要約の設計は 01-04、出所の判定は 02-01
追加・変更ファイル：changes.md を参照
検証環境：macOS 26.6.2 x86_64、Python 3.12.13、pytest 9.2.0、ruff 0.17.7、Claude Code 2.1.333（environment.json）
実行コマンドと終了コード：test-results.txt の G 節（pytest、ruff check、ruff format --check、pip check、設計文書のハッシュ、fixture の凍結照合。すべて 0）
受入テスト結果：成功 14 / 全 14（AT-0103-01〜14）。テスト 74件を追加し、全体で 269 passed、skip 0
          実装前に失敗することを確認（B 節。新しいテストで実装前に合格したものなし）。
          32種類のミューテーションのうち 30種類を検出し、残り2種類はテストを足して検出（D 節）
回帰テスト結果：既存のテストはすべて合格。期待値を新しい出力に合わせたもの（同期の認識、項目の並び、件数、
          16 KiB を超えるため --output を使う形）は acceptance.md の AT-0103-14 に列挙。確かめる内容は減らしていない
セキュリティ検査結果：走査が開いた・調べたパスをすべて記録し、指定したルートの外（~/.claude/plugins、settings.json、
          nested の .claude、.claude/commands の中身）に触れないことを確認。synced・manifest・plugin.json・skills の symlink をたどらない。
          --output は既存のファイル・symlink を上書きせず、走査するフォルダの中には書かない
原本ハッシュ確認：fixture は棚卸しの前後で不変。tests/fixtures は FROZEN.sha256 と一致（105ファイル）。設計書 9aa727b1…、計画書 e191d59a…（変化なし）。
          実機の ~/.claude/skills は、2回の棚卸しとも前後で完全に一致（425 項目・673 項目）
実測値：fixture の personal＋project＋plugin で全体 18,908 バイト、要約 1,600 バイト。実機（personal 1件＋同期 15件）で全体 37,781 バイト、
          要約 1,242 バイト。実機照合の Claude Code の費用 0.0096 USD（推定値）
残課題・制約・設計変更案：下記
証拠保存先：docs/evidence/STEP-01-03/
次STEPの前提：01-03 の承認
ユーザーへの承認依頼：STEP 01-03 の成果物（--output の前倒し、同期・プラグインを personal と同じ方法で読むこと、を含む）
```

## 受入表のケースとの対応

| 受入表 | この STEP のテスト | 結果 |
|---|---|---|
| AT-01-03（同名の2件を両方列挙し、競合と優先順位を示す） | AT-0103-01、02 | 合格（personal が `runs`、project が `shadowed`。決められない場合は `unknown` で、片方を選ばない） |
| AT-01-08（`synced/<bucket>/`、manifest の `source`、`.staging` の除外、書き込みなし） | AT-0103-03、04 | 合格（fixture と実機の両方） |
| AT-01-09（指定したプラグインの Skill を `plugin:skill` の名前で読み取り専用で認識） | AT-0103-05、06 | 合格 |
| AT-01-12 のうち「超える分はファイルに保存する」（01-04 から前倒し） | AT-0103-09、10 | 合格。stdout の要約の設計と表の出力は 01-04 |
| 計画の合格条件「同名Skillが混同されない」 | AT-0103-01、02 | 合格（`skill_id` は別、`same_name_candidates` で相互に参照） |
| 計画の合格条件「未走査を『存在なし』と表示しない」 | AT-0103-04、06〜08 | 合格（未走査は `coverage.not_scanned`、調べていないスコープは `coverage.scopes_not_checked` に毎回書く） |
| 計画の合格条件「実機照合はユーザー許可後に限定し、実ファイル変更ゼロ」 | AT-0103-11、13 | 合格（許可を得てから実施。Scriptfy の前後で完全に一致） |
| 計画の成果物「探索範囲レポート」 | 出力の `roots`・`coverage`・`scopes_not_checked` と、realcheck.md | 作成 |
| 計画の成果物「互換性表」 | `docs/specs/compatibility.md` | 作成 |
| 計画の成果物「ルート別テスト」 | test_inventory_scopes.py ほか | 作成 |

## 残課題・制約・設計変更案

1. **Claude Code は起動のたびに同期 Skill を書き換える（実機で確認）。** 照合の手順は「Claude Code を起動してから棚卸し」に直した。後の STEP への影響: ベンチマーク（04-02）などで Claude Code を起動すると、同期 Skill の構成ハッシュが変わりうる。「原本が変わっていない」の確認（G5）と、変更の検出（F14）では、同期 Skill の変化を「Claude Code の同期による変化」として分けて扱う必要がある。設計書には書かれていないので、該当する STEP で扱いを決めたい。
2. **実機の出力は 16 KiB を大きく超える**（37,781 バイト）。`--output` がないと実際には使えない。01-04 の「制限付き出力」で、要約の項目（今は件数・ルート・網羅）を見直したい。
3. **公式資料に書かれていない構造に依存している:** 同期の `<bucket>/` と manifest、init イベントの `skills`。2.1.333 では STEP 00-01 のときと同じだった。版が上がったら照合の手順で確かめる。
4. **この STEP で決めたこと（記録。必要なら見直す）:**
   - manifest（同期・プラグイン）の大きさの上限を 1 MiB にした（ADR 0002 §6 に値がない）。
   - 競合の判定では、`name` がフォルダ名と違うとき、フォルダ名も名前に数える（公式資料の要約による。本文では未確認）。
   - `missing`・`unreadable` の Skill は Claude Code が読み込めないので、競合に数えない。
   - 壊れた frontmatter の Skill の呼び出しの名前は `null`（ADR 0001 §2.4 は「フィールドなしで読み込まれる」とするが、Scriptfy と Claude Code の「壊れている」の判定が同じか分からないため推測しない）。
   - `--output` の保存先が、プロジェクトのフォルダの中でも `.claude/skills` の外なら許す。
   - `coverage.status` の `complete` は「指定したルートを走査しきった」という意味のまま（調べていないスコープは別の項目に書く）。
5. **実機で確かめていないもの:** project・`--add-dir`・`--plugin-root` の照合（実環境に project の Skill がなく、プラグインのキャッシュは総当たりしない方針のため）。接頭辞のない 24 件（bundled などと推定）の出所。
6. **引き継ぎ（変化なし）:** README を前倒しするか（未回答）、CI、カバレッジ（08-02）、コンテナイメージの取得（03-04 で別途承認）。

## 承認（2026-12-15）

```text
状態：APPROVED（承認者：ユーザー、「承認します」）
承認の範囲：STEP 01-03 の成果物一式（4e7c768）。--output の前倒し、同期・プラグインを personal と同じ方法で読むこと、
          AT-01-12 の担当の分割、残課題 4 の決めごとを含む
引き継ぎ：Claude Code の同期による同期 Skill の変化の扱い（G5・F14 に関わる STEP で決める）、要約の項目の見直し（01-04）、
          README を前倒しするか（未回答）、CI、カバレッジ（08-02）、コンテナイメージの取得（03-04 で別途承認）
次STEP：01-04（一覧表示と棚卸し品質検証）。開始はユーザーの指示を待つ
```
