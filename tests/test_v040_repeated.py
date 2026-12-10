"""v0.4.0 繰り返している依頼を見つけるスクリプトのテスト。"""
import datetime
import json
import pathlib
import tempfile
import unittest

from helpers import ROOT, run

FIND = ROOT / "skills/finding-repeated-requests/scripts/find_repeated_requests.py"


def record(text, days_ago=1, session="s1", kind="user", content=None, meta=False):
    stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days_ago)).isoformat()
    message = {"role": kind, "content": content if content is not None else text}
    data = {"type": kind, "timestamp": stamp, "sessionId": session, "message": message}
    if meta:
        data["isMeta"] = True
    return json.dumps(data, ensure_ascii=False)


class TestRepeatedRequests(unittest.TestCase):
    def run_on(self, lines, *extra):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name) / "projects" / "p"
        root.mkdir(parents=True)
        (root / "a.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        out = pathlib.Path(self.tmp.name) / "out.md"
        result = run(FIND, "--root", root.parent, "--out", out, *extra)
        return result, out.read_text(encoding="utf-8") if out.exists() else ""

    def tearDown(self):
        self.tmp.cleanup()

    def test_similar_requests_are_grouped_and_counted(self):
        lines = [
            record("今日のテレワーク開始メールの下書きを作って", 1, "s1"),
            record("テレワーク開始のメールの下書きを作ってください", 2, "s2"),
            record("今日のテレワーク開始メールを下書きで作って", 3, "s3"),
            record("Q3の売上レポートを要約して", 4, "s4"),
            record("テレワーク開始メールの下書き作成をお願い", 5, "s5"),
        ]
        result, table = self.run_on(lines)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| 1 | 4 | 4 |", table)
        self.assertIn("テレワーク", table)
        self.assertNotIn("売上レポート", table)

    def test_tool_results_assistant_and_meta_are_ignored(self):
        lines = [record("テレワーク開始メールの下書きを作って", d, f"s{d}") for d in (1, 2, 3)]
        lines += [
            record("", 1, content=[{"type": "tool_result", "content": "テレワーク開始メールの下書きを作って"}]),
            record("テレワーク開始メールの下書きを作って", 1, kind="assistant"),
            record("テレワーク開始メールの下書きを作って", 1, meta=True),
            record("<command-name>/clear</command-name> テレワーク開始メール", 1),
            record("テレワーク開始メールの下書きを作って", 200, "old"),
        ]
        result, table = self.run_on(lines)
        self.assertIn("| 1 | 3 | 3 |", table)

    def test_redact_hides_personal_details(self):
        lines = [record(f"taro@example.com に 2026/12/{d:02d} の報告を https://x.example/r/{d} から送る下書き", d, f"s{d}") for d in (1, 2, 3)]
        result, table = self.run_on(lines, "--redact")
        self.assertNotIn("taro@example.com", table)
        self.assertIn("<メール>", table)

    def test_missing_records_is_explained(self):
        self.tmp = tempfile.TemporaryDirectory()
        result = run(FIND, "--root", pathlib.Path(self.tmp.name) / "nothing", "--out", pathlib.Path(self.tmp.name) / "o.md")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Codex", result.stderr)


if __name__ == "__main__":
    unittest.main()
