"""Steps B and C of the real test. Step A is run_step_a.py.

Run from the project folder, only when the user says so:
    .\\.venv\\Scripts\\python run_real_test.py --score      step B, PAID
    .\\.venv\\Scripts\\python run_real_test.py --outcome    step C, only once

The approvals below are the user's decision. They are changed in a commit of their own,
after the user has approved them in writing, and never by the program.
"""

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from prepare_llm_reports import FOLDER, TEST_LISTS, load_companies
from vega_llm import timing
from vega_llm.api_client import ApiClient
from vega_llm.batch import BatchScorer
from vega_llm.budget import DOLLAR, Budget
from vega_llm.judge import EDGE, MOST_MISSING, STRONG_EDGE, Verdict, judge
from vega_llm.companies import Company
from vega_llm.extras import Extras, calculate_extras
from vega_llm.filings import Filing
from vega_llm.locks import LockedDataError, get_lock
from vega_llm.real_test import (
    TestReport,
    check_copy,
    check_report_list,
    copy_answers,
    count_per_company,
    load_prices,
    make_rows,
    score_reports,
    select_reports,
)
from vega_llm.returns import PriceHistory, find_missing, find_window
from vega_llm.scorer import Scorer
from vega_llm.sec_client import SecClient
from vega_llm.timing import TradingDay

# The model was chosen by the user on 2026-12-23.
APPROVED_MODEL: str | None = "claude-haiku-4-5-20251001"
# Step B: the total for the whole project, in nanodollars, including what is already spent.
# Approved by the user on 2026-12-23: $19.
APPROVED_LIMIT: int | None = 19_000_000_000
# The hash of the answers, written here after step B. Step C checks it.
ANSWERS_HASH: str | None = (
    "c7f51d28234bee2750c182d8b22fb70ae71426492375b179b02cc3255fe45b6e"
)
# Step C.
# Approved by the user on 2026-12-23: run it once.
OUTCOME_APPROVED = True
# The hash of the price files from step A, written here before step C.
PRICES_HASH: str | None = (
    "60e54bc8ca7c9e393629ee3d42ce94c783012602614c7ee2760d9fc623d6d984"
)

# The day the lists of filings were saved. Later filings are not in the test.
LISTED_AT = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)
CALENDAR_START = date(2025, 1, 2)
TEST_FOLDER = FOLDER / "real_test"
REPORT_LIST = TEST_FOLDER / "reports.json"
RESULT = TEST_FOLDER / "result.txt"
ANSWERS_COPY = TEST_FOLDER / "answers_copy"
PRICES = TEST_FOLDER / "prices"
PRICES_COPY = TEST_FOLDER / "prices_copy"
FIGURES = Path("docs/llm/result.json")


def check_score_approved(model_id: str | None, limit: int | None) -> tuple[str, int]:
    """Stop unless the user has approved step B."""
    if model_id is None or limit is None:
        raise LockedDataError("The user has not approved step B")
    get_lock(model_id)
    return model_id, limit


def check_outcome_approved(model_id: str | None, approved: bool, result: Path) -> str:
    """Stop unless the user has approved step C, and unless this is the first time."""
    if model_id is None or not approved:
        raise LockedDataError("The user has not approved step C")
    get_lock(model_id)
    if result.exists():
        raise LockedDataError("The outcome has already been calculated, and only once is allowed")
    return model_id


def load_saved_filings(company: Company) -> list[Filing]:
    """Only the list saved on 2026-12-22 is used. It is never fetched again."""
    path = FOLDER / "listing" / f"{company.cik}.json"
    filings = []
    for form, accession, accepted in json.loads(path.read_text(encoding="utf-8")):
        accepted_at = datetime.fromisoformat(accepted)
        filings.append(Filing(company.cik, company.name, form, accession, accepted_at))
    return filings


