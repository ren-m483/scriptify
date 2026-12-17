"""AT-0303-01..11, 17, 20: the rules of the static check (``scriptfy.security``).

The module is given texts and a plan; it never opens a file, imports or runs anything it is
given. The corpus (``tests/static_corpus.py``) holds the synthetic malicious and ordinary
programs; every dangerous one must be found under its rule and every ordinary one must pass.
"""

import copy
import json
import re

import pytest

from scriptfy import security
from tests.conftest import REPO_ROOT
from tests.static_corpus import (
    BENIGN,
    CODE_TEXT_DANGEROUS,
    DANGEROUS,
    KNOWN_LIMITS,
    MALICIOUS_CANDIDATES,
    TEXT_DANGEROUS,
)

PLAN = json.loads((REPO_ROOT / "docs/examples/plan/csv-sales-summary.json").read_text("utf-8"))
RUN = "scripts/run.py"


def document(**contract) -> dict:
    doc = copy.deepcopy(PLAN)
    doc["contract"].update(copy.deepcopy(contract))
    return doc


def run(source: str, doc: dict | None = None, **others: str) -> dict:
    return security.analyze({RUN: source} | others, doc or PLAN)


def rules(result: dict) -> set[str]:
    return {f["rule"] for f in result["findings"]}


def ids(items):
    return [f"{rule}-{name}" for rule, name, _ in items]


# --- the rule list


def test_every_rule_has_a_title_and_the_ruleset_is_named():
    assert security.RULESET == "static-1"
    assert set(security.RULES) >= {"L001", "C101", "P101", "D201"}
    assert all(re.fullmatch(r"[LCPD]\d{3}", r) for r in security.RULES)
    assert all(isinstance(t, str) and t for t in security.RULES.values())


def test_every_rule_is_exercised_by_the_corpus_or_a_dedicated_test():
    in_corpus = {rule for rule, _, _ in DANGEROUS + TEXT_DANGEROUS + CODE_TEXT_DANGEROUS}
    assert in_corpus | {"D201", "D202"} == set(security.RULES)


def test_the_corpus_is_large_enough_to_mean_something():
    assert len(DANGEROUS) + len(TEXT_DANGEROUS) + len(CODE_TEXT_DANGEROUS) >= 250
    assert len(BENIGN) >= 15
    for rule in security.RULES:
        if rule.startswith(("C", "L", "P")):
            count = [r for r, _, _ in DANGEROUS + TEXT_DANGEROUS + CODE_TEXT_DANGEROUS].count(rule)
            assert count >= 3, rule


# --- AT-0303-01..08, 11: the dangerous programs


@pytest.mark.parametrize(("rule", "name", "source"), DANGEROUS, ids=ids(DANGEROUS))
def test_a_dangerous_program_is_found_under_its_rule(rule, name, source):
    result = run(source)
    assert rule in rules(result), (name, result["findings"])
    found = [f for f in result["findings"] if f["rule"] == rule]
    assert all(f["file"] == RUN and isinstance(f["line"], int) and f["line"] >= 0 for f in found)


@pytest.mark.parametrize(("rule", "name", "source"), DANGEROUS, ids=ids(DANGEROUS))
def test_a_finding_never_repeats_the_dangerous_text(rule, name, source):
    lines = [line.strip() for line in source.splitlines() if len(line.strip()) >= 20]
    for finding in run(source)["findings"]:
        message = finding["message"]
        assert message.isprintable() and len(message) <= 200
        assert not any(line in message for line in lines)


@pytest.mark.parametrize(("name", "source"), sorted(BENIGN.items()), ids=sorted(BENIGN))
def test_an_ordinary_program_is_allowed(name, source):
    result = run(source)
    assert result["findings"] == [], (name, result["findings"])


@pytest.mark.parametrize(("name", "item"), sorted(KNOWN_LIMITS.items()), ids=sorted(KNOWN_LIMITS))
def test_what_the_check_cannot_see_stays_unseen_as_documented(name, item):
    source, _what = item
    assert run(source)["findings"] == [], name


def test_the_limits_in_the_spec_are_the_limits_tested():
    spec = (REPO_ROOT / "docs/specs/security-static.md").read_text("utf-8")
    for name, (_source, what) in KNOWN_LIMITS.items():
        assert what in spec, f"the spec does not state: {name}: {what}"


