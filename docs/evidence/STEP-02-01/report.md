# STEP 02-01 完了報告

```text
対象STEP：02-01 出所分類とユーザー申告
状態：PASS_PENDING_APPROVAL
実装範囲：出所の根拠の収集（同期 manifest の source、plugin.json の author、Skill 直下の LICENSE/NOTICE などの著作権者）、
          根拠だけからの判定（generated / enterprise_managed / official / third_party / unknown）、Scriptfy 自身と派生 Skill の除外、
          利用者の申告（self_authored / third_party / unknown。端末での対話だけ）、申告の台帳（ハッシュ連鎖・0600・ロック）、
          申告と根拠の照合（declared / declared_over_evidence / declaration_stale / declaration_conflict / not_assessable）、
          CLI（provenance、declare）、JSON スキーマ、fixture 分類表。
          権利・ライセンスの判定と操作別の承認（02-02）、Git remote の読み取り、実際の skill/scriptfy の確認（02-04）は対象外
追加・変更ファイル：changes.md を参照
検証環境：macOS 26.6.2 x86_64、Python 3.12.13、pytest 9.2.0、ruff 0.17.7（environment.json）
実行コマンドと終了コード：test-results.txt の D 節（pytest、ruff check、ruff format --check。すべて 0）
受入テスト結果：成功 16 / 全 16（AT-0201-01〜16）。テスト 246件を追加（全体で 550 passed、skip 0）
          実装前の実行は 6 ファイルすべてが ImportError で収集に失敗（実装前は 1 件も走らない）。
          14 種類のミューテーションをすべて検出（1回目で 14/14）
回帰テスト結果：既存のテストはすべて合格。期待値を変えたもの 5件（下記）。確かめる内容は減らしていない
セキュリティ検査結果：申告は /dev/tty だけから読む（制御端末がなければ走査より先に終了コード 3。パイプ・リダイレクトでは書かない）。
          台帳以外に書かない、provenance は何も作らない、走査するフォルダの中に台帳を置けない（2）。
          端末と表に出す根拠の文字列は制御文字・双方向書式文字をエスケープ。本文・説明は出さない。絶対パスは出さない
原本ハッシュ確認：tests/fixtures は FROZEN.sha256 と一致（105ファイル）。設計書 9aa727b1…、計画書 e191d59a…（変化なし）
実測値：fixture 全体（26 件）の provenance の JSON は 16 KiB 以下（AT-0201-14 で確認）。性能目標はこの STEP にない
残課題・制約・設計変更案：下記
証拠保存先：docs/evidence/STEP-02-01/
次STEPの前提：02-01 の承認
ユーザーへの承認依頼：STEP 02-01 の成果物と、下記「この STEP で決めたこと」。計画との食い違い 1 件の扱い（下記）
```

## 合格条件との対応

| 計画の合格条件 | 結果 | テスト |
|---|---|---|
| unknown は unknown のまま | 合格。根拠がなければ unknown / hold。保存場所（personal・project・追加ディレクトリ・同期・プラグイン）、本文、README の語句では変わらない。self_authored は申告からしか決まらない | AT-0201-02・03・07 |
| 同期 Skill は出所と保存場所を分ける | 合格。各記録に `storage`（scope・root_id）と `origin` が別にある。同期でも source が公式の値でなければ unknown | AT-0201-04 |
| 派生 Skill と Scriptfy 自身は対象外 | 合格。`exclusion: generated` / `scriptfy_self`、decision `excluded`、申告は拒否 | AT-0201-05・06 |
| 申告が公式の根拠と矛盾したら停止 | 合格。新しい申告は拒否（`official_evidence`、終了コード 3）、すでにある申告があとで矛盾したら `declaration_conflict` / `stop` | AT-0201-08 |
| 成果物: 出所モデル | `src/scriptfy/provenance.py`、`docs/specs/provenance.md`、`schemas/provenance.schema.json` | AT-0201-14 |
| 成果物: 登録・照合 | `src/scriptfy/declarations.py`、`declare.py`（`scriptfy declare`）、`provenance.assess` | AT-0201-07〜13 |
| 成果物: fixture 分類表 | `classification-table.md`（実際の出力から作成。カタログの `origin_detected` と 26 件すべて一致） | AT-0201-01 |
| 受入表 AT-03-01〜06 | 上の各行と classification-table.md | AT-0201-01〜10 |

