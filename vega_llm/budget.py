"""The spending limit: 5 US dollars for both models and all calls together.

Before a call, the most it can possibly cost is reserved. If that doesn't fit, the call
is refused. After the call, the reservation is replaced by the real cost. A call without
a known result, such as a timeout, stays counted at its highest possible cost.

Money is counted in whole nanodollars (a billionth of a dollar), so nothing is rounded.
"""

import json
import msvcrt
import os
from dataclasses import dataclass
from pathlib import Path

DOLLAR = 1_000_000_000
LIMIT = 5 * DOLLAR


class BudgetError(Exception):
    """The call doesn't fit in the budget, or the list of costs can't be trusted."""


@dataclass(frozen=True)
class Price:
    """Nanodollars per token. $1 per million tokens is 1,000."""

    input: int
    output: int
    # Longer prompts than this cost more. None if the price is always the same.
    long_prompt: int | None = None
    long_input: int = 0
    long_output: int = 0


# Source, read 2026-12-22: https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-haiku-4-5-20251001": Price(input=1_000, output=5_000),
    "claude-haiku-5-5": Price(
        input=100, output=500, long_prompt=100_000, long_input=500, long_output=2_500
    ),
}


def call_cost(
    model_id: str, input_tokens: int, output_tokens: int, batch: bool = False
) -> int:
    """The cost of one call in nanodollars. The batch service costs exactly half."""
    if model_id not in PRICES:
        raise BudgetError(f"No price for model '{model_id}'")
    if input_tokens < 0 or output_tokens < 0:
        raise BudgetError("A number of tokens can't be negative")
    price = PRICES[model_id]
    if price.long_prompt is not None and input_tokens > price.long_prompt:
        cost = input_tokens * price.long_input + output_tokens * price.long_output
    else:
        cost = input_tokens * price.input + output_tokens * price.output
    # All prices are even numbers, so nothing is rounded.
    return cost // 2 if batch else cost


class Budget:
    """A list of all costs in a file. Lines are only added, never changed."""

    def __init__(self, path: Path, limit: int = LIMIT) -> None:
        self.path = path
        self.limit = limit
        self.costs: dict[int, int] = {}
        self.open_calls: set[int] = set()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Windows releases this lock by itself if the program stops for any reason.
        self.lock_file = open(path.with_suffix(".lock"), "a")
        try:
            msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.lock_file.close()
            raise BudgetError("Another program is using the budget") from None
        try:
            self.read()
        except BudgetError:
            self.close()
            raise

    def close(self) -> None:
        self.lock_file.close()

    def read(self) -> None:
        if not self.path.exists():
            return
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                call = row["call"]
                cost = row["cost"]
                if type(call) is not int or type(cost) is not int or cost < 0:
                    raise ValueError
                if row["event"] == "reserved" and call == len(self.costs) + 1:
                    self.open_calls.add(call)
                elif row["event"] == "settled" and call in self.open_calls:
                    self.open_calls.remove(call)
                else:
                    raise ValueError
                self.costs[call] = cost
        except (ValueError, KeyError, TypeError):
            raise BudgetError(f"{self.path.name} is damaged, so no call is allowed") from None

    def write(self, event: str, call: int, cost: int, note: str) -> None:
        row = {"event": event, "call": call, "cost": cost, "note": note}
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
            file.flush()
            # Make sure it is on the disk before the call is made.
            os.fsync(file.fileno())

    def spent(self) -> int:
        """Known costs plus the highest possible cost of calls without a result."""
        total = 0
        for cost in self.costs.values():
            total += cost
        return total

    def reserve(self, highest_cost: int, note: str) -> int:
        """Set money aside for a call and return the call's number."""
        if highest_cost <= 0:
            raise BudgetError("The highest possible cost must be above zero")
        if self.spent() + highest_cost > self.limit:
            raise BudgetError(
                f"The call could cost ${highest_cost / DOLLAR:.4f}, but only "
                f"${(self.limit - self.spent()) / DOLLAR:.4f} is left"
            )
        call = len(self.costs) + 1
        self.write("reserved", call, highest_cost, note)
        self.costs[call] = highest_cost
        self.open_calls.add(call)
        return call

    def settle(self, call: int, real_cost: int) -> None:
        """Replace the reservation with the real cost."""
        if call not in self.open_calls:
            raise BudgetError(f"Call {call} is not waiting for a cost")
        reserved = self.costs[call]
        self.write("settled", call, real_cost, "")
        self.costs[call] = real_cost
        self.open_calls.remove(call)
        if real_cost > reserved:
            raise BudgetError(
                f"Call {call} cost more than its highest possible cost. The "
                "calculation is wrong, so stop and check it"
            )
