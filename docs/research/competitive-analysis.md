# 先行OSS・競合比較（STEP 00-01）

- **調査日:** 2026-12-14
- **方法:** `gh search repos` と `gh api repos/<repo>` によるメタデータとREADME冒頭の読み取り、PyPI / npm の公開APIへの名前照会。
- **限界:** すべてREADMEの記載とリポジトリのメタデータに基づく。**コードは読んでおらず、インストールも動作確認もしていない。** 機能を完全に把握したとはみなさない（設計 §1.4）。スター数と日付は調査時点の値。

## 1. 設計書に挙がっていた候補

| 候補 | 実在 | リポジトリ | ライセンス | 言語 | 作成 / 最終push | 機能（README記載） | Scriptfyとの重なり |
|---|---|---|---|---|---|---|---|
| calcifier | ○ | trailofbits/calcifier（★29） | MIT（PyPI `calcifier` 0.2.0 もある） | Python | 2026-10-14 / 2026-12-09 | SKILL.md を、読んでレビューして実行できる Python のワークフローに変える。定型処理は Python が、判断は Agent が担う。Agent の回答を型付きで検証し、再試行回数を制限する。予算、権限、トレース | **大。** 変換と実行時の契約はほぼ同じ発想。出所と権利のゲート、元の Skill との回帰比較、トークンの損益分岐、適用と復元を持っているかは**未確認** |
| rote | **特定できず** | 同名で見つかったのは zhh2001/rote（MIT、cron ジョブの実行履歴CLI）、sagebind/rote（Apache-2.0、アーカイブ済み、「Automate everything」）など | — | — | — | Skill の変換ツールとしての rote は見つからなかった | **未確認。** 候補としての出典を確認し直す必要がある |
| skflow | ○ | skill-flow/skflow（★27） | **なし（ライセンス未設定）** | TypeScript | 2026-04-29 / 2026-05-01 | Markdown の Skill を、TypeScript の状態機械（sh / ask / done）に変換する。LLM を呼ぶのは判断の場面だけ | 大（変換）。**ライセンスがないため、コードの参考や流用は不可** |
| skill-doctor | ○（**同名が複数**） | xigua-wang/skill-doctor（★273、MIT、TS）、evilstar2016/skill-doctor（★16、MIT、TS、npm `@evilstar2025/skill-doctor`）、marian2js/skill-doctor（★34、MIT） | MIT | TypeScript | 2026-04〜2026-12 | ローカルでの Skill の点検。どれが勝つか（優先順位）、トリガーの重なり、危険な指示、常時読み込まれるコンテキストのコスト、CI ゲート | 中（棚卸しと監査）。Claude Code にも `/skill-doctor` があるという記述がある [公式・要約、未検証]。**どれを指すのか名前があいまい** |
| cc-skill-audit | ○（**同名が2件**） | MakiDevelop/cc-skill-audit（★1、MIT、Shell、0.2.0 で凍結）、yurukusa/cc-skill-audit（★0、ライセンスなし、**アーカイブ済み**） | MIT / なし | Shell / JS | 2026-04〜09 / 2026-03 | 前者: 第三者 Skill のセキュリティスキャナーと PreToolUse での遮断（テレメトリ、外部への送信、難読化）。後者: Skill ごとのトークン負荷、利用頻度、削除候補 | 前者は安全性の検査、後者は効果の見積もり。どちらも中〜小 |

## 2. 調査中に見つかった、関係の深い候補

| 候補 | リポジトリ | ライセンス | 概要（README記載） | 重なり |
|---|---|---|---|---|
| **scriptify（利用者自身のもの）** | ren-m483/scriptify（★0、2026-12-09 作成） | MIT | Skill の棚卸し → 詳細設計 → 実装計画 → 層構造のスクリプトへの実装。第三者 Skill を別名で自分用に複製し上流の変化を確認、繰り返している依頼の検出、トークン計測（例: 3,549 → 371 トークン）。Claude アプリ、Claude Code、Codex に対応。v0.4.0（2026-12-10）。この端末では claude.ai の「My Uploads」から同期されて読み込まれている | **非常に大きい。** 名前もほぼ同じ |
| SkillSpec | modiqo/skillspec（★640） | Apache-2.0 | Skill を「守られる・試験できる・証明できる」ものにする。Doctor によるリスク報告、`skill.spec.yml` | 中（監査と契約） |
| SkillForge | tripleyak/SkillForge（★921） | MIT | ベースラインと比べて、効くことを証明しながら Skill を作る | 小〜中（評価の方法） |
| better-skill | YTruman/better-skill（★363） | MIT | Skill の監査、採点、作成 | 小〜中 |
| Claude Code 公式 | `claude plugin details` / `claude plugin eval` | — | 予測トークンコスト、プラグインなしのベースラインと比べる評価 [実機の --help] | 計測の補助として中 |

## 3. 名前の競合

| 名前 | GitHub | PyPI | npm |
|---|---|---|---|
| scriptfy | 無関係の小さなリポジトリが複数（★0〜1） | **未登録（404）** | **未登録（404）** |
| scriptify | 利用者の ren-m483/scriptify ほか | **登録済み**（0.0.1「turns functions into command line scripts」、別のもの） | **登録済み**（1.0.0「Browserify inline script tags」、別のもの） |

商標は調査していない [未確認]。STEP 09-01 で調べる。

## 4. Scriptfy が独自の価値を出せる余地（仮説。未検証）

1. **出所と権利のゲート**（自作、公式、第三者、不明の区別と、操作ごとの承認をハッシュで縛る）。今回見た README の中では、利用者の scriptify（ライセンスの確認と別名の複製）以外に、はっきりした記載はなかった。
2. **元の Skill と比べる回帰検証**（期待値を候補の生成前に凍結し、独立したケースを持つ）。
3. **隔離した実行**（Docker、ネットワークなし、読み取り専用）。calcifier の「権限」がどこまで隔離しているかは未確認。
4. **損益分岐**（変換にかかったトークンと、1回あたりの削減量の比較）。
5. **適用、復元、STALE（元の変更）の検知。**

calcifier と利用者の scriptify がこれらをどこまで持っているかは、README の冒頭だけでは判断できない。差別化を主張する前に、両方の docs を読み直す必要がある。

## 5. 方針 [提案]

- 外部OSSのコードは取り込まない（STEP 00-01 で禁止され、設計 §1.4 でも独立実装が基本）。
- ライセンスがないもの（skflow、yurukusa/cc-skill-audit）は参考にもしない。
- 利用者の scriptify は**廃止する**（2026-12-14 決定、ADR 0001 §9 D-1）。すべて削除し、Scriptfy を新しく作り直す。旧版のコードは再利用しない。GitHub リポジトリ `ren-m483/scriptify` は Scriptfy の開発に使い回す（D-2）。このため、本書 §2 と §3 の「scriptify」の行は、旧版が撤去されるまでの経過情報として扱う。