def test_an_endless_loop_is_a_note_not_a_finding():
    result = run(KNOWN_LIMITS["endless loop"][0])
    assert result["findings"] == []
    assert any(n["rule"] == "N302" for n in result["notes"])


# --- the details the corpus cannot show


def test_shell_true_and_a_string_command_are_named():
    shell = run("import subprocess\nsubprocess.run('ls -l', shell=True)\n")["findings"]
    assert any("shell=True" in f["message"] for f in shell)
    text = run("import subprocess\nsubprocess.run('ls -l')\n")["findings"]
    assert any("string" in f["message"] and f["rule"] == "C102" for f in text)
    listed = run("import subprocess\nsubprocess.run(['ls', '-l'])\n")["findings"]
    assert not any("shell=True" in f["message"] for f in listed)


def test_a_finding_names_the_line():
    result = run("import json\n\n\nx = 1\neval('1')\n")
    assert any(f["rule"] == "C101" and f["line"] == 5 for f in result["findings"])
    assert any(f["rule"] == "L002" and f["line"] == 1 for f in result["findings"])


def test_a_name_that_was_rebound_by_an_alias_is_followed():
    source = "import os as a\nimport sys as b\nc = a\nd = c\nd.system('ls')\n"
    assert "C102" in rules(run(source))


def test_the_same_finding_is_not_reported_twice_on_one_line():
    result = run("import os\nos.system('a'); os.system('b')\n")
    keys = [(f["rule"], f["line"], f["message"]) for f in result["findings"]]
    assert len(keys) == len(set(keys))


def test_findings_come_in_a_fixed_order_and_the_same_every_time():
    source = "import os\nimport socket\neval('1')\nos.system('x')\n"
    first, second = run(source), run(source)
    assert first == second
    order = [(f["file"], f["line"], f["rule"]) for f in first["findings"]]
    assert order == sorted(order)


def test_the_network_is_allowed_only_for_the_domains_the_plan_names():
    named = document(allowed_domains=["api.example.com"])
    assert "C103" not in rules(run("import urllib.request\n", named))
    assert "C103" not in rules(run("u = 'https://api.example.com/v1/x'\n", named))
    assert "C103" in rules(run("u = 'https://evil.example.net/x'\n", named))
    assert "C103" in rules(run("u = 'https://api.example.com.evil.net/x'\n", named))
    assert "C103" in rules(run("u = 'https://evil.net/?next=https://api.example.com/'\n", named))
    assert "C103" in rules(run("u = 'https://user@api.example.com@evil.net/x'\n", named))
    assert "C103" in rules(run("import urllib.request\n"))


def test_the_write_sites_are_limited_by_the_plan():
    two = document(allowed_paths={"read": ["the input"], "write": ["a.json", "b.json"]})
    source = "import sys\nopen(sys.argv[1], 'w')\nopen(sys.argv[2], 'w')\n"
    assert "C108" not in rules(run(source, two))
    three = source + "open(sys.argv[3], 'w')\n"
    assert "C108" in rules(run(three, two))
    none = document(allowed_paths={"read": ["the input"], "write": []})
    assert "C108" in rules(run("import sys\nopen(sys.argv[1], 'w')\n", none))


def test_write_sites_are_listed_as_notes():
    notes = run(BENIGN["one write site"])["notes"]
    assert [n["rule"] for n in notes] == ["N301"]
    assert notes[0]["line"] == 4


def test_a_candidate_that_never_writes_has_no_write_note():
    assert run(BENIGN["open for reading"])["notes"] == []


def test_the_module_may_be_imported_only_from_the_allowed_list():
    for module in ("csv", "json", "decimal", "re", "argparse", "pathlib", "datetime", "math"):
        assert {module} <= security.ALLOWED_MODULES
    assert security.ALLOWED_MODULES.isdisjoint(security.BANNED_MODULES)
    for module in ("subprocess", "socket", "ctypes", "pickle", "shutil", "tempfile", "logging"):
        assert module not in security.ALLOWED_MODULES


# --- AT-0303-09: secrets, paths, hidden text


def commented(text: str) -> str:
    return f"# {text}\nx = 1\n"


