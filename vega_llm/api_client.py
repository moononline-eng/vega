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
    # The price level the API says it used, "batch" or "standard".
    tier: str | None = None


class Client(Protocol):
    """What the scorer needs. Tests use a fake one."""

    def send(self, request: dict[str, Any]) -> Answer: ...


@dataclass(frozen=True)
class BatchResult:
    """One result of a batch. Without an answer nothing was billed."""

    name: str
    kind: str
    answer: Answer | None


class BatchClient(Protocol):
    """What the batch scorer needs. Tests use a fake one."""

    def create_batch(self, requests: list[tuple[str, dict[str, Any]]]) -> str: ...

    def batch_has_ended(self, batch_id: str) -> bool: ...

    def batch_results(self, batch_id: str) -> list[BatchResult]: ...


def hide_details(error: anthropic.AnthropicError) -> ApiCallError:
    """Only the type and number of an error, never the request or the key."""
    name = type(error).__name__
    if isinstance(error, anthropic.APIStatusError):
        return ApiCallError(f"{name}, status {error.status_code}")
    return ApiCallError(name)


def read_message(message: Any) -> Answer:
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
        tier=usage.service_tier,
    )


def connect(http_client: Any) -> anthropic.Anthropic:
    # max_retries=0: a repeated call would cost money that the budget doesn't see.
    return anthropic.Anthropic(
        api_key=read_credential(ANTHROPIC_API_KEY),
        base_url=API_ADDRESS,
        max_retries=0,
        timeout=TIMEOUT_SECONDS,
        http_client=http_client,
    )


def count_input(client: anthropic.Anthropic, request: dict[str, Any]) -> int:
    counted = {}
    for name in request:
        if name != "max_tokens":
            counted[name] = request[name]
    try:
        return client.messages.count_tokens(**counted).input_tokens
    except anthropic.AnthropicError as error:
        raise hide_details(error) from None


class TokenCounter:
    """Can only use the API's free token count, so it needs no approval to pay."""

    def __init__(self, http_client: Any = None) -> None:
        self._client = connect(http_client)

    def count_tokens(self, request: dict[str, Any]) -> int:
        """The API's own count of the input tokens. Free, and gives no answer."""
        return count_input(self._client, request)


class ApiClient:
    def __init__(self, paid_calls_approved: bool = False, http_client: Any = None) -> None:
        if not paid_calls_approved:
            raise NotApprovedError("The user has not approved paid calls")
        self.client = connect(http_client)

    def send(self, request: dict[str, Any]) -> Answer:
        try:
            message = self.client.messages.create(**request)
        except anthropic.AnthropicError as error:
            raise hide_details(error) from None
        return read_message(message)

    def count_tokens(self, request: dict[str, Any]) -> int:
        """The API's own count of the input tokens. Free, and gives no answer."""
        return count_input(self.client, request)

    def create_batch(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        """Hand in many requests at once and return the batch's ID."""
        entries = []
        for name, request in requests:
            entries.append({"custom_id": name, "params": request})
        try:
            return self.client.messages.batches.create(requests=entries).id
        except anthropic.AnthropicError as error:
            raise hide_details(error) from None

    def batch_has_ended(self, batch_id: str) -> bool:
        try:
            batch = self.client.messages.batches.retrieve(batch_id)
        except anthropic.AnthropicError as error:
            raise hide_details(error) from None
        return batch.processing_status == "ended"

    def batch_results(self, batch_id: str) -> list[BatchResult]:
        """All results of a finished batch, in any order."""
        results = []
        try:
            for line in self.client.messages.batches.results(batch_id):
                answer = None
                if line.result.type == "succeeded":
                    answer = read_message(line.result.message)
                results.append(BatchResult(line.custom_id, line.result.type, answer))
        except anthropic.AnthropicError as error:
            raise hide_details(error) from None
        return results
