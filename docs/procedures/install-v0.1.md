# 手順: Scriptfy v0.1 の Skill を専用のテスト用プロジェクトへ導入する（STEP 02-04）

v0.1 の配布物は `skill/scriptfy/`（`SKILL.md` と `references/` の 2 ファイル）。Claude Code から `/scriptfy inventory` と `/scriptfy analyze` を使えるようにする。**利用者の実環境（`~/.claude/skills`）へは、この版では入れない**（下の「実環境へ入れない理由」）。導入の自動化とアンインストーラは STEP 08-01。

## 前提

- Python 3.12 の仮想環境に Scriptfy が入っていて、`scriptfy` が PATH にある。開発環境では `~/.venvs/scriptfy/bin` を PATH の先頭に足す（Skill は `scriptfy` というコマンド名でしか呼ばない。見つからなければ、Skill は導入を案内して止まる）。
- Claude Code 2.1.333（互換性表 `docs/specs/compatibility.md`）。ほかの版は未検証。
- 専用のプロジェクトは、リポジトリと iCloud（`~/Documents`、`~/Desktop`）の外の空のフォルダ（例: `mktemp -d` で作る）。

## 導入

`<project>` を専用のプロジェクトのフォルダ、`<repo>` をこのリポジトリとする。

```bash
mkdir -p <project>/.claude/skills
cp -R <repo>/skill/scriptfy <project>/.claude/skills/scriptfy
```

確かめる（Scriptfy 自身の棚卸しで、警告が 0 件・`status: ok`・変換の対象外であること）:

```bash
scriptfy --version
scriptfy inventory --project-root <project> --format json
```

`skills[0].status` が `ok`、`warnings` が `[]`、`files` が `SKILL.md` と `references/` の 2 つなら導入できている。`scriptfy classify --project-root <project>` では `excluded`（Scriptfy 自身）と出る。

## 使う

`<project>` で Claude Code を起動し、`/scriptfy inventory --project-root <project>`（または `/scriptfy analyze <SKILL_ID> --project-root <project> --state-dir <state>`）と打つ。`<state>` は申告・承認の置き場所で、**利用者の実際のものを使わない**（テスト用の空のフォルダ）。申告（`scriptfy declare`）と承認（`scriptfy approve`）は、利用者が自分の端末で行う。Claude は代わりに行わない。

Claude Code の `-p` で試すときは、最小の許可だけを渡す（設定ファイルは変えない）。`analyze` では、分析文書の保存先（状態フォルダの下の `analysis/`）への `Write` も許可する:

```bash
claude -p "/scriptfy inventory --personal-root <skills> --format table" \
  --allowedTools "Bash(scriptfy *)" "Read" --max-turns 6 --max-budget-usd 1 --no-session-persistence
```

実機の記録は `docs/evidence/STEP-02-04/e2e.md`。

## 撤去

導入したフォルダを消すだけ（Scriptfy は台帳以外に何も書かない）:

```bash
rm -r <project>/.claude/skills/scriptfy
```

状態フォルダ（`<state>`）も試験用なので、不要なら消す。

## 実環境（~/.claude）へ入れない理由

- v0.1 は、承認・申告の仕組みと、Claude に本文を読ませる分析（`analyze`）がまだ実際の利用者の Skill で試されていない。
- Skill を `~/.claude/skills/scriptfy` に置くと、すべてのプロジェクトで `/scriptfy` が使える状態になり、利用者の実際の Skill への影響の範囲が広がる。適用の承認と復元の仕組み（STEP 04-03、04-04）ができてから、利用者の明示の承認を得て行う。
