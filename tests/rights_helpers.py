"""Shared helpers for the STEP 02-02 rights and approval tests (docs/evidence/STEP-02-02/)."""

from datetime import UTC, datetime, timedelta

from scriptfy import declarations, policy, rights
from tests.provenance_helpers import fake_report, fake_skill, holders, ok_store, stored

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)

MIT_TEXT = """MIT License

Copyright (c) 2026 Example Vendor

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""
APACHE_TEXT = """Copyright 2026 Example Vendor

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License.
"""
BSD2_TEXT = """Copyright (c) 2026 Example Vendor

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice.
2. Redistributions in binary form must reproduce the above copyright notice.
"""
BSD3_TEXT = BSD2_TEXT + "3. Neither the name of the copyright holder nor the names of its\n"
ISC_TEXT = """Copyright (c) 2026 Example Vendor

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.
"""
PROPRIETARY_TEXT = """(c) Example Vendor. All rights reserved.

No modification, no redistribution, no derivative works.
"""
NOTICE_TEXT = "Copyright (c) 2026 Example Vendor\nDistributed from https://skills.example.com\n"


def license_files(**texts: str) -> list[dict]:
    """``license_terms`` entries (as the inventory makes them) for ``name=text`` pairs.

    Use ``LICENSE``, ``NOTICE`` and so on as the names (``LICENSE_MIT`` becomes ``LICENSE-MIT``).
    """
    entries = []
    for name, text in texts.items():
        entries.append({"file": name.replace("_", "-"), **rights.read_terms(text.encode())})
    return sorted(entries, key=lambda e: e["file"])


def skill(rel: str = "some-skill", scope: str = "personal", **fields) -> dict:
    fields.setdefault("license_terms", [])
    fields.setdefault("files", ["SKILL.md"])
    return fake_skill(rel, scope, **fields)


def third_party_skill(rel: str = "vendor-tool", scope: str = "project", **texts: str) -> dict:
    """A skill whose LICENSE files name a copyright holder (third party evidence)."""
    return skill(
        rel,
        scope,
        evidence=[holders("Example Vendor")],
        license_terms=license_files(**texts),
        files=["SKILL.md", *texts],
    )


def build(
    skills: list[dict],
    declared: list[dict] | None = None,
    approvals: declarations.Store | None = None,
    now: datetime = NOW,
    plugin_names: dict[str, str] | None = None,
) -> dict:
    """The full ``rights`` result for in-memory skills."""
    report = fake_report(skills, plugin_names)
    store = ok_store(*(declared or []))
    return policy.build(report, store, approvals or declarations.Store("absent", None), now)


def record_of(one_skill: dict, declared_as: str | None = None, **kwargs) -> dict:
    """The record of one skill, optionally declared as ``declared_as`` (self_authored...)."""
    declared = [stored(one_skill, declared_as)] if declared_as else None
    return build([one_skill], declared, **kwargs)["skills"][0]


def self_authored(rel: str = "my-skill", scope: str = "personal", **fields) -> dict:
    """A skill the user declared their own, as a record."""
    return record_of(skill(rel, scope, **fields), "self_authored")


def approval(
    rec: dict,
    operation: str = "analyze",
    *,
    created: datetime = NOW,
    ttl: timedelta = timedelta(hours=1),
    kind: str = "approval",
    decision: str = "approved",
    ref: str | None = None,
    **fields,
) -> dict:
    """An approval record as the ledger keeps it (chain fields are not checked by the gate)."""
    base = {
        "record_id": f"{len(rec['skill_id']) + len(operation):032x}",
        "kind": kind,
        "skill_id": rec["skill_id"],
        "operation": operation,
        "source_hash": rec["source_hash"],
        "plan_hash": None,
        "candidate_hash": None,
        "basis_hash": rec["basis_hash"],
        "scope": "once",
        "expires_at": (created + ttl).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actor": "terminal_user:501",
        "decision": decision,
        "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "interactive_terminal",
        "ref": ref,
        "prev": None,
        "hash": "sha256:" + "0" * 64,
    }
    return base | fields


def approvals_of(*records: dict) -> declarations.Store:
    return declarations.Store("ok", None, list(records))


# --- the command line (integration tests)


def rights_args(layout, *extra: str) -> list[str]:
    return ["rights", *layout.args(), "--state-dir", str(layout.state), *extra]


def approve_args(layout, skill_id: str, operation: str, *extra: str) -> list[str]:
    return [
        "approve", skill_id, "--operation", operation,
        *layout.args(), "--state-dir", str(layout.state), *extra,
    ]  # fmt: skip


def authorize_args(layout, skill_id: str, operation: str, *extra: str) -> list[str]:
    return [
        "authorize", skill_id, "--operation", operation,
        *layout.args(), "--state-dir", str(layout.state), *extra,
    ]  # fmt: skip


def declare_own(layout, scope: str, rel: str) -> str:
    """Record, as if the user had typed it, that a fixture skill is their own. Return its ID."""
    report = layout.scan()
    (found,) = [s for s in report["skills"] if s["scope"] == scope and s["relative_path"] == rel]
    declarations.append(
        layout.state,
        {
            "skill_id": found["skill_id"],
            "source_hash": found["content_hash"],
            "origin": "self_authored",
            "name": rel,
            "scope": scope,
            "evidence_overridden": [],
            "method": declarations.METHOD,
        },
    )
    return found["skill_id"]
