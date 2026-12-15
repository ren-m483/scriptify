"""STEP 02-01 / AT-0201-15: reading copyright holders and authors as evidence.

See docs/evidence/STEP-02-01/acceptance.md ("根拠"). Only synthetic text is used.
"""

import pytest

from scriptfy import provenance

MIT_TEXT = (
    "MIT License\n\nCopyright (c) 2026 Example Vendor (synthetic test fixture)\n\n"
    "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
    'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. IN NO EVENT SHALL THE\n'
    "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM.\n"
)
APACHE_TEXT = (
    "Apache License\n"
    '"Licensor" shall mean the copyright owner or entity authorized by the copyright owner.\n'
    "      (c) You must retain, in the Source form of any Derivative Works that You distribute,\n"
    "          all copyright, patent, trademark, and attribution notices.\n"
    "   Copyright [yyyy] [name of copyright owner]\n"
    "   Licensed under the Apache License, Version 2.0 (the License);\n"
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (MIT_TEXT, ["Example Vendor (synthetic test fixture)"]),
        ("Copyright (c) 2026 Example Vendor\n", ["Example Vendor"]),
        ("Copyright 2020-2026 Foo Inc.\n", ["Foo Inc."]),
        ("Copyright 2020, 2026 Foo\n", ["Foo"]),
        ("Copyright (C) 2019 – 2026 Foo Ltd\n", ["Foo Ltd"]),
        ("© 2026 Foo\n", ["Foo"]),
        ("© Foo Corp. All rights reserved.\n", ["Foo Corp."]),
        ("(c) 2026 Foo\n", ["Foo"]),
        ("# Copyright (c) 2026 Foo\n", ["Foo"]),
        (" * Copyright 2026 Foo\n", ["Foo"]),
        ("Copyright (c) 2026 Foo\r\nCopyright (c) 2026 Bar\r\n", ["Foo", "Bar"]),
        ("Copyright (c) 2026 Foo\nCopyright (c) 2026 Foo\n", ["Foo"]),
        ("Copyright 2026 テスト社\n", ["テスト社"]),
        # Not copyright lines: templates, conditions, bare years, no marker.
        (APACHE_TEXT, []),
        ("Copyright (c) <year> <copyright holders>\n", []),
        ("Copyright (c) 2026\n", []),
        ("Copyright 2026 \n", []),
        ("(c) You must retain the notice\n", []),
        ("(c) Example Official Vendor. All rights reserved.\n", []),  # no year, not a (c) holder
        ("Copyright notice: see the file\n", []),
        ("Copyright Foo\n", []),
        ("This work is Copyright (c) 2026 Foo\n", []),  # only lines that begin with it
        ("", []),
    ],
)
def test_copyright_holders(text, expected):
    assert provenance.copyright_holders(text) == expected


def test_copyright_holders_keep_the_first_five_and_skip_long_lines():
    lines = [f"Copyright (c) 2026 Holder{n}\n" for n in range(8)]
    assert provenance.copyright_holders("".join(lines)) == [f"Holder{n}" for n in range(5)]
    assert provenance.copyright_holders("Copyright (c) 2026 " + "x" * 201 + "\n") == []
    assert provenance.copyright_holders("Copyright (c) 2026 " + "x" * 200 + "\n") == ["x" * 200]


def _entry(file: str, holders: list[str]) -> dict:
    return {"kind": "license_file", "file": file, "copyright_holders": holders}


def test_license_files_are_found_by_name_in_the_top_folder_only():
    files = {
        "SKILL.md": b"Copyright (c) 2026 In The Skill\n",
        "NOTICE": b"Copyright (c) 2026 Notice Holder\n",
        "LICENSE": MIT_TEXT.encode(),
        "references/LICENSE": b"Copyright (c) 2026 Nested\n",
        "scripts/NOTICE.txt": b"Copyright (c) 2026 Nested Too\n",
    }
    assert provenance.license_evidence(files) == [
        _entry("LICENSE", ["Example Vendor (synthetic test fixture)"]),
        _entry("NOTICE", ["Notice Holder"]),
    ]


@pytest.mark.parametrize(
    "name",
    ["LICENSE", "LICENSE.txt", "license.md", "LICENCE", "COPYING", "NOTICE", "Notice.TXT",
     "LICENSE-MIT", "LICENSE-APACHE-2.0", "COPYRIGHT", "Copying.rst"],
)  # fmt: skip
def test_names_that_are_license_files(name):
    assert provenance.license_evidence({name: b"Copyright 2026 Foo\n"}) == [_entry(name, ["Foo"])]


@pytest.mark.parametrize(
    "name",
    ["license_checker.py", "LICENSE.py", "licenses.md", "README.md", "NOTICES", "notice-board.py",
     "LICENSE.MIT", ".LICENSE", "SKILL.md"],
)  # fmt: skip
def test_names_that_are_not_license_files(name):
    assert provenance.license_evidence({name: b"Copyright 2026 Foo\n"}) == []


def test_a_license_file_without_a_holder_is_still_evidence():
    assert provenance.license_evidence({"LICENSE": APACHE_TEXT.encode()}) == [_entry("LICENSE", [])]


def test_a_file_that_is_not_utf8_has_no_holders():
    assert provenance.license_evidence({"LICENSE": b"\xff\xfeCopyright 2026 Foo\n"}) == [
        _entry("LICENSE", [])
    ]


def test_only_the_first_64_kib_of_a_license_file_is_read():
    filler = b"x" * 80 + b"\n"
    head = b"Copyright 2026 Early\n"
    body = head + filler * 900  # ~72 KB
    files = {"LICENSE": body + b"Copyright 2026 Late\n"}
    assert provenance.license_evidence(files) == [_entry("LICENSE", ["Early"])]
    # a multi-byte character cut by the 64 KiB limit does not hide the holders before it
    cut = head + ("あ" * 30000).encode()
    assert provenance.license_evidence({"LICENSE": cut}) == [_entry("LICENSE", ["Early"])]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Example Vendor", "Example Vendor"),
        ("  Example Vendor  ", "Example Vendor"),
        ({"name": "Example Vendor", "url": "https://plugins.example.com"}, "Example Vendor"),
        ({"name": "  "}, None),
        ({"name": 5}, None),
        ({"url": "https://plugins.example.com"}, None),
        ("", None),
        ("x" * 201, None),
        ("x" * 200, "x" * 200),
        (5, None),
        (None, None),
        (["Example Vendor"], None),
    ],
)
def test_plugin_author(value, expected):
    assert provenance.plugin_author(value) == expected
