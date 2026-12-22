"""Fails if credentials could end up in git. Asks git only for names, never content."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True)


def test_env_file_is_not_tracked_or_staged() -> None:
    result = git("ls-files", "--", ":(icase).env")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "", ".env is tracked by git. Run: git rm --cached .env"


def test_env_file_was_never_committed() -> None:
    result = git("log", "--all", "--format=%h", "--", ":(icase).env")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "", "An old commit contains .env. Replace the credentials"


def test_env_file_is_ignored() -> None:
    assert git("check-ignore", "-q", ".env").returncode == 0


def test_the_example_has_only_empty_values() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert lines == ["SEC_CONTACT=", "VEGA_ANTHROPIC_API_KEY="]
