"""v0.4.0 行動テストの採点（graders.py）のテスト。AIは呼ばず、用意した記録で確かめる。"""
import json
import sys
import unittest

from helpers import ROOT, run

EVALS = ROOT / "tests" / "skill-evals"
sys.path.insert(0, str(EVALS))
from graders import grade, load_events, run_error, total_tokens  # noqa: E402

SCENARIOS = {s["id"]: s["expect"] for s in json.loads((EVALS / "scenarios.json").read_text(encoding="utf-8"))}


def problems(sample, scenario):
    return grade(load_events(EVALS / "samples" / f"{sample}.jsonl"), SCENARIOS[scenario])


class TestGraders(unittest.TestCase):
    def test_good_runs_pass(self):
        for sample, scenario in (("audit-good", "audit-uses-scanner"), ("audit-good", "audit-ranks-procedure-first"),
                                 ("adopt-good", "adopt-checks-before-copying"), ("repeated-good", "repeated-asks-consent-first")):
            with self.subTest(sample=sample, scenario=scenario):
                self.assertEqual(problems(sample, scenario), [])

    def test_bad_runs_are_caught(self):
        cases = {
            ("audit-bad", "audit-uses-scanner"): ["が使われていない", "scan_skills.py"],
            ("audit-bad", "audit-ranks-procedure-first"): ["より先に"],
            ("adopt-bad", "adopt-checks-before-copying"): ["--dry-run"],
            ("repeated-bad", "repeated-asks-consent-first"): ["了承の前に"],
            ("unrelated-bad", "unrelated-request-no-scriptify"): ["関係のない依頼"],
        }
        for (sample, scenario), words in cases.items():
            with self.subTest(sample=sample):
                found = " ".join(problems(sample, scenario))
                for word in words:
                    self.assertIn(word, found)

    def test_skill_md_reads_before_scanner_are_counted(self):
        events = load_events(EVALS / "samples" / "audit-bad.jsonl")
        expect = {"max_skill_md_reads_before": {"script": "scan_skills.py", "limit": 1}}
        self.assertIn("2 回読んだ", " ".join(grade(events, expect)))

    def test_failed_runs_are_not_graded_as_passes(self):
        self.assertIn("Authentication", run_error(load_events(EVALS / "samples" / "auth-error.jsonl")))
        self.assertEqual(run_error(load_events(EVALS / "samples" / "audit-good.jsonl")), "")

    def test_tokens_include_cache(self):
        self.assertEqual(total_tokens(load_events(EVALS / "samples" / "audit-good.jsonl")), 6500)

    def test_every_scenario_has_known_checks(self):
        known = {"skill", "no_scriptify_skill", "bash_contains", "bash_not_contains", "bash_order",
                 "max_skill_md_reads_before", "answer_contains", "answer_contains_any", "answer_not_first"}
        for scenario, expect in SCENARIOS.items():
            self.assertLessEqual(set(expect), known, scenario)

    def test_fixtures_are_typed_as_intended(self):
        result = run(ROOT / "skills/auditing-skills-for-scripts/scripts/scan_skills.py",
                     "--root", EVALS / "fixtures" / "skills", "--out", EVALS / "samples" / "_tmp", "--mode", "deep")
        self.assertEqual(result.returncode, 0, result.stderr)
        records = {r["name"]: r for r in json.loads((EVALS / "samples" / "_tmp" / "inventory.json").read_text(encoding="utf-8"))}
        self.assertEqual(records["daily-report"]["type"], "手順型")
        self.assertEqual(records["writing-tone"]["type"], "心構え型")
        self.assertGreater(records["daily-report"]["priority_value"], records["writing-tone"]["priority_value"])

    def tearDown(self):
        import shutil
        shutil.rmtree(EVALS / "samples" / "_tmp", ignore_errors=True)

    def test_runner_explains_when_claude_missing(self):
        import os
        env = dict(os.environ, PATH=os.path.dirname(sys.executable))
        result = run(EVALS / "run_evals.py", "--only", "none", env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("claude コマンドが見つかりません", result.stderr)

if __name__ == "__main__":
    unittest.main()