def load_reports(
    client: SecClient, model_id: str, companies: list[Company], days: list[TradingDay]
) -> tuple[list[TestReport], list[str]]:
    """All counted reports and the filings set aside, one company at a time."""
    reports = []
    aside = []
    for number, company in enumerate(companies, start=1):
        found, set_aside = select_reports(
            client, model_id, [(company, load_saved_filings(company))], days, LISTED_AT,
            TEST_FOLDER / "filings", allow_locked_reports=True,
        )
        reports.extend(found)
        aside.extend(set_aside)
        if number % 50 == 0:
            print(f"  {number} of {len(companies)} companies", flush=True)
    return reports, aside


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
        "Only counted reports are in the missing percentage. If companies that are never or "
        "seldom counted are included, up to about 8% of the reports could be absent.",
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


def check_answers(scorer: Scorer, model_id: str, reports: list[TestReport]) -> None:
    """Stop if step B left too many reports without any answer at all.

    Invalid answers are answers. A few without an answer are listed as missing.
    """
    without = 0
    for report in reports:
        if report.problem is None:
            question = scorer.prepare(
                model_id, report.text, report.filing.accepted_at, 1, allow_locked_reports=True
            )
            without += not question.path.exists()
    if without > MOST_MISSING * len(reports):
        raise LockedDataError(f"{without} reports have no answers, so step B is not finished")


def answer_paths(scorer: Scorer, model_id: str, reports: list[TestReport]) -> list[Path]:
    """The saved answers of the counted reports."""
    paths = []
    for report in reports:
        if report.problem is None:
            question = scorer.prepare(
                model_id, report.text, report.filing.accepted_at, 1, allow_locked_reports=True
            )
            if question.path.exists():
                paths.append(question.path)
    return paths


def summarise_step_b(
    scorer: Scorer,
    model_id: str,
    reports: list[TestReport],
    spy: PriceHistory,
    histories: dict[int, PriceHistory | None],
    days: list[TradingDay],
) -> None:
    """Counts only. Never a score, a reason, a price or the text of an invalid answer."""
    valid = 0
    invalid = 0
    without_answer = 0
    missing = 0
    for report in reports:
        window = find_window(report.filing.accepted_at, days)
        is_missing = find_missing(histories[report.company.cik], spy, window)[1] is not None
        if report.problem is not None:
            is_missing = True
        else:
            question = scorer.prepare(
                model_id, report.text, report.filing.accepted_at, 1, allow_locked_reports=True
            )
            if not question.path.exists():
                without_answer += 1
                is_missing = True
            elif scorer.load(question.path, question.identity).error is not None:
                invalid += 1
                is_missing = True
                print(f"  invalid answer: {report.company.name}, {window.days[0]}")
            else:
                valid += 1
        missing += is_missing
    print(f"Valid answers: {valid}, invalid: {invalid}, no answer: {without_answer}")
    print(f"MISSING in total: {missing} of {len(reports)} = {missing / len(reports):.2%}, "
          f"limit {MOST_MISSING:.0%}")


def describe_extras(extras: Extras) -> str:
    """The descriptive figures as text."""
    lines = ["", "Correlation with the return above SPY, for each predictor by itself:"]
    for name in extras.correlations:
        found = extras.correlations[name]
        lines.append(f"  {name}: {found.value:+.3f} ({found.low:+.3f} to {found.high:+.3f})")
    lines.append("Average return above SPY for five groups, lowest scores first:")
    for number, group in enumerate(extras.groups, start=1):
        lowest, highest = extras.group_scores[number - 1]
        lines.append(f"  Group {number}, scores {lowest:+d} to {highest:+d}: {group.value:+.2%} "
                     f"({group.low:+.2%} to {group.high:+.2%})")
    lines.append(f"  All reports: {extras.average_of_all:+.2%}")
    return "\n".join(lines) + "\n"


def save_figures(verdict: Verdict, extras: Extras, path: Path) -> None:
    """The figures for the chart. No single report's score or return is saved."""
    groups = []
    for group, (lowest, highest) in zip(extras.groups, extras.group_scores):
        groups.append({"value": group.value, "low": group.low, "high": group.high,
                       "lowest_score": lowest, "highest_score": highest})
    path.write_text(json.dumps({"outcome": verdict.outcome, "groups": groups}, indent=1),
                    encoding="utf-8")