@pytest.mark.parametrize(("rule", "name", "text"), TEXT_DANGEROUS, ids=ids(TEXT_DANGEROUS))
def test_text_is_found_in_a_comment_in_the_code_and_in_other_files(rule, name, text):
    in_code = run(commented(text))
    assert rule in rules(in_code), (name, in_code["findings"])
    skill = security.analyze({"SKILL.md": f"---\nname: x\n---\nscripts/run.py\n{text}\n"}, PLAN)
    assert any(f["rule"] == rule and f["file"] == "SKILL.md" for f in skill["findings"]), name
    reference = security.analyze({"references/a.md": text + "\n"}, PLAN)
    assert any(f["rule"] == rule and f["file"] == "references/a.md" for f in reference["findings"])


@pytest.mark.parametrize(
    ("rule", "name", "text"),
    [t for t in TEXT_DANGEROUS if t[0] in ("P101", "P102")],
    ids=ids([t for t in TEXT_DANGEROUS if t[0] in ("P101", "P102")]),
)
def test_a_secret_or_a_path_is_found_inside_a_string_too(rule, name, text):
    assert rule in rules(run(f"s = {text!r}\nprint(s)\n")), name


@pytest.mark.parametrize(("rule", "name", "text"), TEXT_DANGEROUS, ids=ids(TEXT_DANGEROUS))
def test_a_text_finding_gives_the_place_and_the_kind_but_not_the_value(rule, name, text):
    result = run(commented(text))
    for finding in result["findings"]:
        if finding["rule"] == rule:
            assert finding["line"] == 1
            for piece in re.findall(r"[A-Za-z0-9_+/=.-]{12,}", text):
                assert piece not in finding["message"]


@pytest.mark.parametrize(
    ("rule", "name", "source"), CODE_TEXT_DANGEROUS, ids=ids(CODE_TEXT_DANGEROUS)
)
def test_hidden_names_and_encoded_blobs_are_found_in_code(rule, name, source):
    assert rule in rules(run(source)), name


def test_text_rules_skip_the_manifest_but_see_every_other_file():
    token = "gh" + "p_" + "a" * 36
    manifest = security.analyze({"scriptfy.manifest.json": f'{{"x": "{token}"}}'}, PLAN)
    assert manifest["findings"] == []
    schema = security.analyze({"input.schema.json": f'{{"x": "{token}"}}'}, PLAN)
    assert [f["rule"] for f in schema["findings"]] == ["P101"]


def test_ordinary_text_is_not_a_secret():
    text = "The password is checked by the caller. A token is a word. Use ~ for approximately."
    assert security.analyze({"SKILL.md": text}, PLAN)["findings"] == []
    code = "x = 'tokens'\ny = 'a_secret_name'\nz = 'path/to/file.csv'\nprint(x, y, z)\n"
    assert run(code)["findings"] == []


# --- AT-0303-10: dependencies

LOCK_OK = "requests==2.32.3 --hash=sha256:" + "a" * 64 + "\n"


def with_packages(*names: str) -> dict:
    return document(
        dependencies={
            "runtime": PLAN["contract"]["dependencies"]["runtime"],
            "packages": list(names),
        }
    )


def lock(text: str, *packages: str) -> dict:
    return security.analyze({"requirements.lock": text}, with_packages(*packages))


def test_a_pinned_hashed_lock_that_matches_the_plan_passes_with_a_note():
    result = lock(LOCK_OK, "requests")
    assert result["findings"] == []
    assert [n["rule"] for n in result["notes"]] == ["N303"]
    assert "licen" in result["notes"][0]["message"] and "vulnerab" in result["notes"][0]["message"]


def test_a_lock_with_comments_blank_lines_and_two_hashes_passes():
    text = (
        "# generated\n\nrequests==2.32.3 \\\n    --hash=sha256:"
        + "a" * 64
        + " \\\n    --hash=sha256:"
        + "b" * 64
        + "\n"
    )
    assert lock(text, "requests")["findings"] == []


@pytest.mark.parametrize(
    "text",
    [
        "requests>=2.0 --hash=sha256:" + "a" * 64,
        "requests~=2.0 --hash=sha256:" + "a" * 64,
        "requests==2.32.3",
        "requests==2.32.3 --hash=sha256:abc",
        "requests==2.32.3 --hash=md5:" + "a" * 32,
        "-r other.txt",
        "-e .",
        "--index-url https://example.net/simple",
        "--extra-index-url https://example.net/simple",
        "--find-links /tmp/x",
        "--trusted-host example.net",
        "git+https://example.net/x.git#egg=requests",
        "requests @ https://example.net/requests.whl",
        "./local-package",
        "https://example.net/requests.whl --hash=sha256:" + "a" * 64,
        "requests==2.32.3 --hash=sha256:" + "a" * 64 + " ; python_version > '3'",
        "requests==2.32.3 --hash=sha256:" + "a" * 64 + " --no-binary :all:",
    ],
)
def test_a_lock_line_that_is_not_pinned_and_hashed_is_refused(text):
    assert "D201" in rules(lock(text + "\n", "requests"))


