"""The gate: may this operation go ahead on this skill? (STEP 02-02, design sections 7.2-7.3)

``build`` joins the origin (``scriptfy.provenance``), the rights (``scriptfy.rights``) and the
approvals (``scriptfy.approvals``) of every skill in a scan. ``authorize`` decides one
operation on one skill and says why not when the answer is no. Nothing here reads a file or
the clock: the caller hands over the records and the time.

What the gate never does:

- let an approval, or anything the user types, lift a known prohibition, an organization's
  policy, an exclusion, or the lack of a license (those are refused first, before approvals
  are even looked at);
- let an approval for one operation, skill, content or judgement serve another;
- create an approval (only ``scriptfy approve``, at a terminal, does that);
- take a text in a skill (``pre-approved``, ``self_authored``, ...) as a fact.

Skills that are not confirmed as the user's own cannot be converted at all in this version:
``EXTERNAL_CONVERSION_OPEN`` is the flag that keeps that door shut. It is a constant in this
file on purpose. There is no command line option, shell variable or setting to open it.
"""

from datetime import datetime

from scriptfy import approvals, declarations, provenance, rights
from scriptfy.approvals import OPERATIONS

SCHEMA_VERSION = 1
EXTERNAL_CONVERSION_OPEN = False
REQUIRED_RIGHTS = {
    "analyze": ("local_analysis",),
    "plan": ("local_analysis", "local_modify"),
    "convert": ("local_modify",),
    "validate": ("local_modify",),
    "deploy": ("local_modify",),
    "rollback": (),  # only takes away what Scriptfy put there; the license is not in question
}
CONVERSION_OPERATIONS = frozenset({"convert", "validate", "deploy"})
ALWAYS_APPROVED = frozenset(
    {"plan", "convert", "validate", "deploy", "rollback"}
)  # even for the user's own skills (design §15)
PREVIEWED = ("analyze", "plan")
NOT_COLLECTED = ["git_remote", "installed_plugin_metadata"]

WARNING = (
    "これは自作Skillではありません、または自作であることを確認できません。"
    "Scriptfyで分析・変換することが提供元のライセンス、利用規約、組織の方針上問題ないかを"
    "確認した上で実施してください。"
)

REFUSALS = {
    "unknown_operation": "there is no such operation",
    "excluded": "Scriptfy does not convert skills it generated, or itself",
    "enterprise_policy": (
        "an organization manages this skill; its administrator's policy comes first"
    ),
    "declaration_conflict": "your declaration contradicts the evidence about this skill",
    "provenance_untrusted": (
        "the declarations store cannot be trusted; the origin cannot be assessed"
    ),
    "no_content_hash": (
        "this skill could not be read completely; nothing can be tied to its content"
    ),
    "external_conversion_closed": (
        "converting skills not confirmed as your own is closed in this version"
    ),
    "rights_denied": "the license of this skill forbids what this operation needs",
    "rights_unknown": (
        "the license of this skill is missing or unclear; the operation is not allowed"
    ),
    "approvals_untrusted": (
        "the approvals ledger cannot be trusted (changed or not private); none is used"
    ),
    "no_approval": "this operation needs your approval, and there is none for this skill",
    "approval_for_other_operation": (
        "you approved a different operation on this skill; it cannot be used"
    ),
    "excluded_by_user": "you chose to leave this skill out, and have not approved it since",
    "source_changed": "the skill changed after you approved it",
    "plan_changed": "the plan differs from the one you approved",
    "candidate_changed": "the candidate differs from the one you approved",
    "binding_changed": (
        "the measurement, the alias or the target folder differ from what you approved"
    ),
    "policy_changed": "the origin or rights judgement changed after you approved it",
    "approval_expired": "your approval has expired",
    "approval_used": "your approval was for one use and has been used",
}


# ------------------------------------------------------------------ the decision


def _decision(
    rec: dict, operation: str, reason: str | None, approval_id: str | None = None
) -> dict:
    confirmed = rec["rights"]["status"] == "confirmed"
    known = operation in OPERATIONS
    return {
        "skill_id": rec["skill_id"],
        "operation": operation,
        "allowed": reason is None,
        "reason": reason,
        "needs_warning": known and not confirmed,
        "needs_approval": known and (not confirmed or operation in ALWAYS_APPROVED),
        "approval_id": approval_id,
    }


def _problem(
    approval: dict, rec: dict, plan_hash, candidate_hash, now: datetime, binding_hash=None
) -> str | None:
    """Why ``approval`` does not cover this skill and plan right now (or None)."""
    if approval["source_hash"] != rec["source_hash"]:
        return "source_changed"
    if approval["plan_hash"] != plan_hash:
        return "plan_changed"
    if approval["candidate_hash"] != candidate_hash:
        return "candidate_changed"
    if approval["ref"] != binding_hash:
        return "binding_changed"
    if approval["basis_hash"] != rec["basis_hash"]:
        return "policy_changed"
    if now >= approvals.parse_time(approval["expires_at"]):
        return "approval_expired"
    return None


