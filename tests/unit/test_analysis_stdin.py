"""AT-0204-12: an analysis document may come from standard input (``--analysis -``).

See docs/evidence/STEP-02-04/acceptance.md §2.3. The checks are the ones for a file; the only
differences are that nothing is opened by name and that a terminal is never waited on.
"""

import io
import json

import pytest

from scriptfy import analysis
from tests.analysis_helpers import doc, raw


class Stdin:
    """A stand-in for ``sys.stdin``: a text wrapper over bytes, like the real one."""

    def __init__(self, data: bytes, tty: bool = False) -> None:
        self.buffer = io.BytesIO(data)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")


def read(monkeypatch, data: bytes, tty: bool = False) -> dict:
    monkeypatch.setattr("sys.stdin", Stdin(data, tty))
    return analysis.read_stdin()


def test_a_valid_document_from_standard_input_is_the_same_as_from_a_file(monkeypatch, tmp_path):
    document = doc()
    path = tmp_path / "analysis.json"
    path.write_bytes(raw(document))
    assert read(monkeypatch, raw(document)) == analysis.read_file(path)


def test_a_terminal_is_refused_without_waiting_for_input(monkeypatch):
    stdin = Stdin(raw(doc()), tty=True)
    monkeypatch.setattr("sys.stdin", stdin)
    with pytest.raises(analysis.AnalysisError, match="terminal"):
        analysis.read_stdin()
    assert stdin.buffer.tell() == 0  # nothing was read


def test_a_closed_or_missing_standard_input_is_refused(monkeypatch):
    monkeypatch.setattr("sys.stdin", None)
    with pytest.raises(analysis.AnalysisError, match="standard input"):
        analysis.read_stdin()


@pytest.mark.parametrize("data", [b"", b"   \n", b"not json", b"[]", b"\xff\xfe\x00"])
def test_empty_and_malformed_input_is_refused(monkeypatch, data):
    with pytest.raises(analysis.AnalysisError):
        read(monkeypatch, data)


def test_input_over_64_kib_is_refused_after_reading_no_more_than_the_limit_plus_one(monkeypatch):
    stdin = Stdin(b"{" + b" " * (analysis.MAX_BYTES * 3))
    monkeypatch.setattr("sys.stdin", stdin)
    with pytest.raises(analysis.AnalysisError, match="64 KiB"):
        analysis.read_stdin()
    assert stdin.buffer.tell() == analysis.MAX_BYTES + 1


def test_exactly_64_kib_is_not_refused_for_its_size(monkeypatch):
    document = doc()
    text = json.dumps(document)
    padded = (text + " " * (analysis.MAX_BYTES - len(text.encode()))).encode()
    assert len(padded) == analysis.MAX_BYTES
    assert read(monkeypatch, padded) == document


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d | {"frequency": "daily"},
        lambda d: d | {"rank": 1},
        lambda d: d | {"schema_version": 2},
    ],
)
def test_the_document_rules_apply_to_standard_input_too(monkeypatch, mutation):
    with pytest.raises(analysis.AnalysisError):
        read(monkeypatch, raw(mutation(doc())))


def test_duplicate_keys_and_nan_are_refused_from_standard_input(monkeypatch):
    with pytest.raises(analysis.AnalysisError):
        read(monkeypatch, b'{"schema_version": 1, "schema_version": 1}')
    with pytest.raises(analysis.AnalysisError):
        read(monkeypatch, b'{"schema_version": NaN}')