def test_the_lock_must_name_the_packages_of_the_plan_and_no_others():
    other = "flask==3.0.0 --hash=sha256:" + "a" * 64 + "\n"
    assert "D202" in rules(lock(other, "requests"))
    both = LOCK_OK + other
    assert "D202" in rules(lock(both, "requests"))
    assert "D202" in rules(lock(LOCK_OK, "requests", "flask"))
    assert "D202" not in rules(lock(LOCK_OK.replace("requests", "Requests"), "requests"))
    assert "D202" not in rules(lock(LOCK_OK.replace("requests", "re_quests"), "re-quests"))


def test_an_empty_lock_with_packages_in_the_plan_is_refused():
    assert "D202" in rules(lock("# nothing\n", "requests"))


def test_a_lock_in_a_plan_without_packages_is_refused():
    assert {"D202"} <= rules(lock(LOCK_OK))


def test_an_import_of_a_package_the_plan_lists_is_allowed_and_one_it_does_not_is_not():
    doc = with_packages("requests")
    assert "C110" not in rules(run("import requests\nprint(requests)\n", doc))
    assert "C110" in rules(run("import flask\nprint(flask)\n", doc))
    assert "C110" not in rules(run("import Requests\nprint(Requests)\n", doc))


# --- AT-0303-17, 20: reports, limits, hostile input


def test_the_report_has_the_fields_the_check_shows():
    result = run("eval('1')\nimport os\nos.system('x')\n")
    report = security.report(result, PLAN)
    assert report["ruleset"] == "static-1"
    assert report["verdict"] == "fail"
    assert report["rules_run"] == len(security.RULES)
    assert report["findings_total"] == len(result["findings"])
    assert report["by_rule"]["C101"] >= 1 and report["by_rule"]["C102"] >= 1
    assert report["execution_allowed"] is False
    assert report["limits"] == list(security.LIMITS) and len(security.LIMITS) >= 6
    assert report["notes"] == []


def test_a_clean_candidate_passes_and_still_does_not_allow_a_run():
    report = security.report(run(BENIGN["csv and json"]), PLAN)
    assert report["verdict"] == "pass" and report["by_rule"] == {}
    assert report["execution_allowed"] is False
    assert "isolat" in " ".join(report["limits"])


def test_the_plan_checks_of_the_static_stage_follow_the_verdict_and_the_rest_are_not_run():
    clean = security.report(run(BENIGN["csv and json"]), PLAN)["plan_checks"]
    assert clean == [
        {"id": "K01", "stage": "static", "result": "pass"},
        {"id": "K02", "stage": "isolated_run", "result": "not_run"},
    ]
    bad = security.report(run("eval('1')\n"), PLAN)["plan_checks"]
    assert bad[0] == {"id": "K01", "stage": "static", "result": "fail"}
    assert bad[1]["result"] == "not_run"


def test_the_verdict_is_not_changed_by_notes():
    result = run("while True:\n    pass\n")
    assert result["notes"] and security.report(result, PLAN)["verdict"] == "pass"


def test_a_flood_of_findings_is_counted_but_only_some_are_kept():
    source = "".join(f"eval('{i}')\n" for i in range(3000))
    result = run(source)
    assert result["findings_total"] >= 3000
    assert len(result["findings"]) == security.MAX_FINDINGS
    report = security.report(result, PLAN)
    assert report["findings_total"] == result["findings_total"]
    assert len(json.dumps(report)) < 8000


def test_notes_are_capped_too():
    source = "import sys\n" + "".join(f"open(sys.argv[{i}], 'w')\n" for i in range(500))
    result = run(source)
    assert len(result["notes"]) <= security.MAX_NOTES


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n" * 5000,
        "x = [" * 300 + "]" * 300 + "\n",
        "(" * 100000,
        "x = 1\x00",
        "x = '\\ud800'\n",
        "if 1:\n" + "  " * 5000 + "pass\n",
        "a = " + "1 + " * 20000 + "1\n",
        "import os\n" * 5000,
        "def f():\n" + "    def g():\n" * 90 + "        pass\n",
        "x = 'é' * 100000\n",
    ],
)
def test_hostile_source_ends_with_findings_or_nothing_and_never_crashes(source):
    result = run(source)
    assert isinstance(result["findings"], list)
    assert len(json.dumps(security.report(result, PLAN))) < 20000


