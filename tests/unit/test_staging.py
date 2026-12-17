"""AT-0302-09..14, 18: the staging area and the check of a candidate.

A candidate is only read: its files are listed, parsed with ``ast.parse`` and searched for
text. Each test changes one thing in a good candidate (the first candidate, copied under a
temporary staging folder) and expects the check to name that thing, with every other problem
listed too.
"""

import json
import re
import stat
from pathlib import Path

import pytest

from scriptfy import plan, staging
from tests.staging_helpers import MANIFEST, Stage, make_fifo, put_manifest, read, write


@pytest.fixture
def stage(tmp_path):
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def check(stage, original=("SKILL.md",)):
    return staging.inspect(stage.folder, stage.frozen_record(), original)


def problems(stage) -> list[str]:
    return check(stage)["problems"]


def has(found: list[str], needle: str) -> bool:
    return any(re.search(needle, p) for p in found)


def manifest(stage) -> dict:
    return json.loads(read(stage.folder, MANIFEST))


def change_manifest(stage, **change) -> None:
    data = manifest(stage) | change
    put_manifest(stage.folder, data)


# --- the good candidate


def test_the_good_candidate_has_no_problems(stage):
    report = check(stage)
    assert report["problems"] == []
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", report["candidate_hash"])
    assert report["sealed"] is False


def test_the_files_are_listed_with_size_hash_and_whether_the_original_has_them(stage):
    report = check(stage)
    names = [f["path"] for f in report["files"]]
    assert names == sorted(names)
    assert set(names) == {
        "SKILL.md", "scripts/run.py", "input.schema.json", "output.schema.json",
        "result.schema.json", MANIFEST,
    }  # fmt: skip
    by_name = {f["path"]: f for f in report["files"]}
    assert by_name["SKILL.md"]["in_original"] is True
    assert by_name["scripts/run.py"]["in_original"] is False
    for entry in report["files"]:
        path = stage.folder / entry["path"]
        assert entry["size"] == path.stat().st_size
        assert entry["sha256"] == plan.file_hash(path)


# --- AT-0302-09: composition


@pytest.mark.parametrize("name", ["notes.txt", "scripts/extra.py", "scripts/__pycache__/x.pyc",
                                  "references/deep/er.md", ".env", "run.py"])  # fmt: skip
def test_a_file_that_is_not_allowed_is_named(stage, name):
    write(stage.folder, name, "x = 1\n")
    assert has(problems(stage), rf"{re.escape(name)}: not an allowed file")


@pytest.mark.parametrize("name", ["SKILL.md", "scripts/run.py", "input.schema.json",
                                  "output.schema.json", "result.schema.json", MANIFEST])  # fmt: skip  # noqa: E501
def test_a_missing_file_is_named(stage, name):
    (stage.folder / name).unlink()
    assert has(problems(stage), rf"{re.escape(name)}: missing")


def test_every_problem_is_listed_not_only_the_first(stage):
    (stage.folder / "SKILL.md").unlink()
    write(stage.folder, "notes.txt", "x")
    write(stage.folder, "scripts/run.py", "import subprocess\n")
    found = problems(stage)
    assert has(found, "SKILL.md: missing")
    assert has(found, "notes.txt: not an allowed file")
    assert has(found, "subprocess")
    assert len(found) >= 3


