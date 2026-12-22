"""Tests for reading credentials. They use made-up files and never open the real one."""

import os
from pathlib import Path

import pytest

from vega_llm.credentials import CredentialError, read_credential

SECRET = "made-up-secret-${HOME}-123"


def write(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "made-up-credentials"
    path.write_bytes(content)
    return path


@pytest.mark.parametrize(
    "content",
    [
        f"KEY={SECRET}\n".encode(),
        f"KEY='{SECRET}'\r\nOTHER=x\r\n".encode(),
        b"\xef\xbb\xbf" + f"KEY={SECRET}\n".encode(),  # as saved by some editors
    ],
)
def test_reads_a_value_exactly(tmp_path: Path, content: bytes) -> None:
    assert read_credential("KEY", write(tmp_path, content)) == SECRET


@pytest.mark.parametrize("line", ["", "KEY=", "KEY=''", "KEY='   '", "KEY", "key=lowercase"])
def test_a_missing_value_stops_with_its_name_but_no_values(tmp_path: Path, line: str) -> None:
    path = write(tmp_path, f"OTHER={SECRET}\n{line}\n".encode())
    with pytest.raises(CredentialError, match="KEY is missing or empty") as error:
        read_credential("KEY", path)
    assert SECRET not in str(error.value)


def test_a_missing_file_says_what_to_do(tmp_path: Path) -> None:
    with pytest.raises(CredentialError, match="Copy .env.example to .env"):
        read_credential("KEY", tmp_path / "nothing")


def test_a_wrongly_saved_file_does_not_show_its_content(tmp_path: Path) -> None:
    path = write(tmp_path, f"KEY={SECRET}".encode("utf-16"))
    with pytest.raises(CredentialError, match="UTF-8") as error:
        read_credential("KEY", path)
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_the_environment_is_neither_read_nor_changed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("VEGA_TEST_A", "from the environment")
    monkeypatch.delenv("VEGA_TEST_B", raising=False)
    path = write(tmp_path, f"VEGA_TEST_B={SECRET}\n".encode())
    with pytest.raises(CredentialError):
        read_credential("VEGA_TEST_A", path)
    assert read_credential("VEGA_TEST_B", path) == SECRET
    assert "VEGA_TEST_B" not in os.environ