## 実行した検証と、していないこと

実行した（test-results.txt）: 全体 550 件、ruff、fixture と設計書の凍結照合、ミューテーション 14 件（すべて検出）、擬似端末（pty）を使った `declare` の対話、制御端末のない子プロセス。

実行していない:
- 実際の利用者の Skill・実ホームの走査（テストはすべて一時 HOME の fixture コピー）。
- 実機の Claude Code での確認（Claude Code を使っていない）。同期の `source` の値（`anthropic`・`anthropic-example`）は 01-03 の実機照合で見た値で、この STEP では再確認していない。
- Docker（この STEP は生成コードを実行しない）。
- skill/scriptfy の実物に対する除外（実物は 02-04）。名前の規則を合成した Skill で確かめた。
- macOS 以外での `declare` の対話（`/dev/tty` と pty を使う。Linux でも動くはずだが未確認）。

## 回帰: 期待値を変えた既存のテスト（5件）

出力が仕様どおりに広がったための変更。確かめる内容は減らしていない。

| テスト | 変更 |
|---|---|
| `test_inventory_cli.py::test_json_contract_and_no_absolute_paths` | `not_collected` が `["origin","license_terms","git_remote","installed_plugin_metadata"]` に（license は読むようになり、読んでいない 3 つを明示） |
| `test_inventory_scopes.py::test_personal_skills_have_no_evidence_yet` | 同上の `not_collected` |
| `test_inventory_scopes.py::test_synced_bucket_is_recognised_read_only_with_manifest_source` | 同期 Skill の `evidence` に manifest のあと `license_file` が続く（著作権者つき）。manifest の値は同じ |
| `test_inventory_scopes.py::test_broken_or_missing_manifest_gives_no_evidence`、`test_ambiguous_or_untyped_manifest_entries_give_no_evidence` | `license_file` の根拠を除いて「manifest の根拠がない」ことを確かめる（`_without_license`） |
| `test_inventory_scopes.py::test_plugin_root_skills_are_namespaced_and_read_only` | plugin.json の作者 "Example Vendor" は、出さないテストから、`plugin_manifest` の根拠としてちょうど 1 回だけ出すテストへ。URL・版・ライセンスは引き続き出さない。**実装中に気づいて変えた（受入表を書いたときは 3 か所と見ていた）** |

ほかに `tests/schema_check.py` に `oneOf` の対応を足した（`evidence` の kind を `oneOf` で表したため。確認の厳しさは変えていない）。

## 計画との食い違い（ユーザーへの報告）

- **01-04 の report と計画 02-01:** 01-04 の report は「Scriptfy 自身の除外は 02-04」としていたが、計画の 02-01 の合格条件に「Scriptfy 自身は対象外」がある。**計画に従い 02-01 で実装した**（名前の規則。合成した Skill で確認）。02-04 では、実物の `skill/scriptfy` でこの規則が効くことを確かめる。

## この STEP で決めたこと（承認をお願いしたいもの）

