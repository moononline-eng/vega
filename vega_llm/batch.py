"""Score many reports with the batch service, which costs half.

The rules are the same as for single calls: the highest possible cost is reserved before
anything is sent, every answer is saved, and invalid answers are never asked for again.
Only one batch is under way at a time. Its details are on disk before it is sent, so a
stopped program can continue.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from vega_llm.api_client import BatchClient
from vega_llm.scorer import Question, Scorer, highest_cost

# The service allows 100,000 requests and 256 MB. Small batches keep little money
# reserved at a time.
MOST_REQUESTS = 200
MOST_BYTES = 100_000_000
# A request that got no answer is sent at most this many times in total.
MOST_ATTEMPTS = 3


class BatchError(Exception):
    """A batch is in an unknown state or doesn't match what was sent."""


@dataclass(frozen=True)
class BatchReport:
    text: str
    accepted_at: datetime


@dataclass(frozen=True)
class Collected:
    """How many answers came, and the requests that got none, by kind."""

    answers: int
    unanswered: dict[str, int]
    # How many answers had each price level, according to the API.
    tiers: dict[str, int] = field(default_factory=dict, compare=False)


class BatchScorer:
    def __init__(self, client: BatchClient, scorer: Scorer, state_path: Path) -> None:
        self.client = client
        self.scorer = scorer
        self.path = state_path
        self.attempts_path = state_path.with_name("attempts.json")

    def read_state(self) -> dict | None:
        """The batch under way, or None."""
        if not self.path.exists():
            return None
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(state["requests"], dict) or "batch_id" not in state:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise BatchError(f"{self.path.name} is damaged") from None
        return state

    def write_state(self, state: dict) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(temporary, self.path)

    def read_attempts(self) -> dict[str, int]:
        """How many times each request was sent, also by earlier runs."""
        if not self.attempts_path.exists():
            return {}
        return json.loads(self.attempts_path.read_text(encoding="utf-8"))

    def submit(
        self, model_id: str, reports: list[BatchReport], allow_locked_reports: bool = False
    ) -> int:
        """Send the next reports without a saved answer. Returns how many were sent."""
        if self.read_state() is not None:
            raise BatchError("A batch is already under way")
        # All locks are checked before any money is reserved.
        questions: dict[str, Question] = {}
        attempts = self.read_attempts()
        for report in reports:
            question = self.scorer.prepare(
                model_id, report.text, report.accepted_at, 1, allow_locked_reports
            )
            has_tries_left = attempts.get(question.name, 0) < MOST_ATTEMPTS
            if not question.path.exists() and has_tries_left:
                questions[question.name] = question

        budget = self.scorer.budget
        chosen = []
        state: dict = {"batch_id": None, "requests": {}}
        size = 0
        for question in questions.values():
            highest = highest_cost(question.request, batch=True)
            size += len(json.dumps(question.request).encode("utf-8"))
            is_full = len(chosen) == MOST_REQUESTS or size > MOST_BYTES
            no_money = budget.spent() + highest > budget.limit
            if len(chosen) > 0 and (is_full or no_money):
                break
            # The first one is always tried, so that a lack of money stops the program.
            call = budget.reserve(highest, "batch " + question.note())
            chosen.append((question.name, question.request))
            attempts[question.name] = attempts.get(question.name, 0) + 1
            state["requests"][question.name] = {"call": call, "identity": question.identity}
        if len(chosen) == 0:
            return 0
        self.write_state(state)
        self.attempts_path.write_text(json.dumps(attempts), encoding="utf-8")
        state["batch_id"] = self.client.create_batch(chosen)
        self.write_state(state)
        return len(chosen)

    def collect(self) -> Collected | None:
        """Save all answers of the batch under way. None if it isn't finished."""
        state = self.read_state()
        if state is None:
            raise BatchError("No batch is under way")
        if state["batch_id"] is None:
            raise BatchError(
                "It is unknown whether the last batch was created. Look in the Console, "
                "then use set_batch_id or confirm_not_created"
            )
        if not self.client.batch_has_ended(state["batch_id"]):
            return None

        results = {}
        for result in self.client.batch_results(state["batch_id"]):
            if result.name not in state["requests"] or result.name in results:
                raise BatchError("The batch has a result that doesn't belong to it")
            results[result.name] = result

        budget = self.scorer.budget
        answers = 0
        unanswered: dict[str, int] = {}
        tiers: dict[str, int] = {}
        for name in state["requests"]:
            call = state["requests"][name]["call"]
            identity = state["requests"][name]["identity"]
            path = self.scorer.path_of(name)
            kind = "no result" if name not in results else results[name].kind
            if kind == "succeeded":
                answers += 1
                tier = str(results[name].answer.tier)
                tiers[tier] = tiers.get(tier, 0) + 1
            else:
                unanswered[kind] = unanswered.get(kind, 0) + 1
            if call not in budget.open_calls:
                continue  # done before the program was stopped
            if path.exists():
                budget.settle(call, self.scorer.load(path, identity).cost_nanodollars)
            elif kind == "succeeded":
                self.scorer.finish(path, identity, call, results[name].answer, batch=True)
            elif kind != "no result":
                # The official documentation says that these are not billed.
                budget.settle(call, 0)
            # Without a result, the highest cost stays counted.
        self.path.unlink()
        return Collected(answers, unanswered, tiers)

    def set_batch_id(self, batch_id: str) -> None:
        """After a lost connection: the batch exists, with this ID."""
        state = self.read_state()
        if state is None or state["batch_id"] is not None:
            raise BatchError("No batch is waiting for an ID")
        state["batch_id"] = batch_id
        self.write_state(state)

    def confirm_not_created(self) -> None:
        """After a lost connection: a person has seen that no batch was created."""
        state = self.read_state()
        if state is None or state["batch_id"] is not None:
            raise BatchError("No batch is waiting for an ID")
        for request in state["requests"].values():
            if request["call"] in self.scorer.budget.open_calls:
                self.scorer.budget.settle(request["call"], 0)
        self.path.unlink()