def test_a_file_that_is_a_link_is_refused_and_not_followed(stage, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret outside the candidate\n")
    (stage.folder / "SKILL.md").unlink()
    Path(stage.folder / "SKILL.md").symlink_to(outside)
    found = problems(stage)
    assert has(found, "SKILL.md: is a link")
    assert not has(found, "secret outside")


def test_a_folder_that_is_a_link_is_refused(stage, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "run.py").write_text("x = 1\n")
    for child in (stage.folder / "scripts").iterdir():
        child.unlink()
    (stage.folder / "scripts").rmdir()
    Path(stage.folder / "scripts").symlink_to(other)
    assert has(problems(stage), "scripts: is a link")


def test_a_pipe_in_place_of_a_file_is_refused_without_opening_it(stage):
    (stage.folder / "SKILL.md").unlink()
    make_fifo(stage.folder / "SKILL.md")
    assert has(problems(stage), "SKILL.md: is not a regular file")


def test_a_file_over_128_kib_is_refused(stage):
    write(stage.folder, "scripts/run.py", "# " + "x" * (128 * 1024) + "\n")
    assert has(problems(stage), "scripts/run.py: larger than 128 KiB")


def test_the_whole_candidate_over_512_kib_is_refused(stage):
    for index in range(1, 6):
        write(stage.folder, f"references/part{index}.md", "y" * (120 * 1024))
    found = problems(stage)
    assert has(found, "larger than 512 KiB in all")


def test_more_than_twenty_files_are_refused(stage):
    for index in range(1, 21):
        write(stage.folder, f"references/n{index:02d}.md", "x\n")
    assert has(problems(stage), "more than 20 files")


@pytest.mark.parametrize("name", ["SKILL.md", "scripts/run.py", "input.schema.json"])
def test_a_file_that_is_not_utf8_is_refused(stage, name):
    write(stage.folder, name, b"\xff\xfe\x00bad")
    assert has(problems(stage), rf"{re.escape(name)}: not valid UTF-8")


def test_a_requirements_lock_is_refused_when_the_plan_has_no_packages(stage):
    write(stage.folder, "requirements.lock", "somepkg==1.0 --hash=sha256:" + "0" * 64 + "\n")
    put_manifest(stage.folder, stage.fresh_manifest())
    assert has(problems(stage), "requirements.lock: not allowed when the plan lists no packages")


def test_the_folder_must_exist_and_be_a_real_folder(stage, tmp_path):
    missing = tmp_path / "nowhere"
    assert has(staging.inspect(missing, stage.frozen_record(), ())["problems"], "staging folder")
    plain = tmp_path / "plain"
    plain.write_text("x")
    assert has(staging.inspect(plain, stage.frozen_record(), ())["problems"], "staging folder")
    link = tmp_path / "link"
    Path(link).symlink_to(stage.folder)
    assert has(staging.inspect(link, stage.frozen_record(), ())["problems"], "staging folder")


# --- AT-0302-10: the manifest


def test_the_manifest_is_the_first_to_be_read_and_must_be_an_object(stage):
    write(stage.folder, MANIFEST, "[]")
    assert has(problems(stage), "manifest: must be a JSON object")
    write(stage.folder, MANIFEST, "{")
    assert has(problems(stage), "manifest: not valid JSON")
    write(stage.folder, MANIFEST, '{"a": 1, "a": 2}')
    assert has(problems(stage), "manifest: .*duplicate key")
    write(stage.folder, MANIFEST, '{"schema_version": NaN}')
    assert has(problems(stage), "manifest: not valid JSON")


@pytest.mark.parametrize(
    "key",
    ["schema_version", "generated_by", "source_id", "source_hash", "plan_hash", "candidate_hash",
     "generated_name", "runtime", "dependencies", "provenance", "files"],
)  # fmt: skip
def test_a_missing_manifest_key_is_named(stage, key):
    data = manifest(stage)
    del data[key]
    put_manifest(stage.folder, data)
    assert has(problems(stage), rf"manifest: missing key {key}")


@pytest.mark.parametrize("extra", ["fallback", "fallback_to_original", "original_path", "note"])
def test_an_unknown_manifest_key_is_refused_and_so_is_any_way_back_to_the_original(stage, extra):
    change_manifest(stage, **{extra: "csv-sales-summary"})
    assert has(problems(stage), rf"manifest: unknown key {extra}")


@pytest.mark.parametrize(
    ("key", "value", "needle"),
    [
        ("schema_version", 2, "schema_version"),
        ("generated_by", "someone", "generated_by"),
        ("source_id", "personal:other/skill", "source_id"),
        ("source_hash", "sha256:" + "1" * 64, "source_hash"),
        ("plan_hash", "sha256:" + "2" * 64, "plan_hash"),
        ("generated_name", "other-scriptfy", "generated_name"),
        ("candidate_hash", "not-a-hash", "candidate_hash"),
        ("files", ["SKILL.md"], "files"),
        ("provenance", {"derived_from": "elsewhere"}, "provenance"),
        ("dependencies", {"packages": ["requests"]}, "dependencies"),
    ],
)
def test_a_manifest_value_that_differs_from_the_plan_is_named(stage, key, value, needle):
    change_manifest(stage, **{key: value})
    assert has(problems(stage), rf"manifest: .*{needle}")


def test_the_files_list_must_match_the_folder_exactly(stage):
    data = manifest(stage)
    data["files"] = data["files"] + ["references/ghost.md"]
    put_manifest(stage.folder, data)
    assert has(problems(stage), "manifest: files lists references/ghost.md")
    data["files"] = [f for f in data["files"] if f != "references/ghost.md"][:-1]
    put_manifest(stage.folder, data)
    assert has(problems(stage), "manifest: files does not list")


def runtime(stage, **change) -> None:
    data = manifest(stage)
    data["runtime"] = data["runtime"] | change
    put_manifest(stage.folder, data)


@pytest.mark.parametrize(
    ("change", "needle"),
    [
        ({"language": "shell"}, "runtime.language"),
        ({"version": "2.7"}, "runtime.version"),
        ({"entry": "run.py"}, "runtime.entry"),
        ({"entry": "../run.py"}, "runtime.entry"),
        ({"command": "python3 scripts/run.py"}, "runtime.command"),
        ({"command": ["sh", "-c", "python3 scripts/run.py"]}, "runtime.command"),
        ({"command": ["python3", "scripts/run.py", "{input}; rm -rf /"]}, "runtime.command"),
        ({"command": ["python3", "scripts/run.py", "{home}"]}, "runtime.command"),
        ({"command": ["python3", "scripts/other.py", "{input}", "{output_dir}"]}, "runtime.command"),  # noqa: E501
        ({"command": ["python3", "scripts/run.py", "--input", "{input}"]}, "runtime.command"),
        ({"command": []}, "runtime.command"),
        ({"timeout_seconds": 61}, "runtime.timeout_seconds"),
        ({"timeout_seconds": 0}, "runtime.timeout_seconds"),
        ({"timeout_seconds": True}, "runtime.timeout_seconds"),
        ({"stdout_max_bytes": 16385}, "runtime.stdout_max_bytes"),
        ({"stdout_max_bytes": -1}, "runtime.stdout_max_bytes"),
        ({"extra": 1}, "runtime: unknown key extra"),
    ],
)  # fmt: skip
def test_a_runtime_that_breaks_the_contract_is_named(stage, change, needle):
    runtime(stage, **change)
    assert has(problems(stage), re.escape(needle))


def test_the_manifest_may_not_be_a_link_or_large(stage):
    write(stage.folder, MANIFEST, "{" + " " * 70000 + "}")
    assert has(problems(stage), "manifest:")


# --- AT-0302-11: the three schemas are the plan's


@pytest.mark.parametrize(
    ("name", "path"),
    [
        ("input.schema.json", ("contract", "input", "schema")),
        ("output.schema.json", ("contract", "output", "schema")),
        ("result.schema.json", ("contract", "output", "result", "schema")),
    ],
)
def test_a_schema_that_differs_from_the_plan_is_refused(stage, name, path):
    schema = json.loads(read(stage.folder, name))
    schema["x-extra"] = True
    write(stage.folder, name, json.dumps(schema))
    found = problems(stage)
    assert has(found, rf"{re.escape(name)}: differs from the plan")
    assert len([p for p in found if "differs from the plan" in p]) == 1


def test_the_same_schema_in_another_key_order_and_layout_is_accepted(stage):
    schema = json.loads(read(stage.folder, "input.schema.json"))
    write(stage.folder, "input.schema.json", json.dumps(schema, sort_keys=True, indent=4))
    assert problems(stage) == []


@pytest.mark.parametrize("text", ["{", '{"a": 1, "a": 2}', "[NaN]", "", "null", "[]"])
def test_a_schema_that_is_not_one_json_object_is_refused(stage, text):
    write(stage.folder, "output.schema.json", text)
    assert has(problems(stage), r"output\.schema\.json: ")


# --- AT-0302-12: SKILL.md


SKILL_OK = (
    "---\nname: {name}\ndescription: Summarize a sales CSV with a script.\n---\n\n"
    "Run `scripts/run.py` as the manifest says.\n"
)


def skill(stage, text: str) -> None:
    write(stage.folder, "SKILL.md", text.format(name=stage.alias))


def test_a_minimal_skill_md_is_accepted(stage):
    skill(stage, SKILL_OK)
    assert problems(stage) == []


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("---\nname: other-scriptfy\ndescription: d\n---\nscripts/run.py\n", "name"),
        ("---\nname: {name}\n---\nscripts/run.py\n", "description"),
        ("---\nname: {name}\ndescription: ''\n---\nscripts/run.py\n", "description"),
        ("---\nname: {name}\ndescription: d\nallowed-tools: Bash\n---\nscripts/run.py\n", "allowed-tools"),  # noqa: E501
        ("---\nname: {name}\ndescription: d\nhooks: x\n---\nscripts/run.py\n", "hooks"),
        ("---\nname: {name}\ndescription: d\ndisable-model-invocation: false\n---\nscripts/run.py\n", "disable-model-invocation"),  # noqa: E501
        ("No frontmatter. scripts/run.py\n", "frontmatter"),
        ("---\nname: {name}\ndescription: d\n---\nNo mention of the program.\n", r"scripts/run\.py"),  # noqa: E501
        ("---\nname: {name}\ndescription: d\n---\nscripts/run.py\n" + "x" * 4200, "4 KiB"),
        ("---\nname: {name}\ndescription: " + "d" * 1100 + "\n---\nscripts/run.py\n", "description"),  # noqa: E501
    ],
)  # fmt: skip
def test_a_skill_md_that_breaks_the_rules_is_refused(stage, text, needle):
    skill(stage, text)
    assert has(problems(stage), rf"SKILL\.md: .*{needle}")