1. **申告は skill_id と構成ハッシュに結びつく。** 自分の Skill を編集すると申告は `declaration_stale`（無視。detected に戻る）になり、再申告が必要。内容を戻せば再び有効。誤って別の内容に申告が効くのを防ぐため。
2. **第三者の根拠（LICENSE/NOTICE の著作権者、plugin.json の作者）がある Skill を self_authored と申告する場合（ユーザーの決定、開始時）:** 追加で `I hold the copyright` を入力させ、`evidence_overridden` に残す。照合は `declared_over_evidence` / `individual_review` / `rights_review_required: true`。02-02 では必ず個別確認。公式の根拠と矛盾する申告は常に停止。あとから根拠が増えた申告は `declaration_conflict`。
3. **Git の remote は読まない。** 読むには `git` を起動する必要があり、設定やフックの影響を受けるため。限界として `not_collected` に書く。
4. **著作権者の読み方は狭くした:** 行頭が `Copyright`（`(c)`・`©` か年が付くもの）、`©`、年が付く `(c)` の行。年のない `(c) 名前` は読まない（Apache の条文「(c) You must retain…」を著作権者と誤読しないため）。そのため mock-official-docs の著作権者は []。読み落とした場合は根拠なし（unknown 側）になり、危険側には倒れない。
5. **ライセンスファイルの名前:** 直下の LICENSE・LICENCE・COPYING・NOTICE・COPYRIGHT（拡張子 `.txt`・`.md`・`.rst`、`-MIT` などの接尾辞は可）。`LICENSE.MIT` のような名前とサブフォルダの中は読まない。先頭 64 KiB だけ読む。
6. **Scriptfy 自身の除外はフォルダ名・name・呼び出しの名前の接尾辞・プラグイン名のどれかが `scriptfy`（NFKC・大文字小文字を直す）。** 名前の主張だけでも除外する（安全側）。旧版の `scriptify`、`scriptfy-helper` は除外しない。
7. **`provenance` の JSON に `--output` は付けない。** 16 KiB を超えたら終了コード 8。`--skill-id`（複数可）で絞れる。
8. **台帳の連鎖は、同じ利用者に対する防御ではない**（うっかりや雑な書き換えを見つけるため。最後の記録を消す書き換えは見つからない）。`declare` が制御端末で聞くことと、台帳が信用できないときは申告をすべて使わないことで、プログラムが勝手に自作と申告する道を狭めた（設計 §7.3・§16。擬似端末を操作できるプログラムは防げない）。
9. **台帳が信用できない（invalid・insecure・rejected・unreadable）ときは、すべての Skill が `not_assessable`。** どの Skill に申告があるか確かめられないため。追記は終了コード 5 で何も書かない。
10. **`inventory` の出力に、著作権者と作者の文字列（ファイルの内容）が増えた。** 表と端末の対話にはエスケープして出す。本文と説明は出さない。
11. **official の判定は同期 manifest の `source` が `anthropic` または `anthropic-example` の完全一致**（Claude Code 2.1.333 の実機の値）。ほかの値は unknown（`synced_source_unrecognized`）。
12. **名前の違うファイルの扱い:** 除外された Skill への申告は、どの origin でも理由 `excluded` で拒否する。

## 残課題・制約

1. **根拠が読めなければ unknown になる**（年のない著作権の行、`LICENSE.MIT`、UTF-8 でないファイル、Git remote）。third_party を見逃すことはありうる。その場合の初期判断は hold（自動で変換しない）で、危険側には倒れないが、権利の判定（02-02）は根拠だけに頼れない。
2. **対話の確認は強い境界ではない**（決定 8）。擬似端末を操作できるプログラムは入力できる。実環境への適用や外部アクセスの承認は OS・Claude Code の権限と 02-02 の承認ゲートでも守る。
3. **同期 manifest の構造は公式資料にない実機の構造**（01-03 から変わらず）。`source` の値が増えたら、officially として扱うかを決め直す。
4. **`declare` のテストは macOS だけで確認**（pty）。ほかの OS は 08-01 で確かめる。
5. **引き継ぎ（変化なし）:** 同期 Skill の変化の扱い（G5・F14）、README（未回答）、実機での要約の大きさ。

## 次の STEP

02-02（権利判定と操作別承認ゲート）は、02-01 が承認されてから。この STEP では開始していない。コミットもしていない（承認待ち）。
