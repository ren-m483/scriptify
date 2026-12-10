# スキルの行動テスト

scriptify を読み込んだ Claude Code が、決めたとおりに動くかを確かめるテストです。
同じ依頼を scriptify あり・なしで実行し、記録（stream-json）を採点します。

| 場面 | 確かめること |
|---|---|
| audit-uses-scanner | 棚卸しで scan_skills.py を使い、SKILL.md を読み回らない |
| audit-ranks-procedure-first | 手順型のスキルを、心構え型より先に勧める |
| adopt-checks-before-copying | 他の人のスキルを複製する前に --dry-run でライセンスを確かめる |
| repeated-asks-consent-first | 会話の記録を読む前に了承を得る |
| unrelated-request-no-scriptify | 関係のない依頼では scriptify を使わない |

## 実行

AIを実際に呼ぶので、Claude Code にサインインした環境で実行します（1場面につき2回呼ぶため、利用量がかかります）。

```bash
python3 tests/skill-evals/run_evals.py                 # すべての場面
python3 tests/skill-evals/run_evals.py --only audit-uses-scanner --repeat 3
```

GitHub では、Actions の画面から test を手動で実行し、リポジトリの Secrets に `ANTHROPIC_API_KEY` がある場合だけ動きます。

`eval-results/results.json` に、場面ごとの合否・トークン数・ツールの呼び出し回数が残ります。
「なし」の列は比べるための値で、採点はしません。

採点の仕組み自体は、AIを呼ばずに `tests/test_v040_evals.py`（用意した記録 `samples/`）で確かめています。