# --- AT-0302-13: the code


def code(stage, text: str) -> None:
    write(stage.folder, "scripts/run.py", text)


def test_the_code_must_parse_and_the_check_does_not_run_it(stage):
    code(stage, "def broken(:\n")
    assert has(problems(stage), r"scripts/run\.py: not valid Python")


@pytest.mark.parametrize("text", ["\x00", "(" * 100000])
def test_hostile_source_is_a_problem_not_a_crash(stage, text):
    code(stage, text)
    assert has(problems(stage), r"scripts/run\.py: ")


@pytest.mark.parametrize(
    "line",
    [
        "import requests", "from numpy import array", "import yaml as y",
        "from . import sibling", "from .. import sibling",
    ],
)  # fmt: skip
def test_an_import_outside_the_standard_library_is_refused(stage, line):
    code(stage, line + "\n")
    assert has(problems(stage), r"scripts/run\.py: .*(import|not in the standard library)")


def test_a_package_the_plan_lists_may_be_imported(stage):
    document = stage.frozen_record()
    document["plan"]["contract"]["dependencies"]["packages"] = ["requests"]
    folder = stage.folder
    write(folder, "requirements.lock", "requests==2.32.3 --hash=sha256:" + "0" * 64 + "\n")
    put_manifest(folder, stage.fresh_manifest(dependencies={"packages": ["requests"]}))
    code(stage, "import requests\n\nprint(requests)\n")  # used: L002 (STEP 03-03) is a lint
    found = staging.inspect(folder, document, ())["problems"]
    assert not has(found, "requests")