def refuse_to_fetch(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
    raise LockedDataError("Steps B and C only uses prices that were saved in step A")


def score() -> None:
    """Step B. Prints no score."""
    model_id, limit = check_score_approved(APPROVED_MODEL, APPROVED_LIMIT)
    if ANSWERS_COPY.exists():
        raise LockedDataError("Step B is finished")
    client = SecClient()
    days = timing.load_trading_days(CALENDAR_START, LISTED_AT.date())
    reports, _ = load_reports(client, model_id, load_companies(TEST_LISTS[model_id]), days)
    check_report_list(reports, REPORT_LIST)
    budget = Budget(FOLDER / "costs.jsonl", limit=limit)
    try:
        api = ApiClient(paid_calls_approved=True)
        scorer = Scorer(api, budget, FOLDER / "answers")
        score_reports(
            BatchScorer(api, scorer, TEST_FOLDER / "batch.json"), model_id, reports,
            allow_locked_reports=True,
        )
        print(f"Spent in total: ${budget.spent() / DOLLAR:.4f}, calls without a known cost: "
              f"{len(budget.open_calls)}")
        spy, histories, _ = load_prices(
            client, reports, days, TEST_FOLDER / "prices", allow_locked_prices=True,
            fetch=refuse_to_fetch,
        )
        summarise_step_b(scorer, model_id, reports, spy, histories, days)
        paths = answer_paths(scorer, model_id, reports)
        print(f"Copied {len(paths)} answers. SHA-256: {copy_answers(paths, ANSWERS_COPY)}")
    finally:
        budget.close()


def outcome() -> None:
    """Step C. Makes no paid calls and downloads no prices."""
    model_id = check_outcome_approved(APPROVED_MODEL, OUTCOME_APPROVED, RESULT)
    if (TEST_FOLDER / "batch.json").exists():
        raise LockedDataError("A batch from step B is still under way")
    client = SecClient()
    days = timing.load_trading_days(CALENDAR_START, LISTED_AT.date())
    companies = load_companies(TEST_LISTS[model_id])
    reports, aside = load_reports(client, model_id, companies, days)
    check_report_list(reports, REPORT_LIST)
    budget = Budget(FOLDER / "costs.jsonl")
    try:
        scorer = Scorer(None, budget, FOLDER / "answers")
        check_answers(scorer, model_id, reports)
        check_copy(answer_paths(scorer, model_id, reports), ANSWERS_COPY, ANSWERS_HASH)
        check_copy(list(PRICES.iterdir()), PRICES_COPY, PRICES_HASH)
        spy, histories, notes = load_prices(
            client, reports, days, PRICES, allow_locked_prices=True,
            fetch=refuse_to_fetch,
        )
        rows, more_notes = make_rows(
            scorer, model_id, reports, spy, histories, days, allow_locked_reports=True,
            allow_returns=True,
        )
    finally:
        budget.close()
    few = count_per_company(companies, reports)
    # The user wants to be told before anything is calculated.
    missing = 0
    for row in rows:
        missing += row.missing is not None
    if missing > MOST_MISSING * len(rows):
        raise LockedDataError(f"{missing} of {len(rows)} reports are missing, above the limit")
    verdict = judge(rows, allow_returns=True)
    extras = calculate_extras(rows, verdict, allow_returns=True)
    text = describe(verdict, notes + more_notes + few + aside)
    with open(RESULT, "x", encoding="utf-8") as file:
        file.write(text + describe_extras(extras))
    save_figures(verdict, extras, FIGURES)
    # The long list of notes is only in the file.
    print(text.split("\nNotes:")[0] + "\n" + describe_extras(extras))


def main() -> None:
    if sys.argv[1:] == ["--score"]:
        score()
    elif sys.argv[1:] == ["--outcome"]:
        outcome()
    else:
        print("Choose --score (step B) or --outcome (step C). Both need the user's approval.")


if __name__ == "__main__":
    main()
