"""Polite access to SEC's website.

SEC asks automated users for a name and email in every request. They are read from an
environment variable that the user sets. The value must never be printed or logged, so
no error message here contains it.
"""

import os
import re
import time

import requests

CONTACT_VARIABLE = "SEC_CONTACT"

# SEC allows 10 requests per second. Half a second between requests is at most 2.
SECONDS_BETWEEN_REQUESTS = 0.5
TIMEOUT_SECONDS = 60

ALLOWED_PREFIXES = ("https://www.sec.gov/", "https://data.sec.gov/")


class SecAccessError(Exception):
    """SEC could not be reached, refused the request, or the contact is missing."""


def read_contact() -> str:
    """Read the name and email SEC asks for, without ever showing them."""
    contact = os.environ.get(CONTACT_VARIABLE, "").strip()
    if contact == "":
        raise SecAccessError(f"The environment variable {CONTACT_VARIABLE} is not set")
    if re.search(r"\S+ .*\S+@\S+\.\S+", contact) is None or not contact.isascii():
        raise SecAccessError(
            f"{CONTACT_VARIABLE} must be a name and an email, such as "
            "'First Last name@example.com', using only plain English letters"
        )
    return contact


class SecClient:
    """Fetches pages one at a time, never faster than the limit."""

    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers["User-Agent"] = read_contact()
        self._last_request: float | None = None

    def get(self, url: str) -> bytes:
        """Fetch one page. Any error stops the run instead of trying again."""
        if not url.startswith(ALLOWED_PREFIXES):
            raise SecAccessError(f"Not an SEC address: {url}")
        if self._last_request is not None:
            waited = time.monotonic() - self._last_request
            if waited < SECONDS_BETWEEN_REQUESTS:
                time.sleep(SECONDS_BETWEEN_REQUESTS - waited)
        self._last_request = time.monotonic()

        try:
            # A redirect could send the contact details to another website.
            response = self._session.get(
                url, timeout=TIMEOUT_SECONDS, allow_redirects=False
            )
        except requests.RequestException as error:
            # "from None" hides the original error, which can hold the request headers.
            raise SecAccessError(f"No answer from SEC ({type(error).__name__}): {url}") from None
        if response.status_code != 200:
            raise SecAccessError(f"SEC answered {response.status_code}: {url}")
        return response.content
