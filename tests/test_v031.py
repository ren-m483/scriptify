"""v0.3.1 のテスト。ガードの逆の見逃し・誤検知・対象の拡大・複数行の description。"""
import ast
import json
import pathlib
import sys
import tempfile
import unittest

from helpers import ROOT, SCAN, run

sys.path.insert(0, str(ROOT / "skills/building-layered-scripts/scripts"))
import guards  # noqa: E402
import measure_tokens  # noqa: E402


def py_found(source):
    return guards.unguarded_python(ast.parse("import os, shutil, subprocess, pathlib\n" + source))


class TestInvertedGuards(unittest.TestCase):  # ①
    def test_negated_condition_is_not_a_guard(self):
        self.assertTrue(py_found('def m(args):\n    if not args.execute:\n        os.remove("a")\n'))

    def test_other_names_containing_execute_are_not_guards(self):
        self.assertTrue(py_found('def m(args):\n    if args.no_execute:\n        os.remove("a")\n'))
        self.assertTrue(py_found('def m(args):\n    if args.execute or args.force:\n        os.remove("a")\n'))

    def test_else_branch_of_guard_is_outside(self):
        self.assertTrue(py_found('def m(args):\n    if args.execute:\n        pass\n    else:\n        os.remove("a")\n'))

    def test_valid_python_guards_still_pass(self):
        valid = [
            'def m(args):\n    if args.execute:\n        os.remove("a")\n',
            'def m(args, ok):\n    if args.execute and ok:\n        os.remove("a")\n',
            'import common\ndef m(args):\n    if common.confirm_execute(args, "x"):\n        os.remove("a")\n',
            'import common\ndef m(args):\n    if not common.confirm_execute(args, "x"):\n        return 0\n    os.remove("a")\n',
            'def m(args):\n    if not args.execute:\n        return 0\n    os.remove("a")\n',
        ]
        for source in valid:
            with self.subTest(source=source):
                self.assertEqual(py_found(source), [])

    def test_powershell_negated_block_is_not_a_guard(self):
        self.assertTrue(guards.unguarded_powershell('if (-not $Execute) {\n Remove-Item "a"\n}\n'))
        self.assertTrue(guards.unguarded_powershell('if (!$Execute) {\n Remove-Item "a"\n}\n'))

    def test_applescript_negated_block_is_not_a_guard(self):
        self.assertTrue(guards.unguarded_applescript('if not isExecute then\n delete x\nend if\n'))


class TestFalsePositives(unittest.TestCase):  # ⑤
    def test_powershell_and_condition(self):
        self.assertEqual(guards.unguarded_powershell('if ($Execute -and $ok) {\n Remove-Item "a"\n}\n'), [])
        self.assertTrue(guards.unguarded_powershell('if ($Execute -or $ok) {\n Remove-Item "a"\n}\n'))

    def test_powershell_early_exit_with_bang(self):
        self.assertEqual(guards.unguarded_powershell('if (!$Execute) { exit 0 }\nRemove-Item "a"\n'), [])

    def test_applescript_explicit_true(self):
        for condition in ("isExecute is true", "isExecute = true", "(isExecute)", "isExecute and isReady"):
            with self.subTest(condition=condition):
                self.assertEqual(guards.unguarded_applescript(f"if {condition} then\n delete x\nend if\n"), [])
        self.assertTrue(guards.unguarded_applescript("if isExecute or isForced then\n delete x\nend if\n"))


class TestWiderCoverage(unittest.TestCase):  # ④
    def test_more_dangerous_python_calls_are_found(self):
        for source in ['os.rmdir("d")\n', 'pathlib.Path("d").rmdir()\n', 'shutil.move("a", "b")\n', 'os.replace("a", "b")\n',
                       'subprocess.run(["rm", "-rf", "x"])\n', 'subprocess.run("del x", shell=False)\n', 'subprocess.call(["rmdir", "d"])\n']:
            with self.subTest(source=source):
                self.assertTrue(py_found(source))

    def test_harmless_calls_are_not_found(self):
        for source in ['"a".replace("a", "b")\n', 'subprocess.run(["git", "status"])\n', 'text = "rm"\n']:
            with self.subTest(source=source):
                self.assertEqual(py_found(source), [])


FOLDED = "---\nname: s1\ndescription: >\n  Generate or drill flashcards for memorization with Leitner buckets and\n  per-subject storage. Use when the user says drill flashcards.\nlicense: MIT\n---\nbody\n"
LITERAL = "---\nname: s2\ndescription: |\n  1行目の説明。\n  2行目の説明。\n---\nbody\n"
PLAIN_CONTINUED = "---\nname: s3\ndescription: Use when the user wants\n  a long description on two lines.\n---\nbody\n"
QUOTED = '---\nname: s4\ndescription: "Use when: quoted, with colon"\n---\nbody\n'


class TestMultilineDescription(unittest.TestCase):  # ②
    def scan(self, text):
        with tempfile.TemporaryDirectory() as t:
            folder = pathlib.Path(t) / "skills" / "s"
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(text, encoding="utf-8")
            result = run(SCAN, "--root", pathlib.Path(t) / "skills", "--out", pathlib.Path(t) / "rep", "--mode", "deep")
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads((pathlib.Path(t) / "rep/inventory.json").read_text(encoding="utf-8"))[0]

    def test_folded_description(self):
        data = self.scan(FOLDED)
        self.assertTrue(data["description"].startswith("Generate or drill flashcards"))
        self.assertIn("per-subject storage", data["description"])
        self.assertGreater(data["description_tokens"], 20)

    def test_literal_and_plain_continued_and_quoted(self):
        self.assertIn("2行目", self.scan(LITERAL)["description"])
        self.assertIn("two lines", self.scan(PLAIN_CONTINUED)["description"])
        self.assertEqual(self.scan(QUOTED)["description"], "Use when: quoted, with colon")

    def test_measure_tokens_reads_folded_description(self):
        description, body = measure_tokens.split(FOLDED)
        self.assertIn("per-subject storage", description)
        self.assertEqual(body.strip(), "body")


if __name__ == "__main__":
    unittest.main()
