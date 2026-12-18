"""AT-0413-01/02: `runtime.min_python` is written into design section 9.2, and the wording matches
what STEP 04-09 implemented. Nothing else in the design changes.

As in ``test_design_section_8_2.py`` the old design document is not kept in the repository: the
test takes BOTH added paragraphs (section 8.2 of STEP 04-09, section 9.2 of STEP 04-13) out and
checks the sha256 of what is left against the sha256 the document had before STEP 04-09. The
wording is checked against the code (``staging``, ``deployment``, ``hostpython``): if either
changes alone, a test fails.
"""

import hashlib

from scriptfy import deployment, hostpython, staging
from tests.conftest import REPO_ROOT
from tests.unit.test_design_section_8_2 import ADDED as ADDED_8_2
from tests.unit.test_design_section_8_2 import OLD_DESIGN_SHA256, PLAN_SHA256

ANCHOR = (
    "完全型はAIを起動せずにCLIで動作可能とする。Claude Codeから起動した場合は指示読み込みや"
    "呼出し自体のトークンが発生し得る。\n"
)
ADDED = (
    "\n実行するPythonの版。変換候補はコンテナ（現行の参照ランナーはPython 3.12）で検証される"
    "が、適用後にClaude Codeから起動されたときは、利用者の計算機の `python3` がコンテナの外で"
    "実行する。検証に通った候補が、この版の違いで適用後に動かなくなることを防ぐため、マニ"
    "フェストは任意のキー `runtime.min_python`（候補が必要とする最も古いPythonの版。`3.8` から"
    " `3.19` までの `3.X` 形式の文字列）を宣言できる。形式が正しくなければ、候補の検査で不合格"
    "にする。宣言した候補は、適用（`convert deploy`。`--preview` も同じ）の前に、利用者の計算機"
    "の `python3` の版を1回だけ確かめる（版を表示するだけのプロセスで、候補も入力も動かさな"
    "い）。版が足りないとき（`host_python_too_old`）と、版が読めないとき"
    "（`host_python_unknown`）は、適用せずに止め（終了コード3）、承認は使わない。宣言しない"
    "候補は従来どおり止めず、「宣言がなく、確かめていない」と表示する。このキーは必須ではな"
    "く、契約のほかの項目と、承認が束縛するハッシュを変えない。版の確認は互換性の目安であり、"
    "静的検査・隔離実行・承認の代わりにならない。\n"
)
DESIGN = REPO_ROOT / "docs" / "01_Scriptfy_設計書.md"
PLAN = REPO_ROOT / "docs" / "02_Scriptfy_実装計画書.md"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_the_paragraph_is_in_the_design_exactly_once_and_inside_section_9_2():
    text = DESIGN.read_text(encoding="utf-8")
    assert text.count(ADDED) == 1
    start = text.index("### 9.2 ランタイム契約")
    end = text.index("## 10. セキュリティ・隔離")
    assert start < text.index(ADDED) < end
    assert text.count(ANCHOR + ADDED) == 1  # at the end of 9.2, after the last paragraph


def test_taking_both_added_paragraphs_out_gives_exactly_the_old_design():
    text = DESIGN.read_text(encoding="utf-8").replace(ADDED, "").replace(ADDED_8_2, "")
    assert sha(text.encode("utf-8")) == OLD_DESIGN_SHA256


def test_the_implementation_plan_is_unchanged():
    assert sha(PLAN.read_bytes()) == PLAN_SHA256


# ------------------------------------------------ the wording matches the implementation


def test_the_key_is_the_optional_runtime_key_of_the_staging_code():
    assert staging.OPTIONAL_RUNTIME_KEYS == ("min_python",)
    assert "`runtime.min_python`" in ADDED and "任意" in ADDED and "必須ではなく" in ADDED


def test_the_range_3_8_to_3_19_is_what_the_code_accepts():
    for ok in ("3.8", "3.9", "3.10", "3.19"):
        assert staging._min_python_ok(ok), ok
    for bad in ("3.7", "3.20", "3.9.1", "3", "4.0", 3.9, None, "3.09"):
        assert not staging._min_python_ok(bad), bad
    assert "`3.8` から `3.19`" in ADDED and "`3.X` 形式" in ADDED


def test_a_wrong_form_fails_the_check_of_the_candidate():
    runtime = {k: "x" for k in staging.RUNTIME_KEYS} | {"min_python": "3.7"}
    problems = staging._runtime_problems(runtime, {"contract": {"dependencies": {"runtime": "x"}}})
    assert any("min_python" in p for p in problems)
    assert "候補の検査で不合格" in ADDED


def test_the_two_stops_and_the_exit_code_are_those_of_the_code():
    assert deployment.EXIT_REFUSED == 3 and "終了コード3" in ADDED
    for code in ("host_python_too_old", "host_python_unknown"):
        assert deployment.STOPS[code][0] == deployment.EXIT_REFUSED
        assert f"`{code}`" in ADDED


def test_the_stop_uses_no_approval_and_a_missing_declaration_does_not_stop():
    too_old = {"status": "too_old", "declared": "3.9", "found": "3.8.0", "reason": None}
    unknown = {"status": "unknown", "declared": "3.9", "found": None, "reason": "x"}
    assert deployment._host_python_stop(too_old)["code"] == "host_python_too_old"
    assert deployment._host_python_stop(unknown)["code"] == "host_python_unknown"
    fact = deployment.host_python_fact(None, None)  # nothing declared
    assert fact["status"] == "not_declared" and deployment._host_python_stop(fact) is None
    assert deployment.host_python_fact("3.9", {"found": "3.9.6", "reason": None})["status"] == "ok"
    assert "承認は使わない" in ADDED and "宣言がなく、確かめていない" in ADDED


def test_the_one_version_check_only_prints_the_version():
    assert hostpython.CODE == "import sys; print('%d.%d.%d' % sys.version_info[:3])"
    text = (REPO_ROOT / "src" / "scriptfy" / "hostpython.py").read_text(encoding="utf-8")
    assert '"-I", "-c", CODE' in text  # no candidate and no input file is run
    assert "候補も入力も動かさない" in ADDED and "版を表示するだけ" in ADDED
