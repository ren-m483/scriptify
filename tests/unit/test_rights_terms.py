"""AT-0202-01..03: reading license texts and turning them into rights (acceptance.md)."""

import pytest

from scriptfy import rights
from tests.rights_helpers import (
    APACHE_TEXT,
    BSD2_TEXT,
    BSD3_TEXT,
    ISC_TEXT,
    MIT_TEXT,
    NOTICE_TEXT,
    PROPRIETARY_TEXT,
    license_files,
)


def terms(text: str) -> dict:
    return rights.read_terms(text.encode())


@pytest.mark.parametrize(
    ("text", "license_id"),
    [
        (MIT_TEXT, "MIT"),
        (APACHE_TEXT, "Apache-2.0"),
        (BSD2_TEXT, "BSD-2-Clause"),
        (BSD3_TEXT, "BSD-3-Clause"),
        (ISC_TEXT, "ISC"),
    ],
)
def test_known_permissive_licenses_are_recognised(text, license_id):
    assert terms(text) == {"license_id": license_id, "restrictions": [], "complete": True}


def test_recognition_ignores_case_line_breaks_and_punctuation():
    squashed = " ".join(MIT_TEXT.split()).upper().replace(",", ";")
    assert terms(squashed)["license_id"] == "MIT"


@pytest.mark.parametrize(
    "text", ["", "All rights reserved.", "Do what you like with it.", "GPL maybe? Ask me."]
)
def test_other_texts_are_not_guessed(text):
    assert terms(text)["license_id"] is None


def test_a_license_that_is_only_named_is_not_recognised():
    assert terms("MIT License\n\nCopyright (c) 2026 Example Vendor\n")["license_id"] is None
    assert terms("Apache-2.0")["license_id"] is None


def test_a_file_that_cannot_be_read_completely_says_nothing():
    for raw in (b"\xff\xfe\x00broken", (MIT_TEXT * 1000).encode()):
        assert rights.read_terms(raw) == {
            "license_id": None,
            "restrictions": [],
            "complete": False,
        }
    just_fits = (MIT_TEXT + " " * (64 * 1024 - len(MIT_TEXT))).encode()
    assert len(just_fits) == 64 * 1024
    assert rights.read_terms(just_fits)["complete"] is True


@pytest.mark.parametrize(
    ("phrase", "code"),
    [
        ("No modification", "no_modification"),
        ("no modifications are allowed", "no_modification"),
        ("No derivative works", "no_modification"),
        ("You may not modify this", "no_modification"),
        ("You must not modify this", "no_modification"),
        ("You shall not modify this", "no_modification"),
        ("agrees not to modify the files", "no_modification"),
        ("No redistribution", "no_redistribution"),
        ("You may not redistribute it", "no_redistribution"),
        ("you must not redistribute it", "no_redistribution"),
        ("You shall not redistribute it", "no_redistribution"),
        ("agrees not to redistribute", "no_redistribution"),
        ("you may not distribute copies", "no_redistribution"),
        ("You must not distribute copies", "no_redistribution"),
        ("You shall not distribute copies", "no_redistribution"),
        ("No distribution", "no_redistribution"),
        ("For internal use only", "no_redistribution"),
        ("For personal use only", "no_redistribution"),
        ("For personal use only", "no_commercial_use"),
        ("Non-commercial use only", "no_commercial_use"),
        ("noncommercial", "no_commercial_use"),
        ("No commercial use", "no_commercial_use"),
        ("Not for commercial purposes", "no_commercial_use"),
        ("It may not be used commercially", "no_commercial_use"),
        ("You may not analyze this text", "no_analysis"),
        ("This text may not be analyzed", "no_analysis"),
        ("It may not be used to train models", "no_analysis"),
        ("No AI analysis", "no_analysis"),
    ],
)
def test_each_restriction_phrase_is_found(phrase, code):
    assert code in terms(f"Some terms.\n{phrase}.\n")["restrictions"]


def test_restriction_phrases_ignore_case_and_line_breaks():
    assert terms("You MAY NOT\n   REDISTRIBUTE this.")["restrictions"] == ["no_redistribution"]


def test_permissive_texts_have_no_restrictions():
    for text in (MIT_TEXT, APACHE_TEXT, BSD2_TEXT, BSD3_TEXT, ISC_TEXT, NOTICE_TEXT):
        assert terms(text)["restrictions"] == []


def test_a_restriction_added_to_a_known_license_is_kept_with_its_kind():
    found = terms(MIT_TEXT + "\nFor non-commercial use only.\n")
    assert found["license_id"] == "MIT"
    assert found["restrictions"] == ["no_commercial_use"]


def test_proprietary_text_has_restrictions_and_no_kind():
    found = terms(PROPRIETARY_TEXT)
    assert found["license_id"] is None
    assert found["restrictions"] == ["no_modification", "no_redistribution"]


def test_restrictions_are_sorted_and_have_no_repeats():
    found = terms("no redistribution. no modification. no distribution. no modifications.")
    assert found["restrictions"] == ["no_modification", "no_redistribution"]


# --- which files are read


