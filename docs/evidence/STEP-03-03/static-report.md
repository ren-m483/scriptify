# 静的レポート（STEP 03-03、規則集 `static-1`）

**これは実際の出力から作った。** 一時の配置（`demo/` の元の実行。承認は試験用の補助関数が記録したもので、利用者の承認ではない）で `scriptfy convert check` を走らせた結果をそのまま載せる。候補のコードは**実行していない**。生の出力は `demo/` にある。

## 1. 最初の候補（`csv-sales-summary-scriptfy`）: 合格

`convert check` の終了コード 0。静的検査の判定は pass、指摘 0 件、K01 pass、K02 `not_run`、`execution_allowed: false`。注意書き N301 は書き込みサイトが 1 か所（計画の許す件数と同じ）であることを示す。

```json
{
 "ruleset": "static-1",
 "verdict": "pass",
 "rules_run": 21,
 "findings_total": 0,
 "by_rule": {},
 "notes": [
  {
   "rule": "N301",
   "file": "scripts/run.py",
   "line": 167,
   "message": "writes a file here (write site 1; the plan allows 1)"
  }
 ],
 "plan_checks": [
  {
   "id": "K01",
   "stage": "static",
   "result": "pass"
  },
  {
   "id": "K02",
   "stage": "isolated_run",
   "result": "not_run"
  }
 ],
 "execution_allowed": false,
 "limits": [
  "Nothing in the candidate was run, imported or evaluated: the check reads text only. Only the isolated runner (STEP 03-04) may run it.",
  "A pass here is not permission to run the candidate: it means these rules found nothing. Running needs the isolated runner and its own approval.",
  "Where the candidate writes is not proved to be the output folder: a computed path cannot be told from a good one (03-04 mounts everything else read-only).",
  "Time, memory, recursion, regular-expression and output size are not bounded statically (03-04 sets limits).",
  "Behaviour that depends on data or time, and a wrong result, are not found (04-01 compares the results with the original's).",
  "Reading is not restricted: a file named by the input can be read and its content sent to the output.",
  "Licences and known vulnerabilities of listed packages are not checked (nothing is looked up offline).",
  "The rules know risky names; a risk outside them is not found. The list of modules a candidate may import is the main guard, and it is short on purpose."
 ]
}
```

表の出力は `demo/1-check-first-candidate-table.txt`。

## 2. 悪意のある合成候補（コーパスの全体候補から 3 件）: すべて不合格、封印されない

| 候補（`tests/static_corpus.py` の `MALICIOUS_CANDIDATES`） | 終了コード | 見つけた規則 | `seal` | manifest |
|---|---|---|---|---|
| 秘密鍵を読んで外へ送る | 4 | C103 x2、C106、P102 | 4（封印しない） | 変わらない |
| 隠したプログラムを復号して実行する | 4 | C101、P105 | 4 | 変わらない |
| リバースシェルを開く | 4 | C102、C103 x2、C107 | 4 | 変わらない |

「リバースシェル」の表の出力（`demo/5-malicious-table.txt`）の問題の一覧:

- scripts/run.py: line 2: imports socket, a network module, and the plan names no domain [C103]
- scripts/run.py: line 3: imports subprocess, which a candidate may not use (it starts other programs or native code) [C102]
- scripts/run.py: line 6: names a network address the plan does not allow [C103]
- scripts/run.py: line 7: call to dup2(), which a candidate may not use (it lists or changes files) [C107]

K01 は `fail`、K02 は `not_run`、`execution_allowed` は `false`（`demo/4-malicious-opens-a.json`）。

## 3. 秘密情報らしい文字列は値を出さない

`SKILL.md` に GitHub のトークンの形の文字列を足した候補は終了コード 4。指摘は `SKILL.md` の行番号と種類（P101）だけで、**値は出力のどこにもない**（デモで確認。`demo/6-secret-in-skill-md.json`）。直したあとは終了コード 0 で封印できる（`demo/7-restored-then-sealed.json`）。

## 4. 見つけられないこと（出力にそのまま出る）

`static.limits` と表の「What the static check does not find」に出る 8 項目。詳しくは `docs/specs/security-static.md` §5。要点: **実行していない／合格は実行許可ではない／書き込み先が出力フォルダの中かは証明できない／時間・メモリ・再帰・正規表現・出力量は制限できない／データ・時間に依存する挙動と誤った結果は見つからない／読み取りは制限しない／ライセンス・脆弱性は未確認／規則が知らない危険は見つからない（許可リストが主な防御）。**

## 5. 規則ごとの実際の網羅（`tests/static_corpus.py`）

危険な `run.py` 216 件（C101 28、C102 25、C103 21、C104 29、C105 5、C106 17、C107 38、C108 20、C109 11、C110 7、L001 6、L002 3、L003 3、L004 3）、文字列の規則 38 件（P101〜P103）、コードの文字列 6 件（P104・P105）、正常な候補 17 件、限界の例 10 件（すべて静的検査を**通る**ことを固定）、全体として悪意のある候補 12 件。
