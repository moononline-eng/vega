"""Let a model score one report, and save every answer.

An invalid answer is saved and reported as invalid. It is never replaced with 0 and
never asked for again, because choosing among answers would bend the result.
"""

import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vega_llm.api_client import Answer, Client
from vega_llm.budget import Budget, BudgetError, call_cost
from vega_llm.locks import check_may_score
from vega_llm.prompt import (
    HIGHEST_SCORE,
    LOWEST_SCORE,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    make_schema,
    make_user_message,
    prompt_hash,
)

MAX_OUTPUT_TOKENS = 500
LONGEST_REASON = 1000
# Room for what the API adds to a request, such as its text about the JSON form.
EXTRA_INPUT_TOKENS = 2_000

# Thinking is off for both, so the short reason is the only reasoning. Haiku 4.5 doesn't
# know the effort setting. Haiku 5.5 uses its default, written out so it can't change.
MODEL_SETTINGS: dict[str, dict[str, Any]] = {
    "claude-haiku-4-5-20251001": {"thinking": {"type": "disabled"}, "effort": None},
    "claude-haiku-5-5": {"thinking": {"type": "disabled"}, "effort": "medium"},
}


class ScorerError(Exception):
    """The report can't be scored, or a saved answer can't be trusted."""


@dataclass(frozen=True)
class Result:
    """One saved answer. Either `score` and `reason` or `error` is filled in."""

    model: str
    prompt_version: str
    prompt_hash: str
    settings_hash: str
    report_hash: str
    repeat: int
    asked_at: str
    input_tokens: int
    output_tokens: int
    cost_nanodollars: int
    raw_text: str
    stop_reason: str
    score: int | None
    reason: str | None
    error: str | None


@dataclass(frozen=True)
class Question:
    """One request that is ready to be sent."""

    name: str
    path: Path
    identity: dict[str, Any]
    request: dict[str, Any]

    def note(self) -> str:
        report = self.identity["report_hash"][:12]
        return f"{self.identity['model']} report {report} repeat {self.identity['repeat']}"


def make_request(model_id: str, report_text: str) -> dict[str, Any]:
    """Everything that is sent. There are no tools, and nothing about the company."""
    settings = MODEL_SETTINGS[model_id]
    output_config: dict[str, Any] = {
        "format": {"type": "json_schema", "schema": make_schema()}
    }
    if settings["effort"] is not None:
        output_config["effort"] = settings["effort"]
    return {
        "model": model_id,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "thinking": settings["thinking"],
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": make_user_message(report_text)}],
        "output_config": output_config,
    }


def highest_cost(request: dict[str, Any], batch: bool = False) -> int:
    """The most a call can cost. A token is at least one byte of text."""
    size = len(json.dumps(request, ensure_ascii=False).encode("utf-8"))
    most = size + EXTRA_INPUT_TOKENS
    return call_cost(request["model"], most, request["max_tokens"], batch)


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is not allowed")


def read_answer(text: str, stop_reason: str) -> tuple[int, str]:
    """The score and reason of a valid answer. Anything else raises ValueError."""
    if stop_reason != "end_turn":
        raise ValueError(f"the answer ended with '{stop_reason}'")
    try:
        answer = json.loads(text, parse_constant=refuse_constant)
    except (ValueError, RecursionError):
        raise ValueError("not valid JSON") from None
    if not isinstance(answer, dict) or set(answer) != {"reason", "score"}:
        raise ValueError("not exactly the fields reason and score")
    score = answer["score"]
    reason = answer["reason"]
    # In Python True counts as 1, so the exact type is compared. 5.0 is refused too.
    if type(score) is not int:
        raise ValueError("the score is not a whole number")
    if not LOWEST_SCORE <= score <= HIGHEST_SCORE:
        raise ValueError(f"the score {score} is out of range")
    if not isinstance(reason, str) or reason.strip() == "":
        raise ValueError("the reason is missing")
    if len(reason) > LONGEST_REASON:
        raise ValueError("the reason is too long")
    return score, reason


def now() -> datetime:
    return datetime.now(timezone.utc)


