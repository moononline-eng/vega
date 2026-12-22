"""The only code that can make paid calls to Claude."""

from dataclasses import dataclass
from typing import Any, Protocol

import anthropic

from vega_llm.credentials import ANTHROPIC_API_KEY, read_credential

# Given here, so that a system setting can't send the key to another address.
API_ADDRESS = "https://api.anthropic.com"
TIMEOUT_SECONDS = 120.0


class ApiCallError(Exception):
    """The call failed or got no answer. It may still have cost money."""


class NotApprovedError(Exception):
    """Paid calls were requested without the user's approval."""


@dataclass(frozen=True)
class Answer:
    text: str
    stop_reason: str
    model: str
    input_tokens: int
    output_tokens: int


class Client(Protocol):
    """What the scorer needs. Tests use a fake one."""

    def send(self, request: dict[str, Any]) -> Answer: ...


class ApiClient:
    def __init__(self, paid_calls_approved: bool = False, http_client: Any = None) -> None:
        if not paid_calls_approved:
            raise NotApprovedError("The user has not approved paid calls")
        # max_retries=0: a repeated call would cost money that the budget doesn't see.
        self.client = anthropic.Anthropic(
            api_key=read_credential(ANTHROPIC_API_KEY),
            base_url=API_ADDRESS,
            max_retries=0,
            timeout=TIMEOUT_SECONDS,
            http_client=http_client,
        )

    def send(self, request: dict[str, Any]) -> Answer:
        try:
            message = self.client.messages.create(**request)
        except anthropic.APIStatusError as error:
            # Only the type and number. "from None" hides the request in the original.
            name = type(error).__name__
            raise ApiCallError(f"{name}, status {error.status_code}") from None
        except anthropic.AnthropicError as error:
            raise ApiCallError(type(error).__name__) from None
        text = ""
        for block in message.content:
            if block.type == "text":
                text += block.text
        usage = message.usage
        # Vega doesn't use the prompt cache. If it is ever charged, count it at the
        # highest price, which is twice the normal one.
        cached = 2 * (usage.cache_creation_input_tokens or 0)
        cached += usage.cache_read_input_tokens or 0
        return Answer(
            text=text,
            stop_reason=str(message.stop_reason),
            model=message.model,
            input_tokens=usage.input_tokens + cached,
            output_tokens=usage.output_tokens,
        )