def find_approval(
    records: list[dict],
    rec: dict,
    operation: str,
    now: datetime,
    plan_hash=None,
    candidate_hash=None,
    binding_hash=None,
) -> tuple[str | None, str | None]:
    """(``record_id`` of the approval to use, None) or (None, the reason there is none)."""
    given = [r for r in records if r["kind"] == "approval" and r["skill_id"] == rec["skill_id"]]
    left_out = [
        i
        for i, r in enumerate(given)
        if r["decision"] == "excluded" and r["source_hash"] == rec["source_hash"]
    ]
    if left_out and not any(r["decision"] == "approved" for r in given[left_out[-1] + 1 :]):
        return None, "excluded_by_user"
    approved = [r for r in given if r["decision"] == "approved"]
    mine = [r for r in approved if r["operation"] == operation]
    if not mine:
        return None, "approval_for_other_operation" if approved else "no_approval"
    newest = mine[-1]  # the latest word of the user on this operation is the one that counts
    problem = _problem(newest, rec, plan_hash, candidate_hash, now, binding_hash)
    if problem is None and any(
        r["kind"] == "consumption" and r["ref"] == newest["record_id"] for r in records
    ):
        problem = "approval_used"
    if problem is not None:
        return None, problem
    return newest["record_id"], None


def authorize(
    rec: dict,
    operation: str,
    approvals_store: declarations.Store,
    now: datetime,
    *,
    plan_hash: str | None = None,
    candidate_hash: str | None = None,
    binding_hash: str | None = None,
) -> dict:
    """Decide ``operation`` on the skill ``rec`` (a record of ``build``). Pure: no I/O.

    The checks run in a fixed order and the first that fails is the answer, so a stronger
    reason (a prohibition, an organization's policy) is never hidden behind a weaker one
    (a missing approval).
    """
    if operation not in OPERATIONS:
        return _decision(rec, operation, "unknown_operation")
    refusal = refusal_before_approval(rec, operation)
    if refusal is not None:
        return _decision(rec, operation, refusal)
    if not _decision(rec, operation, None)["needs_approval"]:
        return _decision(rec, operation, None)
    if approvals_store.status not in approvals.TRUSTED:
        return _decision(rec, operation, "approvals_untrusted")
    chosen, reason = find_approval(
        approvals_store.records, rec, operation, now, plan_hash, candidate_hash, binding_hash
    )
    return _decision(rec, operation, reason, chosen)


def refusal_before_approval(rec: dict, operation: str) -> str | None:
    """The reason to refuse that does not depend on any approval, or None."""
    if rec["exclusion"] is not None:
        return "excluded"
    if rec["origin"] == "enterprise_managed":
        return "enterprise_policy"
    if rec["initial_decision"] == "stop":
        return "declaration_conflict"
    if rec["review_status"] == "not_assessable":
        return "provenance_untrusted"
    if rec["source_hash"] is None:
        return "no_content_hash"
    confirmed = rec["rights"]["status"] == "confirmed"
    if operation in CONVERSION_OPERATIONS and not confirmed and not EXTERNAL_CONVERSION_OPEN:
        return "external_conversion_closed"
    needed = [rec["rights"]["items"][right] for right in REQUIRED_RIGHTS[operation]]
    if "denied" in needed:
        return "rights_denied"
    if any(value not in ("allowed", "not_applicable") for value in needed):
        return "rights_unknown"
    return None


def consume(
    state_dir,
    rec: dict,
    operation: str,
    now: datetime,
    *,
    plan_hash: str | None = None,
    candidate_hash: str | None = None,
    binding_hash: str | None = None,
) -> dict:
    """Decide like ``authorize`` and, if an approval was used, use it up (atomically).

    The ledger is read again under its lock, so two callers cannot use one approval.
    Raises ``approvals.StoreError`` if the ledger cannot be written.
    """
    first = authorize(
        rec, operation, approvals.read(state_dir), now, plan_hash=plan_hash,
        candidate_hash=candidate_hash, binding_hash=binding_hash,
    )  # fmt: skip
    if not first["allowed"] or first["approval_id"] is None:
        return first | {"consumed": False}
    outcome: dict = {}

    def decide(store: declarations.Store) -> str | None:
        decision = authorize(
            rec,
            operation,
            store,
            now,
            plan_hash=plan_hash,
            candidate_hash=candidate_hash,
            binding_hash=binding_hash,
        )
        outcome.update(decision)
        return decision["approval_id"] if decision["allowed"] else None

    used = approvals.consume(state_dir, decide, now=now)
    return outcome | {"consumed": used is not None}


# ------------------------------------------------------------------ the rights report


