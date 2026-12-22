"""Read credentials from the .env file in the project root.

Only the user creates and edits that file. No error message here contains a value, and
the values are not copied to the environment, where other programs could see them.
"""

from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

SEC_CONTACT = "SEC_CONTACT"
ANTHROPIC_API_KEY = "VEGA_ANTHROPIC_API_KEY"


class CredentialError(Exception):
    """A needed value is missing, or the .env file cannot be read."""


def read_credential(name: str, path: Path | None = None) -> str:
    """Return one value from .env, or stop with an error that names what is missing."""
    if path is None:
        path = ENV_FILE
    if not path.is_file():
        raise CredentialError(
            f"{path} was not found. Copy .env.example to .env and fill in {name}"
        )
    try:
        # "utf-8-sig" also accepts the invisible mark some Windows editors add first.
        # interpolate=False keeps a "$" in a value as it is.
        values = dotenv_values(path, encoding="utf-8-sig", interpolate=False)
    except UnicodeDecodeError:
        # "from None" hides the original error, which contains the file's content.
        raise CredentialError(f"{path} must be saved as UTF-8") from None
    value = values.get(name)
    if value is None or value.strip() == "":
        raise CredentialError(f"{name} is missing or empty in {path}")
    return value.strip()