def test_license_terms_covers_top_level_license_files_in_byte_order():
    files = {
        "NOTICE": NOTICE_TEXT.encode(),
        "LICENSE": MIT_TEXT.encode(),
        "SKILL.md": b"Permission is hereby granted",
        "README.md": MIT_TEXT.encode(),
        "vendor/LICENSE": APACHE_TEXT.encode(),
    }
    found = rights.license_terms(files)
    assert [t["file"] for t in found] == ["LICENSE", "NOTICE"]
    assert found[0]["license_id"] == "MIT"
    assert set(found[0]) == {"file", "license_id", "restrictions", "complete"}


def test_license_terms_of_no_files_is_empty():
    assert rights.license_terms({}) == []


# --- from files to rights (AT-0202-03)

ALL = ("local_analysis", "local_modify", "redistribute", "commercial_use")


def file_rights(**texts: str) -> dict:
    return rights.file_rights(license_files(**texts))


def test_no_license_file_means_every_right_is_unknown():
    result = rights.file_rights([])
    assert result["items"] == dict.fromkeys(ALL, "unknown")
    assert result["reasons"] == ["license_missing"]
    assert result["ids"] == [] and result["restrictions"] == []


@pytest.mark.parametrize("text", [MIT_TEXT, APACHE_TEXT, BSD2_TEXT, BSD3_TEXT, ISC_TEXT])
def test_a_clean_permissive_license_allows_all_four(text):
    result = file_rights(LICENSE=text)
    assert result["items"] == dict.fromkeys(ALL, "allowed")
    assert result["reasons"] == []


def test_a_restriction_denies_only_its_own_right():
    result = file_rights(LICENSE=MIT_TEXT + "\nNon-commercial use only.\n")
    # The file is no longer a clean grant, so the rights it does not mention are not allowed.
    assert result["items"]["commercial_use"] == "denied"
    assert {v for k, v in result["items"].items() if k != "commercial_use"} == {"unknown"}
    assert "restrictions_found" in result["reasons"]


def test_a_clean_license_next_to_a_restricted_notice_denies_that_right_only():
    result = file_rights(LICENSE=MIT_TEXT, NOTICE="Not for commercial use.\n")
    assert result["items"] == {
        "local_analysis": "allowed",
        "local_modify": "allowed",
        "redistribute": "allowed",
        "commercial_use": "denied",
    }


def test_proprietary_text_denies_what_it_names_and_leaves_the_rest_unknown():
    result = file_rights(LICENSE=PROPRIETARY_TEXT)
    assert result["items"] == {
        "local_analysis": "unknown",
        "local_modify": "denied",
        "redistribute": "denied",
        "commercial_use": "unknown",
    }
    assert result["reasons"] == ["restrictions_found"]
    assert result["restrictions"] == ["no_modification", "no_redistribution"]


def test_an_unrecognised_license_file_leaves_everything_unknown():
    result = file_rights(LICENSE="Use it however you like, friend.\n")
    assert result["items"] == dict.fromkeys(ALL, "unknown")
    assert result["reasons"] == ["license_not_recognized"]


def test_a_notice_alone_is_not_a_grant():
    result = file_rights(NOTICE=NOTICE_TEXT)
    assert result["items"] == dict.fromkeys(ALL, "unknown")
    assert result["reasons"] == ["license_not_recognized"]


def test_an_unrecognised_license_beside_a_clean_one_stops_the_grant():
    result = file_rights(LICENSE=MIT_TEXT, COPYING="These other terms apply as well.\n")
    assert result["items"] == dict.fromkeys(ALL, "unknown")


def test_an_unrecognised_notice_beside_a_clean_license_does_not():
    result = file_rights(LICENSE=MIT_TEXT, NOTICE=NOTICE_TEXT)
    assert result["items"] == dict.fromkeys(ALL, "allowed")


def test_two_clean_licenses_are_a_dual_license_and_allow():
    result = file_rights(LICENSE_MIT=MIT_TEXT, LICENSE_APACHE=APACHE_TEXT)
    assert result["items"] == dict.fromkeys(ALL, "allowed")
    assert result["ids"] == ["Apache-2.0", "MIT"]


def test_a_license_that_could_not_be_read_completely_is_not_a_grant():
    entry = {"file": "LICENSE", "license_id": None, "restrictions": [], "complete": False}
    result = rights.file_rights([entry])
    assert result["items"] == dict.fromkeys(ALL, "unknown")
    assert result["reasons"] == ["license_not_recognized"]


def test_conditions_are_listed_for_each_recognised_license():
    for text, needle in ((MIT_TEXT, "copyright"), (APACHE_TEXT, "notice")):
        conditions = file_rights(LICENSE=text)["conditions"]
        assert conditions and needle in " ".join(conditions).lower()
    assert file_rights(LICENSE=PROPRIETARY_TEXT)["conditions"] == []


# --- bundled assets


def test_bundled_license_files_are_found_by_name_below_the_top_level():
    files = ["SKILL.md", "LICENSE", "lib/LICENSE.txt", "lib/sub/NOTICE", "docs/licensing.md"]
    assert rights.bundled_license_files(files) == ["lib/LICENSE.txt", "lib/sub/NOTICE"]
    assert rights.bundled_license_files(["SKILL.md", "LICENSE"]) == []
    assert rights.bundled_license_files(None) == []