def _preview(decision: dict) -> dict:
    if decision["reason"] is None:
        result = "approved" if decision["needs_approval"] else "allowed"
        return {"result": result, "reason": None}
    if decision["reason"] == "no_approval":
        return {"result": "approval_required", "reason": "no_approval"}
    return {"result": "refused", "reason": decision["reason"]}


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def build(
    report: dict,
    declarations_store: declarations.Store,
    approvals_store: declarations.Store,
    now: datetime,
    only: set[str] | None = None,
) -> dict:
    """Origin, rights and the gate's view of every skill in an inventory ``report``."""
    result = provenance.assess(report, declarations_store, only)
    skills = {s["skill_id"]: s for s in report["skills"]}
    for rec in result["skills"]:
        rec.update(rights.assess(rec, skills[rec["skill_id"]]))
        rec["gate"] = {}
        for operation in PREVIEWED:
            decision = authorize(rec, operation, approvals_store, now)
            rec["gate"][operation] = _preview(decision)
    records = result["skills"]
    return {
        "schema_version": SCHEMA_VERSION,
        "scan_id": result["scan_id"],
        "tool": result["tool"],
        "store": result["store"],
        "approvals": {
            "status": approvals_store.status,
            "reason": approvals_store.reason,
            "records": len(approvals_store.records),
        },
        "coverage": result["coverage"],
        "skills": records,
        "counts": {
            "skills": len(records),
            "by_origin": result["counts"]["by_origin"],
            "by_rights_status": _count(r["rights"]["status"] for r in records),
            "by_gate_analyze": _count(r["gate"]["analyze"]["result"] for r in records),
            "by_gate_plan": _count(r["gate"]["plan"]["result"] for r in records),
        },
        "not_collected": list(NOT_COLLECTED),
    }


REPORT_KEYS = ("skill_id", "origin", "review_status")


def report(result: dict) -> dict:
    """The compact form of a ``build`` result that ``scriptfy rights`` prints.

    Each skill keeps its ID, scope, origin, review status, rights, the kinds and restrictions
    of its licenses, the bundled license files and the gate's view. The hashes, the evidence
    and the license details are left to ``provenance`` and ``approve`` so that a whole
    installation fits in 16 KiB (design N05).
    """
    skills = []
    for rec in result["skills"]:
        entry = {key: rec[key] for key in REPORT_KEYS}
        entry["scope"] = rec["storage"]["scope"]
        entry["rights"] = rec["rights"]
        entry["license"] = {
            "ids": rec["license"]["ids"],
            "restrictions": rec["license"]["restrictions"],
            "bundled_files": rec["license"]["bundled_files"],
        }
        entry["gate"] = rec["gate"]
        skills.append(entry)
    return result | {"skills": skills}


# ------------------------------------------------------------------ what the user is shown

PRODUCT = {
    "analyze": "nothing (an analysis report only; no file is written or changed)",
    "plan": "a conversion plan (staging only; no code is generated or run)",
    "convert": (
        "an empty staging folder in Scriptfy's own state folder, where Claude writes a "
        "candidate (nothing is run, and no skill folder is written or changed)"
    ),
    "validate": (
        "a run of the sealed candidate with that exact hash, inside a container only, on the "
        "plan's test cases (no skill folder is written or changed)"
    ),
    "deploy": (
        "one new folder, named by the alias, in the test skill folder you name, holding exactly "
        "the validated candidate's files; the original skill is not written or changed, and "
        "nothing else is written outside Scriptfy's own state folder"
    ),
    "rollback": (
        "the folder of the derived skill that Scriptfy put in the test skill folder is taken "
        "away, or the previous generation is put back in its place; edits found in it are saved "
        "aside in Scriptfy's own state folder first, never deleted; the original skill is not "
        "written or changed, and nothing else in the test skill folder is touched"
    ),
}
DATA_HANDLING = {
    "analyze": (
        "the skill's text is read from your disk and shown to Claude, the AI that runs "
        "Scriptfy, for analysis; Scriptfy sends nothing anywhere itself and runs nothing"
    ),
    "plan": (
        "the skill's text is read from your disk and shown to Claude, the AI that runs "
        "Scriptfy, to write a plan; Scriptfy sends nothing anywhere itself and runs nothing"
    ),
    "convert": (
        "the frozen plan and the case files it lists (never the held-out ones) are read from "
        "your disk and shown to Claude, the AI that runs Scriptfy, to write a candidate; "
        "Scriptfy sends nothing anywhere itself and runs nothing"
    ),
    "validate": (
        "the candidate and the plan's synthetic test cases are copied into a container that has "
        "no network, a read-only root and only an empty output folder; nothing of your home, "
        "your variables or your credentials is passed in, and nothing is sent anywhere"
    ),
    "deploy": (
        "the validated candidate's files are copied from Scriptfy's staging folder into the "
        "folder you name; nothing is run and nothing is sent anywhere. Once there, Claude Code "
        "may run its script on this computer, outside any container, when you use the skill. "
        "When it runs, the program writes its result into the output folder it is given, and "
        "a file of the same name already there is replaced without asking"
    ),
    "rollback": (
        "files of the derived skill are read from your disk to compare them with what Scriptfy "
        "put there, and only names and hashes are shown; edits are copied to a quarantine "
        "folder under Scriptfy's state folder; nothing is run and nothing is sent anywhere"
    ),
}