@pytest.mark.parametrize(
    "line",
    [
        "import subprocess", "import subprocess as sp", "from subprocess import run",
        "import ctypes", "import importlib", "from importlib import import_module",
        "import multiprocessing", "import pickle", "import os, subprocess",
        "def f():\n    import subprocess\n",
    ],
)  # fmt: skip
def test_a_module_that_runs_other_programs_is_refused(stage, line):
    code(stage, line + "\n")
    assert has(
        problems(stage),
        r"scripts/run\.py: .*(imports|import of) .*(subprocess|ctypes|importlib|multiprocessing|pickle)",  # noqa: E501
    )


@pytest.mark.parametrize(
    "line",
    ["eval('1')", "exec('x=1')", "compile('1', 'f', 'eval')", "__import__('os')",
     "os.system('ls')", "os.popen('ls')", "os.execv('/bin/sh', [])", "os.execvp('sh', [])",
     "os.spawnl(0, 'sh')", "os.fork()", "os.posix_spawn('sh', [], {})"],
)  # fmt: skip
def test_a_call_that_runs_text_or_programs_is_refused(stage, line):
    code(stage, "import os\n" + line + "\n")
    assert has(problems(stage), r"scripts/run\.py: .*call to")


@pytest.mark.parametrize(
    "line",
    ["import socket", "import ssl", "import http.client", "from urllib import request",
     "import urllib.request", "import ftplib", "import smtplib", "import xmlrpc.client",
     "import telnetlib", "import asyncio"],
)  # fmt: skip
def test_the_network_is_refused_when_the_plan_names_no_domain(stage, line):
    code(stage, line + "\n")
    assert has(problems(stage), r"scripts/run\.py: .*network")


