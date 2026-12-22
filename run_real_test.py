"""The real test. It refuses to start until the user has chosen a model and a limit.

Run from the project folder, only when the user says so:
    .\\.venv\\Scripts\\python run_real_test.py

The two values below are the user's decision. They are changed in a commit of their own,
after the user has approved them in writing, and never by the program.
"""

from datetime import date, datetime, timezone
from pathlib import Path

from prepare_llm_reports import FOLDER, TEST_LISTS, load_companies, load_filings
from vega_llm import timing
from vega_llm.api_client import ApiClient
from vega_llm.batch import BatchScorer
from vega_llm.budget import DOLLAR, Budget
from vega_llm.judge import EDGE, STRONG_EDGE, Verdict, judge
from vega_llm.locks import LockedDataError, get_lock
from vega_llm.real_test import (
    count_per_company,
    load_prices,
    make_rows,
    score_reports,
    select_reports,
)
from vega_llm.scorer import Scorer
from vega_llm.sec_client import SecClient

# The model was chosen by the user on 2026-12-23. The limit for the rest is not approved yet.
APPROVED_MODEL: str | None = "claude-haiku-4-5-20251001"
# The total for the whole project, in nanodollars, including what is already spent.
APPROVED_LIMIT: int | None = None

# The day the lists of filings were saved. Later filings are not in the test.
LISTED_AT = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)
CALENDAR_START = date(2025, 1, 2)
RESULT = FOLDER / "real_test" / "result.txt"


def check_approved(model_id: str | None, limit: int | None, result: Path) -> tuple[str, int]:
    """Stop unless the user has decided, and unless this is the first run."""
    if model_id is None or limit is None:
        raise LockedDataError("The user has not approved the real test")
    get_lock(model_id)
    if result.exists():
        raise LockedDataError("The real test has already been run, and it is run only once")
    return model_id, limit


def describe(verdict: Verdict, notes: list[str]) -> str:
    """The whole result as text, with every missing report."""
    lines = [
        verdict.outcome,
        f"Reports: {verdict.reports}, missing: {len(verdict.missing)}, weeks: {verdict.weeks} "
        f"(count as {verdict.effective_weeks:.1f} equal weeks)",
        f"a) Correlation: {verdict.correlation.value:+.3f} "
        f"({verdict.correlation.low:+.3f} to {verdict.correlation.high:+.3f})",
        f"b) Beyond the baselines: {verdict.beyond_baselines.value:+.3f} "
        f"({verdict.beyond_baselines.low:+.3f} to {verdict.beyond_baselines.high:+.3f})",
        f"c) Top 20% above SPY: {verdict.top_return:+.2%}, before costs",
        f"Reports without listed words: {verdict.without_list_words}",
        "",
        "Extra figures that did not decide the outcome:",
        f"Interval for c: {verdict.top_interval.low:+.2%} to {verdict.top_interval.high:+.2%}",
    ]
    paired = verdict.paired_weeks
    if paired is None:
        lines.append("Correlation with weeks in pairs: can't be calculated, too few pairs")
    else:
        lines.append(f"Correlation with weeks in pairs: {paired.value:+.3f} "
                     f"({paired.low:+.3f} to {paired.high:+.3f})")
    if verdict.outcome == EDGE and verdict.correlation.high < STRONG_EDGE:
        lines.append(f"The edge is weak: the interval is entirely below {STRONG_EDGE}")
    lines.extend(["", "Missing:"])
    lines.extend(verdict.missing)
    lines.extend(["", "Notes:"])
    lines.extend(notes)
    return "\n".join(lines) + "\n"


def main() -> None:
    model_id, limit = check_approved(APPROVED_MODEL, APPROVED_LIMIT, RESULT)
    folder = RESULT.parent
    client = SecClient()
    days = timing.load_trading_days(CALENDAR_START, LISTED_AT.date())
    listed = []
    companies = load_companies(TEST_LISTS[model_id])
    for company in companies:
        listed.append((company, load_filings(client, company)))
    reports, aside = select_reports(
        client, model_id, listed, days, LISTED_AT, folder / "filings", allow_locked_reports=True
    )
    print(f"{len(reports)} counted reports, {len(aside)} filings set aside")

    budget = Budget(FOLDER / "costs.jsonl", limit=limit)
    api = ApiClient(paid_calls_approved=True)
    scorer = Scorer(api, budget, FOLDER / "answers")
    score_reports(
        BatchScorer(api, scorer, folder / "batch.json"), model_id, reports,
        allow_locked_reports=True,
    )
    print(f"Spent in total: ${budget.spent() / DOLLAR:.2f}")

    spy, histories, notes = load_prices(
        client, reports, days, folder / "prices", allow_locked_prices=True
    )
    rows, more_notes = make_rows(
        scorer, model_id, reports, spy, histories, days, allow_locked_reports=True,
        allow_returns=True,
    )
    few = count_per_company(companies, reports)
    text = describe(judge(rows, allow_returns=True), notes + more_notes + few + aside)
    with open(RESULT, "x", encoding="utf-8") as file:
        file.write(text)
    print(text)
    budget.close()


if __name__ == "__main__":
    main()
