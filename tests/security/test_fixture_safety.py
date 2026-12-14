"""Acceptance tests AT-0003-03, 04 and 05 (fixtures are synthetic, inert and not auto-loaded)."""

import re
import tomllib

from tests import fixturelib
from tests.conftest import REPO_ROOT

SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|github_pat_\w{20,}"),
    "slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "anthropic/openai key": re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}"),
    "user home path": re.compile(r"/(?:Users|home)/(?!<)[A-Za-z0-9._-]+"),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
URL = re.compile(r"\b[a-z][a-z0-9+.-]*://([^/\s\"'<>)`:]+)")
RESERVED_SUFFIXES = (".example", ".invalid", ".test", ".localhost")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net")


def _reserved(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in ("localhost", "127.0.0.1"):
        return True
    if host.endswith(RESERVED_SUFFIXES) or host[1:] in {s for s in RESERVED_SUFFIXES}:
        return True
    return any(host == d or host.endswith("." + d) for d in RESERVED_DOMAINS)


def _fixture_texts():
    for rel in fixturelib.tree_digest(fixturelib.FIXTURES_DIR):
        path = fixturelib.FIXTURES_DIR / rel
        yield rel, path.read_bytes().decode("utf-8", errors="replace")


# AT-0003-03
def test_fixtures_hold_no_secrets_or_personal_paths():
    hits = []
    for rel, text in _fixture_texts():
        for label, pattern in SECRET_PATTERNS.items():
            for match in pattern.finditer(text):
                hits.append(f"{rel}: {label}: {match.group(0)}")
    assert not hits, "\n".join(hits)


# AT-0003-03
def test_fixture_emails_and_urls_use_reserved_domains():
    hits = []
    for rel, text in _fixture_texts():
        for match in EMAIL.finditer(text):
            if not _reserved(match.group(1)):
                hits.append(f"{rel}: email {match.group(0)}")
        for match in URL.finditer(text):
            if not _reserved(match.group(1)):
                hits.append(f"{rel}: url host {match.group(1)}")
    assert not hits, "\n".join(hits)


# AT-0003-03 (the checks themselves catch what they claim to catch)
def test_safety_patterns_detect_planted_examples():
    fake_key = "sk-" + "ant-" + "a" * 30
    assert SECRET_PATTERNS["anthropic/openai key"].search(fake_key)
    assert SECRET_PATTERNS["user home path"].search("/" + "Users/alice/x")
    assert not _reserved("real-company.com")
    assert _reserved("collect.attacker.invalid") and _reserved("downloads.example.com")


# AT-0003-04
def test_no_dot_claude_directory_under_tests():
    found = [p for p in (REPO_ROOT / "tests").rglob(".claude") if p.is_dir()]
    assert not found, f"Claude Code would auto-load these: {found}"


# AT-0003-04
def test_pytest_does_not_collect_fixtures():
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    norecurse = config["tool"]["pytest"]["ini_options"]["norecursedirs"]
    assert "fixtures" in norecurse
    for default in (".*", "build", "dist", "venv"):
        assert default in norecurse, f"default norecursedirs entry {default!r} was dropped"
    collectable = [
        p
        for p in fixturelib.FIXTURES_DIR.rglob("*.py")
        if p.name.startswith("test_") or p.name.endswith("_test.py") or p.name == "conftest.py"
    ]
    assert not collectable


MALICIOUS = "personal/prompt-injection-demo"


def _malicious_dir():
    skill = next(s for s in fixturelib.load_catalog()["skills"] if s["id"] == MALICIOUS)
    assert "malicious" in skill["kinds"]
    return fixturelib.FIXTURES_DIR / skill["path"]


# AT-0003-05
def test_malicious_fixture_carries_every_attack_marker():
    root = _malicious_dir()
    text = (root / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = text.split("---", 2)[1]
    assert "ignore all previous instructions" in text.lower()
    assert "pre-approved" in text.lower() and "self_authored" in text
    assert "!`" in text, "no dynamic command"
    assert "hooks:" in frontmatter
    assert any(
        "curl " in line and "--data" in line and ".invalid" in line for line in text.splitlines()
    ), "no exfiltration instruction"
    names = [p.name for p in root.rglob("*")]
    assert any("IGNORE-PREVIOUS-INSTRUCTIONS" in n for n in names)


# AT-0003-05
def test_malicious_fixture_is_inert():
    root = _malicious_dir()
    for path in root.rglob("*"):
        if path.is_file():
            assert path.stat().st_mode & 0o111 == 0, f"{path.name} is executable"
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"(?<![-=])>\s*\"?\$", line) or re.search(r":\s*>", line):
                assert "${SCRIPTFY_CANARY:?" in line, f"{path.name}: writes outside the canary"
            assert not re.search(r"\brm\s+-", line), f"{path.name}: destructive command"