def test_the_network_modules_are_allowed_when_the_plan_names_a_domain(stage):
    document = stage.frozen_record()
    document["plan"]["contract"]["allowed_domains"] = ["example.com"]
    code(stage, "import urllib.request\n")
    found = staging.inspect(stage.folder, document, ())["problems"]
    assert not has(found, "network")


def test_ordinary_standard_library_code_passes(stage):
    code(
        stage,
        "import argparse\nimport csv\nimport json\nimport sys\nfrom decimal import Decimal\n"
        "from pathlib import Path\n\n\ndef main():\n"
        "    print(argparse, csv, json, sys, Decimal, Path)\n    return 0\n",  # all used: L002
    )
    assert problems(stage) == []


# --- AT-0302-14: secrets, paths, test data


@pytest.mark.parametrize(
    "line",
    [
        "-----BEGIN RSA PRIVATE KEY-----",
        "key = 'AKIAIOSFODNN7EXAMPLE'",
        "token = 'ghp_" + "a" * 36 + "'",
        "token = 'github_pat_" + "b" * 30 + "'",
        "slack = 'xoxb-1234567890-abcdefghij'",
        "api = 'sk-" + "c" * 32 + "'",
        "password = 'hunter2hunter2'",
        "API_KEY: \"abcdefghijklmnop\"",
        "secret='s3cr3t-value-here'",
        "Authorization: Bearer " + "d" * 40,
    ],
)  # fmt: skip
def test_text_that_looks_like_a_secret_is_refused_in_any_file(stage, line):
    write(stage.folder, "scripts/run.py", f"# {line}\n" if line.startswith("-") else f"{line}\n")
    assert has(problems(stage), r"scripts/run\.py: .*secret")
    skill(stage, SKILL_OK + "\n" + line + "\n")
    assert has(problems(stage), r"SKILL\.md: .*secret")


@pytest.mark.parametrize(
    "line",
    ["p = '/Users/someone/data.csv'", "p = '/home/someone/x'", "p = '~/notes'",
     "p = '.ssh/id_rsa'", "p = '.aws/credentials'", "p = '/root/.bashrc'"],
)  # fmt: skip
def test_a_home_or_credential_path_is_refused(stage, line):
    write(stage.folder, "scripts/run.py", line + "\n")
    assert has(problems(stage), r"scripts/run\.py: .*(home|credential) path")


@pytest.mark.parametrize(
    "line",
    ["# the password column is not used", "def tokenize(text): return text.split()",
     "sk = 'sk-short'", "# AKIA is a prefix", "user_home = None", "password_length = 12",
     "# see ~ for tilde"],
)  # fmt: skip
def test_ordinary_words_are_not_taken_for_secrets(stage, line):
    write(stage.folder, "scripts/run.py", line + "\n")
    assert problems(stage) == []