class Scorer:
    def __init__(
        self,
        client: Client | None,
        budget: Budget,
        folder: Path,
        clock: Callable[[], datetime] = now,
    ) -> None:
        self.client = client
        self.budget = budget
        self.folder = folder
        self.clock = clock
        folder.mkdir(parents=True, exist_ok=True)
        has_answers = len(list(folder.glob("*.json"))) > 0
        if has_answers and len(budget.costs) == 0:
            raise BudgetError("There are saved answers but no costs. Was the list deleted?")

    def score(
        self,
        model_id: str,
        report_text: str,
        accepted_at: datetime,
        repeat: int,
        allow_locked_reports: bool = False,
    ) -> Result:
        """Return the saved answer, or make one paid call."""
        question = self.prepare(model_id, report_text, accepted_at, repeat, allow_locked_reports)
        if question.path.exists():
            return self.load(question.path, question.identity)
        if self.client is None:
            raise ScorerError("Only saved answers can be used here")
        call = self.budget.reserve(highest_cost(question.request), question.note())
        # If this fails, the reservation stays, because the call may have cost money.
        answer = self.client.send(question.request)
        return self.finish(question.path, question.identity, call, answer)

    def prepare(
        self,
        model_id: str,
        report_text: str,
        accepted_at: datetime,
        repeat: int,
        allow_locked_reports: bool = False,
    ) -> Question:
        """Check the locks and the report, and build the request. Costs nothing."""
        check_may_score(model_id, accepted_at, allow_locked_reports)
        if report_text.strip() == "":
            raise ScorerError("The report is empty")
        if repeat < 1:
            raise ScorerError("Repeats are numbered from 1")
        identity = {
            "model": model_id,
            "prompt_version": PROMPT_VERSION,
            "prompt_hash": prompt_hash(),
            "settings_hash": fingerprint(
                json.dumps([MODEL_SETTINGS[model_id], MAX_OUTPUT_TOKENS])
            ),
            "report_hash": fingerprint(report_text),
            "repeat": repeat,
        }
        name = fingerprint(json.dumps(identity, sort_keys=True))
        return Question(name, self.path_of(name), identity, make_request(model_id, report_text))

    def path_of(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def finish(
        self, path: Path, identity: dict[str, Any], call: int, answer: Answer, batch: bool = False
    ) -> Result:
        """Check an answer, save it whether it is valid or not, and settle its cost."""
        cost = call_cost(identity["model"], answer.input_tokens, answer.output_tokens, batch)
        score = None
        reason = None
        error = None
        try:
            if answer.model != identity["model"]:
                raise ValueError(f"answered by another model, '{answer.model}'")
            score, reason = read_answer(answer.text, answer.stop_reason)
        except ValueError as problem:
            error = str(problem)
        result = Result(
            **identity,
            asked_at=self.clock().isoformat(),
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
            cost_nanodollars=cost,
            raw_text=answer.text,
            stop_reason=answer.stop_reason,
            score=score,
            reason=reason,
            error=error,
        )
        self.save(path, result)
        self.budget.settle(call, cost)
        return result

    def save(self, path: Path, result: Result) -> None:
        temporary = path.with_suffix(".tmp")
        text = json.dumps(asdict(result), ensure_ascii=False, indent=1)
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)

    def load(self, path: Path, identity: dict[str, Any]) -> Result:
        """Read a saved answer and check it again, so an edited file is noticed."""
        try:
            result = Result(**json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, TypeError):
            raise ScorerError(f"The saved answer {path.name} is damaged") from None
        for field in identity:
            if getattr(result, field) != identity[field]:
                raise ScorerError(f"The saved answer {path.name} belongs to another report")
        if result.error is None:
            try:
                same = read_answer(result.raw_text, result.stop_reason) == (
                    result.score, result.reason
                )
            except ValueError:
                same = False
            if not same:
                raise ScorerError(f"The saved answer {path.name} was changed")
        elif result.score is not None or result.reason is not None:
            raise ScorerError(f"The saved answer {path.name} was changed")
        return result
