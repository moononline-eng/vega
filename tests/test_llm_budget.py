"""Tests for the spending limit. Nothing here can make a real call."""

from pathlib import Path

import pytest

from vega_llm import budget
from vega_llm.budget import DOLLAR, Budget, BudgetError, call_cost

HAIKU_45 = "claude-haiku-4-5-20251001"
HAIKU_55 = "claude-haiku-5-5"


@pytest.mark.parametrize(
    "model, input_tokens, output_tokens, dollars",
    [
        (HAIKU_45, 1_000_000, 0, 1.00),
        (HAIKU_45, 0, 1_000_000, 5.00),
        (HAIKU_45, 10_000, 100, 0.0105),
        (HAIKU_55, 100_000, 1_000, 0.0105),  # 0.01 + 0.0005
        (HAIKU_55, 100_001, 1_000, 0.0525005),  # everything at the higher price
    ],
)
def test_official_prices(model: str, input_tokens: int, output_tokens: int, dollars: float) -> None:
    assert call_cost(model, input_tokens, output_tokens) == round(dollars * DOLLAR)


def test_unknown_models_and_negative_tokens_have_no_price() -> None:
    with pytest.raises(BudgetError, match="No price"):
        call_cost("claude-other", 1, 1)
    with pytest.raises(BudgetError, match="negative"):
        call_cost(HAIKU_45, -1, 1)


def test_the_limit_is_five_dollars(tmp_path: Path) -> None:
    assert budget.LIMIT == 5 * DOLLAR
    costs = Budget(tmp_path / "costs.jsonl")
    costs.reserve(5 * DOLLAR, "exactly the limit")
    with pytest.raises(BudgetError, match=r"only \$0.0000 is left"):
        costs.reserve(1, "one nanodollar too much")
    costs.close()


def test_a_reservation_is_replaced_by_the_real_cost(tmp_path: Path) -> None:
    costs = Budget(tmp_path / "costs.jsonl", limit=100)
    first = costs.reserve(60, "a")
    assert costs.spent() == 60
    with pytest.raises(BudgetError):
        costs.reserve(41, "b")
    costs.settle(first, 10)
    assert costs.spent() == 10
    costs.reserve(90, "c")
    assert costs.spent() == 100
    costs.close()


def test_costs_are_remembered_and_unknown_ones_stay_at_the_highest(tmp_path: Path) -> None:
    path = tmp_path / "costs.jsonl"
    costs = Budget(path, limit=100)
    costs.settle(costs.reserve(50, "known"), 5)
    costs.reserve(70, "the program stopped here")
    costs.close()
    again = Budget(path, limit=100)
    assert again.spent() == 75
    assert again.open_calls == {2}
    with pytest.raises(BudgetError):
        again.reserve(26, "too much")
    assert again.reserve(25, "fits") == 3
    again.close()


def test_a_call_can_only_be_settled_once(tmp_path: Path) -> None:
    costs = Budget(tmp_path / "costs.jsonl")
    call = costs.reserve(50, "a")
    costs.settle(call, 5)
    with pytest.raises(BudgetError, match="not waiting"):
        costs.settle(call, 0)
    with pytest.raises(BudgetError, match="above zero"):
        costs.reserve(0, "free")
    costs.close()


def test_a_cost_above_the_reservation_is_counted_and_stops_the_run(tmp_path: Path) -> None:
    costs = Budget(tmp_path / "costs.jsonl")
    call = costs.reserve(50, "a")
    with pytest.raises(BudgetError, match="more than its highest"):
        costs.settle(call, 51)
    assert costs.spent() == 51
    costs.close()


@pytest.mark.parametrize(
    "line",
    [
        '{"event": "reserved", "call": 2, "co',  # cut off
        '{"event": "reserved", "call": 3, "cost": 5}',  # call 2 is missing
        '{"event": "settled", "call": 2, "cost": 5}',  # never reserved
        '{"event": "reserved", "call": 2, "cost": -5}',
        '{"event": "reserved", "call": 2, "cost": 0.5}',
        '{"event": "refund", "call": 1, "cost": 0}',
        "[]",
    ],
)
def test_a_damaged_list_stops_all_calls(tmp_path: Path, line: str) -> None:
    path = tmp_path / "costs.jsonl"
    path.write_text('{"event": "reserved", "call": 1, "cost": 5}\n' + line + "\n", encoding="utf-8")
    with pytest.raises(BudgetError, match="damaged"):
        Budget(path)
    path.write_text('{"event": "reserved", "call": 1, "cost": 5}\n', encoding="utf-8")
    Budget(path).close()  # the lock was released


def test_two_programs_cannot_spend_at_the_same_time(tmp_path: Path) -> None:
    first = Budget(tmp_path / "costs.jsonl")
    with pytest.raises(BudgetError, match="Another program"):
        Budget(tmp_path / "costs.jsonl")
    first.close()
    Budget(tmp_path / "costs.jsonl").close()