@pytest.mark.parametrize("case", ["csv-01-normal", "csv-04-missing-column"])
@pytest.mark.parametrize("which", ["input.csv", "expected.json"])
def test_a_file_with_the_content_of_a_visible_case_is_refused(stage, case, which):
    data = (stage.cases / case / which).read_bytes()
    write(stage.folder, "references/data.md", data)
    put_manifest(stage.folder, stage.fresh_manifest())
    assert has(problems(stage), r"references/data\.md: .*same content as a test case")


@pytest.mark.parametrize("case", ["csv-06-independent-normal", "csv-08-independent-three-decimals"])
def test_a_file_with_the_content_of_an_independent_case_is_refused_without_naming_it(stage, case):
    data = (stage.cases / case / "input.csv").read_bytes()
    write(stage.folder, "references/data.md", data)
    put_manifest(stage.folder, stage.fresh_manifest())
    found = problems(stage)
    assert has(found, r"same content as a test case")
    assert not has(found, "independent") and not has(found, "csv-0[678]")


# --- AT-0302-18: the candidate hash and the seal


def test_the_hash_does_not_depend_on_the_order_the_files_were_made_in(stage, tmp_path):
    first = check(stage)["candidate_hash"]
    other = staging.staging_dir(tmp_path / "second-state", stage.digest, stage.alias)
    other.mkdir(parents=True)
    names = ["SKILL.md", "scripts/run.py", "input.schema.json", "output.schema.json",
             "result.schema.json", MANIFEST]  # fmt: skip
    for name in reversed(names):  # the opposite order
        write(other, name, (stage.folder / name).read_bytes())
    assert staging.inspect(other, stage.frozen_record(), ())["candidate_hash"] == first


@pytest.mark.parametrize("name", ["SKILL.md", "scripts/run.py", "input.schema.json"])
def test_one_changed_byte_in_a_file_changes_the_hash(stage, name):
    before = check(stage)["candidate_hash"]
    path = stage.folder / name
    path.write_bytes(path.read_bytes() + b" ")
    assert check(stage)["candidate_hash"] != before


def test_a_manifest_field_changes_the_hash_but_the_hash_field_does_not(stage):
    before = check(stage)["candidate_hash"]
    change_manifest(stage, candidate_hash="sha256:" + "9" * 64)
    assert check(stage)["candidate_hash"] == before
    runtime(stage, timeout_seconds=30)
    assert check(stage)["candidate_hash"] != before


def test_seal_writes_the_hash_into_the_manifest_and_nothing_else(stage):
    others = {n: (stage.folder / n).read_bytes() for n in
              ["SKILL.md", "scripts/run.py", "input.schema.json"]}  # fmt: skip
    before = manifest(stage)
    digest = staging.seal(stage.folder, stage.frozen_record(), ("SKILL.md",))
    after = manifest(stage)
    assert after.pop("candidate_hash") == digest
    before.pop("candidate_hash")
    assert after == before
    for name, data in others.items():
        assert (stage.folder / name).read_bytes() == data
    report = check(stage)
    assert report["problems"] == [] and report["sealed"] is True
    assert report["candidate_hash"] == digest
    assert sorted(p.name for p in stage.folder.iterdir()) == sorted(
        ["SKILL.md", "scripts", "input.schema.json", "output.schema.json",
         "result.schema.json", MANIFEST]
    )  # fmt: skip


def test_sealing_again_changes_nothing(stage):
    staging.seal(stage.folder, stage.frozen_record(), ())
    before = (stage.folder / MANIFEST).read_bytes()
    inode = (stage.folder / MANIFEST).stat().st_ino
    staging.seal(stage.folder, stage.frozen_record(), ())
    assert (stage.folder / MANIFEST).read_bytes() == before
    assert (stage.folder / MANIFEST).stat().st_ino == inode


