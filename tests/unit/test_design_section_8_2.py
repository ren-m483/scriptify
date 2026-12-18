"""AT-0409-01: proposal 6 is added to design section 8.2 and nothing else in the design changes.

The old design document is not kept in the repository, so the test takes the added paragraph out
and checks the sha256 of what is left against the sha256 the document had before (recorded in
ADR 0010 section 13 and the status ledger). The implementation plan must not change at all.
"""

import hashlib

from tests.conftest import REPO_ROOT

OLD_DESIGN_SHA256 = "9aa727b1c6f16c334186ac72f579a838fb05dae8525bed0fff5536bc0496391b"
PLAN_SHA256 = "e191d59a589de861f236870fd62057ac442a590794535f907c1e4467ff478060"

ADDED = (
    "\n事前の見込み（効果の余地）。効果の測定（§12）の前に、元Skillの実測（合計トークンの中央値 "
    "O_tokens、実時間の中央値 O_wall。同じ条件で3回以上）と、候補の下限（同じ型の候補が1回の"
    "実行で必ず使う量の実測。合計トークンの中央値 F_tokens、実時間の中央値 F_wall。測った "
    "Claude Codeの版・モデルとともに記録する）から、次のどちらかを満たすものだけを変換の対象に"
    "する。(1) トークン: O_tokens ≥ F_tokens ÷ 0.70（30%減らせる余地がある）。(2) 時間: "
    "O_tokens ≥ F_tokens（トークンが増えない）かつ O_wall ≥ F_wall ÷ 0.80（20%短くできる余地が"
    "ある）。どちらも満たさないものは「保留」（元が軽く、削減の余地がない）とし、その理由を記録"
    "する。元の実測がないものは `unknown` とし、架空の値で埋めない。この条件は対象を選ぶだけで、"
    "効果の測定（ADR 0006）の判定を代えず、閾値（30%・20%）も変えない。点数には混ぜず、権利・"
    "安全性と同じく点数で相殺できない条件とする。下限は測ったClaude Codeの版・モデルでのみ有効"
    "で、版が変わったら測り直す。\n"
)
DESIGN = REPO_ROOT / "docs" / "01_Scriptfy_設計書.md"
PLAN = REPO_ROOT / "docs" / "02_Scriptfy_実装計画書.md"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_the_paragraph_is_in_the_design_exactly_once_and_inside_section_8_2():
    text = DESIGN.read_text(encoding="utf-8")
    assert text.count(ADDED) == 1
    start = text.index("### 8.2 変換候補順位")
    end = text.index("### 8.3 技術選択")
    assert start < text.index(ADDED) < end


def test_taking_the_paragraph_out_gives_exactly_the_old_design():
    """STEP 04-13 added one paragraph to section 9.2 (``test_design_section_9_2.py``); it is taken
    out too, so the guarantee is the same: nothing else in the design changed since the old one."""
    from tests.unit.test_design_section_9_2 import ADDED as ADDED_9_2  # noqa: PLC0415

    text = DESIGN.read_text(encoding="utf-8").replace(ADDED, "").replace(ADDED_9_2, "")
    assert sha(text.encode("utf-8")) == OLD_DESIGN_SHA256


def test_the_implementation_plan_is_unchanged():
    assert sha(PLAN.read_bytes()) == PLAN_SHA256


def test_the_paragraph_keeps_the_agreed_numbers():
    for part in ("÷ 0.70", "÷ 0.80", "30%", "20%", "3回以上", "`unknown`", "ADR 0006"):
        assert part in ADDED
