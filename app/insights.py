"""Pure month-by-month rules for the Insights page. Amounts are integer minor units."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.ledger_models import (
    InsightCategory,
    InsightChange,
    InsightChangeCategory,
    InsightMonth,
    InsightSummary,
    decimal_amount,
)

InsightPeriod = Literal["3", "6", "12", "all"]

# A first or last data month missing more than this many days is treated as unfinished.
COVERAGE_GAP = timedelta(days=7)
MAX_MONTHS = 240
BASELINE_MONTHS = 3

CategoryKey = tuple[str | None, str]


@dataclass(frozen=True)
class Cell:
    """One month's counted total for a direction and effective category."""

    month: str
    direction: str
    category_id: str | None
    category_name: str
    minor: int


@dataclass(frozen=True)
class Overview:
    months: tuple[InsightMonth, ...]
    current: InsightSummary | None
    previous: InsightSummary | None
    categories: tuple[InsightCategory, ...]
    change: InsightChange | None
    untagged: str
    untagged_share: str | None
    # First and last day of the charted months, for the merchant and expense lists.
    date_from: str | None
    date_to: str | None


def _index(month: str) -> int:
    return int(month[:4]) * 12 + int(month[5:7]) - 1


def _month(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _first_day(month: str) -> date:
    return date(int(month[:4]), int(month[5:7]), 1)


def _last_day(month: str) -> date:
    return _first_day(_month(_index(month) + 1)) - timedelta(days=1)


def rounded_share(amount: int, count: int) -> int:
    """Average in minor units, rounding half away from zero."""
    return int((Decimal(amount) / count).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _percent(part: int, whole: int) -> str | None:
    if whole == 0:
        return None
    return str((Decimal(part) * 100 / whole).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def is_partial(month: str, first: date, last: date, today: date) -> bool:
    start, end = _first_day(month), _last_day(month)
    if end >= today:
        return True
    if start <= first <= end and first - start >= COVERAGE_GAP:
        return True
    return start <= last <= end and end - last >= COVERAGE_GAP


def build_overview(
    cells: Sequence[Cell],
    first: date | None,
    last: date | None,
    *,
    period: InsightPeriod,
    change_month: str | None,
    today: date,
) -> Overview:
    if first is None or last is None or not cells:
        return Overview((), None, None, (), None, "0.00", None, None, None)

    totals: dict[tuple[str, str], int] = {}
    spending: dict[tuple[str, CategoryKey], int] = {}
    for cell in cells:
        total_key = (cell.month, cell.direction)
        totals[total_key] = totals.get(total_key, 0) + cell.minor
        if cell.direction == "expense":
            spending_key = (cell.month, (cell.category_id, cell.category_name))
            spending[spending_key] = spending.get(spending_key, 0) + cell.minor

    data_months = {cell.month for cell in cells}
    end = max(map(_index, data_months))
    start = max(min(map(_index, data_months)), end - MAX_MONTHS + 1)
    months = [_month(index) for index in range(start, end + 1)]
    partial = {month: is_partial(month, first, last, today) for month in months}
    # A month with nothing saved is a gap in the imports, not a month without spending.
    complete = [month for month in months if month in data_months and not partial[month]]

    def income(month: str) -> int:
        return totals.get((month, "income"), 0)

    def expenses(month: str) -> int:
        return totals.get((month, "expense"), 0)

    def summary(chosen: Sequence[str]) -> InsightSummary | None:
        if not chosen:
            return None
        earned = sum(map(income, chosen))
        spent = sum(map(expenses, chosen))
        return InsightSummary(
            len(chosen),
            decimal_amount(rounded_share(spent, len(chosen))),
            decimal_amount(earned - spent),
            _percent(earned - spent, earned),
        )

    anchor = _index(complete[-1]) if complete else end
    first_index = start if period == "all" else max(start, anchor - int(period) + 1)
    window = [month for month in months if _index(month) >= first_index]
    counted = [month for month in complete if first_index <= _index(month) <= anchor]

    previous = None
    if period != "all" and len(counted) == int(period):
        earlier = [
            month for month in complete if first_index - int(period) <= _index(month) < first_index
        ]
        # Compare only like with like: the same number of finished months.
        if len(earlier) == int(period):
            previous = summary(earlier)

    names = sorted({key for month, key in spending if month in window}, key=lambda k: k[1])
    categories = []
    for key in names:
        amounts = [spending.get((month, key), 0) for month in window]
        if sum(amounts):
            categories.append((sum(amounts), key, amounts))
    categories.sort(key=lambda item: -item[0])

    window_spent = sum(map(expenses, window))
    untagged = sum(
        amounts for total, key, values in categories if key[0] is None for amounts in values
    )

    return Overview(
        tuple(
            InsightMonth(
                month,
                decimal_amount(income(month)),
                decimal_amount(expenses(month)),
                decimal_amount(income(month) - expenses(month)),
                partial[month],
                month in data_months,
            )
            for month in window
        ),
        summary(counted),
        previous,
        tuple(
            InsightCategory(
                key[0],
                key[1],
                decimal_amount(total),
                tuple(map(decimal_amount, amounts)),
            )
            for total, key, amounts in categories
        ),
        _change(months, data_months, partial, complete, spending, change_month),
        decimal_amount(untagged),
        _percent(untagged, window_spent),
        _first_day(window[0]).isoformat(),
        _last_day(window[-1]).isoformat(),
    )


def _change(
    months: Sequence[str],
    data_months: set[str],
    partial: dict[str, bool],
    complete: Sequence[str],
    spending: dict[tuple[str, CategoryKey], int],
    requested: str | None,
) -> InsightChange | None:
    """One month's spending against the average of up to three finished months before it."""
    options = [
        month
        for month in months
        if month in data_months and complete and _index(month) > _index(complete[0])
    ]
    if not options:
        return None
    finished = [month for month in options if not partial[month]]
    chosen = requested if requested in options else (finished or options)[-1]
    baseline = [month for month in complete if _index(month) < _index(chosen)][-BASELINE_MONTHS:]
    keys = {key for month, key in spending if month == chosen or month in baseline}
    rows = []
    for key in keys:
        current = spending.get((chosen, key), 0)
        average = rounded_share(
            sum(spending.get((month, key), 0) for month in baseline), len(baseline)
        )
        if current or average:
            rows.append((current - average, key, current, average))
    rows.sort(key=lambda row: (-abs(row[0]), row[1][1]))
    current_total = sum(value for (month, _), value in spending.items() if month == chosen)
    average_total = rounded_share(
        sum(value for (month, _), value in spending.items() if month in baseline), len(baseline)
    )
    return InsightChange(
        chosen,
        partial[chosen],
        tuple(baseline),
        tuple(options),
        decimal_amount(current_total),
        decimal_amount(average_total),
        decimal_amount(current_total - average_total),
        tuple(
            InsightChangeCategory(
                key[0],
                key[1],
                decimal_amount(current),
                decimal_amount(average),
                decimal_amount(difference),
            )
            for difference, key, current, average in rows
        ),
    )
