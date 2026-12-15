# YAML の読み方の決定（STEP 01-02、2026-12-15）

**決定:** PyYAML 6.0.5 を実行時の依存に加える（ユーザーが選択）。版を `==` で固定し、開発環境は `requirements-dev.lock` のハッシュを確かめて入れる。

## 比べたもの

| 案 | 長所 | 短所 |
|---|---|---|
| **PyYAML（採用）** | YAML の文法の解釈を成熟したライブラリに任せられる。Claude Code が読める frontmatter を Scriptfy だけが「壊れている」と判定するおそれが小さい | 外部の依存が1つ増える。最近、資源を使い切る脆弱性の修正が続いている（下記） |
| 必要な範囲だけ自前で書く | 依存ゼロ。外部コードの心配がない | 作る量が多い。YAML の一部しか読めず、Claude Code の読み方と食い違うおそれ |
| ruamel.yaml / strictyaml | 重複キーを標準で拒否する | この環境向けの wheel がない（ソースからのビルドが必要）。strictyaml は 2023-03 から更新がなく、さらに依存がある |

## PyYAML の確認（一次資料、2026-12-15 取得）

| 項目 | 結果 | 出どころ |
|---|---|---|
| 版 | 6.0.5（2026-12-15 公開）。前は 6.0.4（2026-11-20）、6.0.3（2025-09-25） | PyPI の JSON API、GitHub Releases（yaml/pyyaml） |
| ライセンス | MIT（wheel 内の `licenses/LICENSE` と METADATA で確認） | インストールした wheel |
| 依存 | なし（`Requires-Dist` なし） | PyPI、METADATA |
| 入れたファイル | `pyyaml-6.0.5-cp312-cp312-macosx_10_15_x86_64.whl`（SHA-256 `0fffddba0026fe4e…`、ロックファイルのハッシュと一致して導入） | pip の `--require-hashes` |
| 導入の方法 | `--require-hashes --only-binary=:all:`（ソースからのビルド＝セットアップ用コードの実行をしない）。venv（`~/.venvs/scriptfy`）の中だけ | — |
| 最近の修正 | 6.0.5: base60 の整数の解析を制限（CVE-2026-142207）、6.0.4 のマージキーの退行を修正。6.0.4: マージキーの指数的な展開を修正、libyaml 0.2.6 の再帰制御 | GitHub Releases の本文 |

## 脆弱性の経路を通らない使い方

- `yaml.parse`（イベントの列）だけを使い、値は Scriptfy が自分で組み立てる。PyYAML のコンストラクター（`safe_load` を含む）は使わない。値はすべて文字列のままで、整数（base60 を含む）・日付・真偽値への変換が起きない。
- マージキー（`<<`）は展開しない（ただのキーの文字列として扱う）。別名・アンカー・明示的なタグは `invalid_yaml` として拒否する。
- 重複キーはどの深さでも拒否する（PyYAML の既定は黙って後勝ち）。
- 入れ子が 10 を超えた時点で読むのをやめる。入力は SKILL.md の上限（256 KiB）以内だけ。
- C 拡張（libyaml）は使わず、純粋な Python のパーサー（`yaml.BaseLoader`）を使う。

## Claude Code の読み方（未確認）

インストール済みの Claude Code 2.1.333 の実行ファイルを読み取り専用で調べたところ、2つの YAML ライブラリ（`yaml` と `js-yaml`）の重複キーのエラー文が両方とも含まれていた。Claude Code も重複キーをエラーにしている可能性が高いが、**frontmatter にどちらのライブラリを使っているか、YAML 1.1 と 1.2 のどちらの規則かは確認できていない [未確認]**。そのため、Scriptfy の判定と Claude Code の読み方が食い違う場合がある（たとえば BOM 付きのファイル、閉じていない frontmatter）。棚卸しでは、frontmatter に問題があっても Skill を「存在する」と報告し、黙って落とさない。