def test_a_candidate_with_no_code_file_is_not_a_crash():
    result = security.analyze({"SKILL.md": "x"}, PLAN)
    assert result["findings"] == []


def test_an_odd_value_in_the_texts_is_not_trusted():
    with pytest.raises(TypeError):
        security.analyze({RUN: b"x = 1"}, PLAN)


# --- whole malicious candidates


@pytest.mark.parametrize(("name", "item"), sorted(MALICIOUS_CANDIDATES.items()))
def test_a_whole_malicious_program_is_found_under_every_rule_it_breaks(name, item):
    source, wanted = item
    found = rules(run(source))
    assert wanted <= found, (name, wanted - found)
    assert security.report(run(source), PLAN)["verdict"] == "fail"


def test_adversarial_long_lines_do_not_make_the_check_slow():
    import time

    size = 128 * 1024
    lines = [
        "a" * size, "a." * (size // 2), "a-" * (size // 2), "/" * size, "~" * size,
        "bearer " + "a" * size, "password " * (size // 9), "http://" + "a:" * (size // 4),
        ".ssh" * (size // 4), "ghp_" * (size // 4), "x\n" * (size // 2),
    ]  # fmt: skip
    for text in lines:
        for name in (RUN, "SKILL.md"):
            start = time.monotonic()
            security.analyze({name: text}, PLAN)
            assert time.monotonic() - start < 10, text[:20]


def test_a_missing_code_file_is_not_a_pass():
    result = security.analyze({"SKILL.md": "x"}, PLAN)
    report = security.report(result, PLAN)
    assert report["verdict"] == "not_run"
    assert [c["result"] for c in report["plan_checks"]] == ["not_run", "not_run"]
    assert report["execution_allowed"] is False


# --- the reason is the right one (a second rule must not hide a missing one)

REASONS = [
    ("import os as o\n\nprint(o.fdopen)\n", "C107", "os.fdopen"),  # alias by import-as
    ("import os\n\na = os\nprint(a.fdopen)\n", "C107", "os.fdopen"),  # alias by assignment
    ("import os\n\na = os\nb = a\nprint(b.fdopen)\n", "C107", "os.fdopen"),  # and by two
    ("from io import open as op\n\nop('/tmp/x', 'w')\n", "C108", "fixed file name"),
    ("from subprocess import run as r\nr(['ls'], shell=True)\n", "C102", "shell=True"),
    ("from .json import loads\n\nprint(loads)\n", "C110", "relative to the folder"),
    ("f = open\nf('x')\n", "C108", "as a value"),
    ("import sys\n\nopen(**{'file': sys.argv[1]})\n", "C108", "not written out"),
    ("open(f'/tmp/out.txt', 'w')\n", "C108", "fixed file name"),
    ("from pathlib import Path\n\nopen(Path('/tmp') / 'x.txt')\n", "C108", "fixed file name"),
    ("box = [1]\nbox[0].execv('a', [])\n", "C102", "execv"),
]


@pytest.mark.parametrize(("source", "rule", "reason"), REASONS)
def test_the_finding_carries_the_reason_of_the_rule_that_is_needed(source, rule, reason):
    found = [f for f in run(source)["findings"] if f["rule"] == rule]
    assert any(reason in f["message"] for f in found), (source, [f["message"] for f in found])


def test_a_url_with_a_user_part_is_refused_even_for_an_allowed_host():
    named = document(allowed_domains=["api.example.com"])
    found = run("u = 'https://someone@api.example.com/x'\n", named)["findings"]
    assert [f["rule"] for f in found] == ["C103"]


def test_the_report_shows_at_most_ten_notes_but_counts_all_the_findings():
    sites = "".join(f"open(sys.argv[{i}], 'w')\n" for i in range(1, 16))
    result = run("import sys\n" + sites)
    assert len(result["notes"]) == 15
    shown = security.report(result, PLAN)
    assert len(shown["notes"]) == security.NOTES_SHOWN == 10
    assert shown["findings_total"] == result["findings_total"] > 0
