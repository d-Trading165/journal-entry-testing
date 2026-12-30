"""The journal-entry tests.

Each function takes the journals and returns what it flagged. None of them knows
which entries were planted: the rules are fixed here, before any result is seen.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List, Sequence, Tuple

from .calendar_uk import non_working_reason
from .ledger import Journal, parse_money

# ---------------------------------------------------------------------------
# 0. Completeness of the population
# ---------------------------------------------------------------------------


def completeness(journals: Sequence[Journal], trial_balance: Sequence[dict],
                 chart: Sequence[dict], period_start: date, period_end: date) -> dict:
    """Agree the journal listing to the trial balance before testing anything in it."""
    known = {row["account_code"] for row in chart}
    ledger_net: Dict[str, int] = defaultdict(int)
    unbalanced, unknown_accounts, out_of_period, one_sided = [], [], [], []
    lines = debits = credits = 0
    for journal in journals:
        journal_debits = sum(line.debit for line in journal.lines)
        journal_credits = sum(line.credit for line in journal.lines)
        if journal_debits != journal_credits:
            unbalanced.append(journal.journal_id)
        if not period_start <= journal.posting_date <= period_end:
            out_of_period.append(journal.journal_id)
        for line in journal.lines:
            lines += 1
            debits += line.debit
            credits += line.credit
            ledger_net[line.account] += line.debit - line.credit
            if line.account not in known:
                unknown_accounts.append(f"{journal.journal_id}:{line.line_no}")
            if (line.debit > 0) == (line.credit > 0):
                one_sided.append(f"{journal.journal_id}:{line.line_no}")
    differences = []
    tb_accounts = set()
    for row in trial_balance:
        code = row["account_code"]
        tb_accounts.add(code)
        tb_net = parse_money(row["debit"]) - parse_money(row["credit"])
        if tb_net != ledger_net.get(code, 0):
            differences.append({"account_code": code, "trial_balance": tb_net,
                                "ledger": ledger_net.get(code, 0)})
    for code in sorted(set(ledger_net) - tb_accounts):
        differences.append({"account_code": code, "trial_balance": 0, "ledger": ledger_net[code]})
    return {
        "journals": len(journals), "lines": lines,
        "total_debits": debits, "total_credits": credits,
        "unbalanced_journals": unbalanced,
        "lines_not_debit_xor_credit": one_sided,
        "lines_on_unknown_accounts": unknown_accounts,
        "journals_posted_outside_period": out_of_period,
        "accounts_agreed_to_trial_balance": len(tb_accounts) - len(differences),
        "accounts_in_trial_balance": len(tb_accounts),
        "trial_balance_differences": differences,
        "first_entered": min(j.entered_at for j in journals).isoformat(timespec="seconds"),
        "last_entered": max(j.entered_at for j in journals).isoformat(timespec="seconds"),
    }


# ---------------------------------------------------------------------------
# 1. Duplicates
# ---------------------------------------------------------------------------

DOCUMENT_SOURCES = ("SI", "CR", "PI", "PP")   # sources that carry a counterparty and a document reference
NEAR_SOURCES = ("PI", "PP")
NEAR_WINDOW_DAYS = 14


def duplicates_exact(journals: Iterable[Journal],
                     sources: Sequence[str] = DOCUMENT_SOURCES) -> List[List[Journal]]:
    """Same source, counterparty, document reference and amount on more than one journal."""
    groups: Dict[Tuple[str, str, str, int], List[Journal]] = defaultdict(list)
    for journal in journals:
        if journal.source in sources and journal.counterparty and journal.doc_ref:
            groups[(journal.source, journal.counterparty, journal.doc_ref, journal.total)].append(journal)
    return [sorted(group, key=lambda j: j.entered_at) for group in groups.values() if len(group) > 1]


def normalise_ref(ref: str) -> str:
    """Strip what a re-keyed reference usually differs by: case, punctuation, O for 0, leading zeros."""
    ref = re.sub(r"[^A-Z0-9]", "", ref.upper()).replace("O", "0")
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", ref)


@dataclass
class NearPair:
    first: Journal
    second: Journal
    days_apart: int
    same_ref_once_normalised: bool


def duplicates_near(journals: Iterable[Journal], sources: Sequence[str] = NEAR_SOURCES,
                    window_days: int = NEAR_WINDOW_DAYS) -> List[NearPair]:
    """Same source, counterparty and amount, different reference, entered within the window."""
    groups: Dict[Tuple[str, str, int], List[Journal]] = defaultdict(list)
    for journal in journals:
        if journal.source in sources and journal.counterparty and journal.doc_ref:
            groups[(journal.source, journal.counterparty, journal.total)].append(journal)
    pairs = []
    for group in groups.values():
        group.sort(key=lambda j: j.entered_at)
        for i, first in enumerate(group):
            for second in group[i + 1:]:
                days = (second.entered_at.date() - first.entered_at.date()).days
                if days <= window_days and first.doc_ref != second.doc_ref:
                    pairs.append(NearPair(first, second, days,
                                          normalise_ref(first.doc_ref) == normalise_ref(second.doc_ref)))
    return sorted(pairs, key=lambda p: p.first.entered_at)


# ---------------------------------------------------------------------------
# 2. Round sums
# ---------------------------------------------------------------------------

ROUND_UNIT = 100_000        # £1,000.00 in pence
RECURRING_MONTHS = 6


@dataclass
class RoundHit:
    journal: Journal
    amount: int
    triage: str


def round_sums(journals: Sequence[Journal], unit: int = ROUND_UNIT) -> List[RoundHit]:
    """Journals with a line that is an exact multiple of ``unit`` (default £1,000).

    Triage is by rule, not by eye: a series is 'recurring' when the same source,
    accounts and amount appear in six or more different months; anything else from
    a non-manual source is listed separately; what remains are manual one-offs.
    """
    def largest_round_line(journal: Journal) -> int:
        amounts = [max(line.debit, line.credit) for line in journal.lines]
        return max((a for a in amounts if a >= unit and a % unit == 0), default=0)

    flagged = [(journal, largest_round_line(journal)) for journal in journals]
    flagged = [(journal, amount) for journal, amount in flagged if amount]
    months: Dict[Tuple[str, str, int], set] = defaultdict(set)
    for journal, amount in flagged:
        months[(journal.source, journal.accounts, amount)].add(journal.posting_date.strftime("%Y-%m"))
    hits = []
    for journal, amount in flagged:
        if len(months[(journal.source, journal.accounts, amount)]) >= RECURRING_MONTHS:
            triage = "recurring series"
        elif journal.source != "MAN":
            triage = "non-manual source"
        else:
            triage = "manual one-off"
        hits.append(RoundHit(journal, amount, triage))
    return sorted(hits, key=lambda h: h.journal.entered_at)


# ---------------------------------------------------------------------------
# 3. Weekend and bank-holiday postings
# ---------------------------------------------------------------------------

SYSTEM_USER = "SYSTEM"


@dataclass
class CalendarHit:
    journal: Journal
    reason: str
    triage: str


def weekend_postings(journals: Iterable[Journal]) -> List[CalendarHit]:
    """Journals whose entry timestamp falls on a Saturday, Sunday or bank holiday.

    The entry timestamp is used, not the posting date: month-end journals are
    routinely dated to a month end that happens to be a weekend.
    """
    hits = []
    for journal in journals:
        reason = non_working_reason(journal.entered_at.date())
        if reason:
            triage = "scheduled or system" if journal.user == SYSTEM_USER else "keyed by a user"
            hits.append(CalendarHit(journal, reason, triage))
    return sorted(hits, key=lambda h: h.journal.entered_at)


def weekend_posting_dates(journals: Iterable[Journal]) -> int:
    """How many journals are *dated* to a non-working day (information only)."""
    return sum(1 for journal in journals if non_working_reason(journal.posting_date))


# ---------------------------------------------------------------------------
# 4. Sequence gaps
# ---------------------------------------------------------------------------


@dataclass
class SequenceResult:
    first: int
    last: int
    present: int
    missing: List[int]
    repeated: List[int]


def sequence_check(numbers: Iterable[int]) -> SequenceResult:
    """Missing and repeated numbers between the lowest and highest number seen.

    A number missing before the first or after the last one seen cannot be found
    this way; the first and last numbers have to be agreed to something else.
    """
    seen: Dict[int, int] = defaultdict(int)
    for number in numbers:
        seen[number] += 1
    first, last = min(seen), max(seen)
    return SequenceResult(
        first, last, len(seen),
        [n for n in range(first, last + 1) if n not in seen],
        sorted(n for n, count in seen.items() if count > 1))


def runs(numbers: Sequence[int]) -> List[Tuple[int, int]]:
    """Collapse sorted numbers into (first, last) runs: [3, 4, 5, 9] -> [(3, 5), (9, 9)]."""
    out: List[Tuple[int, int]] = []
    for number in numbers:
        if out and number == out[-1][1] + 1:
            out[-1] = (out[-1][0], number)
        else:
            out.append((number, number))
    return out