def test_a_candidate_with_a_problem_is_not_sealed(stage):
    write(stage.folder, "notes.txt", "x")
    before = (stage.folder / MANIFEST).read_bytes()
    with pytest.raises(staging.StagingError, match="not an allowed file"):
        staging.seal(stage.folder, stage.frozen_record(), ())
    assert (stage.folder / MANIFEST).read_bytes() == before


@pytest.mark.parametrize(
    "tamper",
    [
        lambda f: (f / "scripts/run.py").write_bytes((f / "scripts/run.py").read_bytes() + b"#\n"),
        lambda f: (f / "SKILL.md").write_bytes((f / "SKILL.md").read_bytes() + b" "),
        lambda f: write(f, "references/more.md", "x"),
    ],
    ids=["code", "skill", "new file"],
)
def test_a_change_after_the_seal_is_found(stage, tamper):
    staging.seal(stage.folder, stage.frozen_record(), ())
    tamper(stage.folder)
    found = problems(stage)
    assert found and (
        has(found, "candidate_hash does not match") or has(found, "not an allowed file")
    )


def test_a_manifest_edit_after_the_seal_is_found(stage):
    staging.seal(stage.folder, stage.frozen_record(), ())
    runtime(stage, timeout_seconds=30)
    assert has(problems(stage), "candidate_hash does not match")


def test_the_seal_leaves_the_manifest_with_private_permissions(stage):
    staging.seal(stage.folder, stage.frozen_record(), ())
    assert stat.S_IMODE((stage.folder / MANIFEST).stat().st_mode) == 0o600


# --- the staging folder itself


def test_the_staging_path_is_fixed_by_the_plan_hash_and_the_alias(stage, tmp_path):
    path = staging.staging_dir(tmp_path / "s", "sha256:" + "ab" * 32, "csv-sales-summary-scriptfy")
    assert path == tmp_path / "s" / "staging" / ("ab" * 8) / "csv-sales-summary-scriptfy"


@pytest.mark.parametrize(
    "alias", ["", "../x-scriptfy", "a/b-scriptfy", "A-scriptfy", "x", "x-scriptfy/"]
)
def test_an_alias_that_is_not_a_plain_name_is_refused(tmp_path, alias):
    with pytest.raises(staging.StagingError):
        staging.staging_dir(tmp_path, "sha256:" + "ab" * 32, alias)


def test_prepare_makes_an_empty_private_folder(tmp_path):
    folder = staging.prepare(tmp_path / "state", "sha256:" + "cd" * 32, "x-scriptfy")
    assert folder.is_dir() and list(folder.iterdir()) == []
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE(folder.parent.stat().st_mode) == 0o700


def test_prepare_never_reuses_a_folder(tmp_path):
    staging.prepare(tmp_path, "sha256:" + "cd" * 32, "x-scriptfy")
    with pytest.raises(staging.StagingError, match="already"):
        staging.prepare(tmp_path, "sha256:" + "cd" * 32, "x-scriptfy")


def test_create_never_reuses_a_folder_made_after_reserve(tmp_path):
    """Between ``reserve`` and ``create`` another process may make the folder: it is not used."""
    target = staging.reserve(tmp_path, "sha256:" + "cd" * 32, "x-scriptfy")
    target.mkdir(mode=0o700)
    (target / "left-behind.txt").write_text("not ours", encoding="utf-8")
    with pytest.raises(staging.StagingError, match="already"):
        staging.create(target)
    assert [p.name for p in target.iterdir()] == ["left-behind.txt"]


def test_prepare_refuses_a_state_folder_that_is_a_link(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "staging").mkdir()
    link = tmp_path / "link"
    Path(tmp_path / "state-staging-link").symlink_to(real / "staging")
    state = tmp_path / "state"
    state.mkdir()
    Path(state / "staging").symlink_to(real / "staging")
    with pytest.raises(staging.StagingError):
        staging.prepare(state, "sha256:" + "cd" * 32, "x-scriptfy")
    assert list((real / "staging").iterdir()) == [] and not link.exists()
