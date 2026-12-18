"""AT-0414-01/02: what the user reads before a deploy says that the applied program writes its
result into the output folder it is given and replaces a file of the same name there, without
asking (the G candidate of STEP 04-12 passes the folder that holds the CSV).

The warning is only said (three texts); it is no protection at run time and it changes nothing about
approvals, hashes, exit codes or the candidate.
"""

from scriptfy import approve, deployment, policy, reporting
from tests.unit import test_deployment as td

WORDS = ("output folder", "same name", "replaced", "without asking")
OLD_PERMISSIONS = (
    "python3 scripts/run.py",
    "allowed-tools: none",
    "network: none declared by the plan",
)


def has_the_warning(text: str) -> bool:
    return all(word in text for word in WORDS)


def test_the_preview_list_has_the_warning_after_the_three_old_items():
    items = deployment.permissions()
    assert len(items) == 4
    for item, old in zip(items[:3], OLD_PERMISSIONS, strict=True):
        assert old in item
    assert has_the_warning(items[3])
    assert "result.json" in items[3] and "no file of yours" in items[3]


def test_the_preview_body_carries_it_and_the_table_prints_it():
    view = td.body()
    assert has_the_warning(" ".join(view["permissions"]))
    table = reporting.convert_deploy_table({"mode": "preview", "preview": view})
    assert "What it may do once applied:" in table
    assert has_the_warning(" ".join(table.split()))


def test_the_approval_card_of_a_deploy_says_it():
    lines = approve._deploy_lines("sha256:" + "1" * 64, td.body())
    assert has_the_warning(" ".join(" ".join(lines).split()))
    assert any("result.json" in line for line in lines)


def test_the_data_line_of_the_deploy_approval_says_it_and_the_others_do_not():
    assert has_the_warning(" ".join(policy.DATA_HANDLING["deploy"].split()))
    for operation, text in policy.DATA_HANDLING.items():
        if operation != "deploy":
            assert "same name" not in text and "without asking" not in text, operation
    assert set(policy.DATA_HANDLING) == {
        "analyze", "plan", "convert", "validate", "deploy", "rollback",
    }  # fmt: skip


def test_the_old_sentences_of_the_deploy_texts_are_still_there():
    data = " ".join(policy.DATA_HANDLING["deploy"].split())
    assert "copied from Scriptfy's staging folder" in data and "outside any container" in data
    card = " ".join(" ".join(approve._deploy_lines("sha256:" + "1" * 64, td.body())).split())
    assert "outside any container" in card and "it adds no permission" in card


def test_it_changes_no_hash_and_no_exit_code():
    one, two = td.body(), td.body()
    assert one["binding_hash"] == two["binding_hash"] == td.H2
    assert one["candidate_hash"] == td.H1
    assert (deployment.EXIT_INPUT, deployment.EXIT_REFUSED) == (2, 3)
