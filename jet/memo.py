"""Write the findings memo from the test results.

The prose is fixed; every figure in it is read from ``summary.json`` or the
schedules, so the memo cannot drift from the results. Where a sentence relies on
a fact about particular entries, ``_require`` checks that fact first.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import List

from .ledger import parse_money, pounds, read_csv, write_text

PREPARED_BY = "Daniel Hill"
PREPARED_ON = "30 December 2026"
FILE_NAME = "JE-01-journal-entry-testing.md"


def _require(condition: bool, what: str) -> None:
    if not condition:
        raise ValueError(f"the memo text assumes {what}; the results no longer show that")


def _when(text: str) -> str:
    moment = datetime.strptime(text, "%Y-%m-%d %H:%M")
    return f"{moment:%a} {moment.day} {moment:%b}, {moment:%H:%M}"


def _amount(text: str) -> str:
    return pounds(parse_money(text))


def _table(header: List[str], rows: List[List[str]], right: tuple = ()) -> str:
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join("---:" if i in right else "---" for i in range(len(header))) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def _list(items: List[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def render(output: Path, data: Path) -> str:
    output, data = Path(output), Path(data)
    s = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    names = {row["account_code"]: row["account_name"] for row in read_csv(data / "chart_of_accounts.csv")}
    roles = {row["user_id"]: row["role"].lower() for row in read_csv(data / "users.csv")}

    def accounts(text: str) -> str:
        return re.sub(r"\d{4}", lambda m: names[m.group()], text).replace(" / ", ", ").replace("+", " and ")

    c, dup, rnd, wk, seq, ben = (s["completeness"], s["duplicates"], s["round_sums"], s["weekend"],
                                 s["sequence"], s["benford"])
    src = s["sources"]
    other = sum(src[k]["journals"] for k in ("PAY", "BNK", "SYS"))
    _require(c["total_debits"] == c["total_credits"] and not c["unbalanced_journals"]
             and not c["trial_balance_differences"] and not c["journals_posted_outside_period"]
             and not c["lines_on_unknown_accounts"], "a clean completeness check")

    # Round sums ---------------------------------------------------------------
    one_offs = [r for r in read_csv(output / "JE-01.2_round_sums.csv") if r["triage"] == "manual one-off"]
    vague = [r for r in one_offs if len(r["description"].split()) <= 4]
    explained = [r for r in one_offs if r not in vague]
    to_sales = [r for r in one_offs if "Cr 4000" in r["accounts"]]
    _require(len(to_sales) == rnd["manual_one_off_crediting_sales"] == 2
             and [r["entered_at"][:10] for r in to_sales] == ["2025-12-28", "2025-12-30"]
             and all(r["user_id"] == "FD01" for r in to_sales),
             "two round-sum credits to sales entered by FD01 on 28 and 30 December")
    _require(s["manual_journals_crediting_sales"] == 2, "no other manual journal crediting sales")
    _require(s["duplicates"]["invoice_pairs_keyed_by_different_users"],
             "each duplicate invoice pair to be keyed by two different users")
    round_table = _table(
        ["Journal", "Entered", "User", "Accounts", "Amount", "Description"],
        [[r["journal_id"], _when(r["entered_at"]), r["user_id"], accounts(r["accounts"]),
          _amount(r["amount"]), r["description"]] for r in one_offs], right=(4,))

    # Weekend ------------------------------------------------------------------
    keyed = [r for r in read_csv(output / "JE-01.3_weekend_holiday.csv") if r["triage"] == "keyed by a user"]
    close = [r for r in keyed if r["entered_at"].startswith("2025-02-01") and r["user_id"] == "FC01"]
    _require(len(close) == 3 and all("Jan 2025" in r["description"] for r in close),
             "three January month-end journals keyed by FC01 on Saturday 1 February")
    remaining = [r for r in keyed if r not in close]
    late = [r for r in remaining if r["entered_at"][11:] >= "19:00" or r["entered_at"][11:] < "06:00"]
    holiday = [r for r in remaining if r["reason"].startswith("Bank holiday")]

    # More than one test ---------------------------------------------------------
    multiple = read_csv(output / "JE-01.6_multiple_tests.csv")
    _require(all(r["user_id"] == "FD01" for r in multiple), "every multi-test journal to be FD01's")
    multiple_table = _table(
        ["Journal", "Entered", "Accounts", "Amount", "Description", "Tests"],
        [[r["journal_id"], _when(r["entered_at"]), accounts(r["accounts"]), _amount(r["amount"]),
          r["description"], r["tests"]] for r in multiple], right=(3,))

    # Benford --------------------------------------------------------------------
    core, everything, sales = (ben["excluding_recurring_first_two"], ben["all_invoices_first_two"],
                               ben["sales_invoices_first_two"])
    _require(len(ben["flagged_buckets"]) == 1, "one flagged digit group once recurring charges are removed")
    bucket = ben["flagged_buckets"][0]
    limit = ben["just_under_limit"]
    top = sorted(limit["top_three_suppliers"], key=lambda t: t["supplier"])
    each = {t["invoices_under"] for t in top}
    per_supplier = (f"{each.pop()} each" if len(each) == 1
                    else _list([str(t["invoices_under"]) for t in top]) + " respectively")
    _require(len(limit["top_three_by_user"]) == 1, "one user keying the three suppliers' invoices under the limit")
    clerk = next(iter(limit["top_three_by_user"]))
    explained_digits = [str(d) for d in everything["flagged_digits"] if d not in core["flagged_digits"]]

    j, inv = seq["journal"], seq["sales_invoice"]
    fd_all, fd_manual = s["all_journals_by_user"]["FD01"], s["manual_journals_by_user"]["FD01"]
    fd_follow = s["manual_journals_for_follow_up_by_user"]["FD01"]
    _require(fd_all == fd_manual, "FD01 to have posted manual journals only")
    document_journals = sum(src[k]["journals"] for k in ("SI", "CR", "PI", "PP"))

    results_table = _table(
        ["Schedule", "Test", "Rule", "Flagged", "For follow-up"],
        [
            ["JE-01.1a", "Duplicates, exact", "Same source, counterparty, reference and amount",
             f"{dup['exact_groups']} pairs", f"{dup['exact_groups']} pairs"],
            ["JE-01.1b", "Duplicates, near",
             f"Same supplier and amount, different reference, entered within {dup['near_window_days']} days",
             f"{dup['near_pairs']} pairs", f"{dup['near_pairs']} pairs"],
            ["JE-01.2", "Round sums", "Any line an exact multiple of £1,000",
             f"{rnd['flagged']} journals", f"{rnd['by_triage']['manual one-off']} journals"],
            ["JE-01.3", "Weekend and bank-holiday entries",
             "Entry timestamp on a Saturday, Sunday or England and Wales bank holiday",
             f"{wk['flagged']} journals", f"{wk['by_triage']['keyed by a user']} journals"],
            ["JE-01.4", "Sequence gaps", "Numbers absent between the first and last seen",
             f"{len(j['missing'])} journal numbers, {len(inv['missing'])} sales invoice numbers",
             f"{len(j['unexplained'])} and {len(inv['unexplained'])}"],
            ["JE-01.5a-c", "Benford's law", "First two digits of purchase invoice values; Bonferroni-corrected z per digit group",
             f"{len(core['flagged_digits'])} digit group of 90", f"{limit['invoices_under']} invoices"],
            ["JE-01.6", "More than one test", "On two or more follow-up lists above",
             f"{len(multiple)} journals", f"{len(multiple)} journals"],
        ])

    return f"""# JE-01 Journal entry testing

| | |
|---|---|
| **Client** | {s['entity']} (a made-up company; every figure is synthetic) |
| **Period** | Year ended 31 December 2025 |
| **Subject** | Testing of journal entries for indicators of error or management override |
| **Prepared by** | {PREPARED_BY}, {PREPARED_ON} |
| **Reviewed by** | Not reviewed. This is a self-set exercise, not an audit engagement. |
| **Schedules** | JE-01.1a to JE-01.6, in [`output/`](../output) |

## 1. Objective

To identify journal entries with characteristics associated with error or with management
override of controls, and to select them for follow-up. ISA (UK) 240 requires journal entries
to be tested on every audit, because management can override controls however well those
controls are designed.

## 2. Population and completeness

The population is the full journal listing for the year as extracted from the ledger:
**{c['journals']:,} journals, {c['lines']:,} lines** ({src['SI']['journals']:,} sales invoices,
{src['CR']['journals']:,} customer receipts, {src['PI']['journals']:,} purchase invoices,
{src['PP']['journals']:,} supplier payments, {src['MAN']['journals']} manual journals and {other}
payroll, bank and scheduled journals).

Before testing, the listing was agreed to the client's trial balance:

- total debits {pounds(c['total_debits'])} equal total credits, and each of the {c['journals']:,} journals balances;
- the net movement on all {c['accounts_in_trial_balance']} accounts agrees to the trial balance, with no differences;
- no line is posted to an account outside the chart of accounts, and no journal is dated outside the period.

The listing is therefore complete as to what is in the ledger. Agreeing it to the trial balance
cannot show a journal that was deleted from both, which is what test 4 addresses.

## 3. Work performed and results

All tests were run over the whole population, not a sample. The rules, and the rules for
setting an item aside, were fixed before the results were seen.

{results_table}

Items were set aside as follows. Round sums: series where the same source, accounts and amount
recur in six or more months ({rnd['by_triage']['recurring series']} journals: rent and a standing order), and other
entries from non-manual sources ({rnd['by_triage']['non-manual source']}: transfers between the client's own bank
accounts and a quarterly retainer invoice). Weekend entries: those made by scheduled jobs and the
bank feed ({wk['by_triage']['scheduled or system']}). Sequence gaps: numbers recorded in the client's void log
({len(j['explained_by_void_log'])} journals, {len(inv['explained_by_void_log'])} sales invoice).

## 4. Findings

### F1. Round-sum manual journals with little or no explanation (JE-01.2)

{len(one_offs)} manual journals are one-off entries of an exact multiple of £1,000, {pounds(rnd['manual_one_off_value'])} in total.

{round_table}

{len(explained)} of them ({_list([r['journal_id'] for r in explained])}) carry a specific description and name
their basis. The other {len(vague)} are described in four words or fewer. {rnd['manual_one_off_by_user']['FD01']} of the {len(one_offs)} were posted by FD01, the {roles['FD01']}, who
posted {fd_all} journals in the year, all of them manual; {fd_follow} of those {fd_all} are on a follow-up list in this paper.

The two that matter most are {to_sales[0]['journal_id']} and {to_sales[1]['journal_id']}: debit trade debtors, credit sales,
{pounds(rnd['manual_one_off_crediting_sales_value'])} in total, entered by FD01 on 28 and 30 December. No other manual journal in the year
credits sales. ISA (UK) 240 presumes a risk of fraud in revenue recognition, and these are
manual credits to revenue in the last four days of the year.

*Follow-up:* obtain the supporting documentation and the business reason for each of the {len(vague)};
for the two revenue entries, the underlying contract or delivery evidence and the cash received
after the year end; ask who authorised journals posted by the {roles['FD01']}.

### F2. Purchase invoices clustered just under the authorisation limit (JE-01.5a-c)

The first-two-digits test was run on the gross value of {ben['invoices']:,} purchase invoices. Across all
of them, {len(everything['flagged_digits'])} digit groups exceed the corrected threshold (z > {everything['z_threshold']}). {len(explained_digits)} of these
({_list(explained_digits)}) are fixed monthly charges, and no longer stand out once the {ben['recurring_series']} recurring
series ({ben['recurring_series_invoices_removed']} invoices: rent and subscriptions) are removed. One remains:

- invoices beginning **{bucket['digits']}**: {bucket['observed']} observed against {bucket['expected']} expected (z = {bucket['z']}).

![First two digits of purchase invoice values against Benford's law](../output/benford_first_two_digits.svg)

The summary measures alone would not have raised this. The mean absolute deviation is {core['mad']:.5f},
in Nigrini's "{core['conformity']}" band, against {core['mad_expected_from_noise']:.5f} expected from sampling
noise alone at this population size; the sales invoices, tested the same way, show no flagged
digit group (MAD {sales['mad']:.5f}). It was the test of each digit group that pointed to an amount.

The client's policy requires a second approval for purchase invoices of {pounds(limit['limit'])[:-3]} or more. Profiling
the invoices either side of that limit (JE-01.5c):

- {limit['invoices_under']} invoices fall within 5% below the limit, against {limit['invoices_over']} within 5% above it;
- {limit['top_three_share']} of the {limit['invoices_under']} come from three suppliers ({_list([t['supplier'] for t in top])}, {per_supplier}), worth
  {pounds(limit['top_three_value'])}; those three raised {sum(t['invoices_in_year'] for t in top)} invoices in the whole year;
- all {limit['top_three_share']} were keyed by one user, {clerk}, a {roles[clerk]}.

This pattern is consistent with invoices or orders being kept under the limit to avoid the
second approval. It does not show that they were.

*Follow-up:* inspect a sample of the {limit['top_three_share']} invoices with purchase orders and evidence that the
goods or services were received; check whether consecutive invoices relate to one order; confirm
the three suppliers' details against the supplier master file change log and employee records.

### F3. Duplicate purchase invoices and payments (JE-01.1a, JE-01.1b)

- **Exact:** {dup['exact_groups_by_source']['PI']} purchase invoices are recorded twice with the same supplier, reference and
  amount ({pounds(dup['exact_duplicate_invoice_value'])}). All {dup['exact_groups_by_source']['PP']} were also paid twice ({pounds(dup['exact_duplicate_payment_value'])}).
- **Near:** {dup['near_pairs_by_source']['PI']} further pairs of invoices have the same supplier and amount, different references,
  and entry dates within {dup['near_window_days']} days ({pounds(dup['near_invoice_value'])}); the matching payments appear as
  {dup['near_pairs_by_source']['PP']} pairs. In {dup['near_invoice_pairs_same_ref_once_normalised']} of the {dup['near_pairs_by_source']['PI']}, the references are identical once punctuation, leading zeros and
  the letter O for zero are ignored ({pounds(dup['near_invoice_same_ref_value'])}): these are probable re-keyings of one invoice.
  The other {dup['near_pairs_by_source']['PI'] - dup['near_invoice_pairs_same_ref_once_normalised']} may be genuine repeat orders and need the invoices themselves.

In every pair the second invoice was keyed by a different purchase ledger clerk from the first.

*Follow-up:* inspect both invoices in each pair; for confirmed duplicates, check for a credit note
or refund after the year end and propose an adjustment for any that remain; ask why the ledger
accepts a supplier reference that is already in use.

### F4. Unexplained gaps in journal and sales invoice numbers (JE-01.4)

Journal numbers run from {j['first']} to {j['last']}. {len(j['missing'])} numbers are absent; {len(j['explained_by_void_log'])} are in the void log,
leaving {len(j['unexplained'])} unexplained: {_list(j['unexplained_runs'])}. Sales invoice numbers run from
{inv['first']} to {inv['last']}. {len(inv['missing'])} are absent; {len(inv['explained_by_void_log'])} is in the void log, leaving {len(inv['unexplained'])} unexplained:
{_list(inv['unexplained_runs'])}. No number is used twice.

A missing journal number may be a journal deleted after posting. A missing sales invoice number
bears on the completeness of revenue.

*Follow-up:* obtain the system's audit trail of deleted and voided documents for these numbers;
ask whether a user can delete a posted journal, and who has that right.

### F5. Journals keyed on weekends and bank holidays (JE-01.3)

{wk['by_triage']['keyed by a user']} journals were keyed by a user on a non-working day ({pounds(wk['keyed_value'])}). {len(close)} are the January
month-end accruals and prepayment release, keyed by FC01 on Saturday 1 February with full
descriptions, and look routine. Of the other {len(remaining)}, {len(late)} were entered between 19:00 and 06:00, {len(holiday)} on
a bank holiday, and {sum(1 for r in remaining if r['user_id'] == 'FD01')} by FD01 (the groups overlap). The test uses the entry
timestamp, not the posting date, because month-end journals are routinely dated to a month end
that falls on a weekend.

*Follow-up:* ask for the reason for each of the {len(remaining)}, and review remote-access logs for those dates.

### F6. Journals on more than one follow-up list (JE-01.6)

{multiple_table}

All {len(multiple)} were posted by FD01 ({pounds(s['multiple_tests']['value'])}). These are the first entries to take to the client.

## 5. Conclusion

The tests produced the follow-up items above. None is shown to be a misstatement or a fraud by
this work: data analysis selects entries, and only the evidence behind each entry can clear it
or confirm it. Journal entry testing is not complete until F1 to F5 are followed up. The
priorities are the two year-end credits to sales (F1), which bear directly on revenue, and the
invoices under the authorisation limit (F2), because of their value.

## 6. Limitations

- Each rule finds only what it defines. A round sum that is not a multiple of £1,000, an entry
  keyed late on a working day, or a duplicate re-entered after {dup['near_window_days']} days would pass these tests.
- Benford's law describes populations, not entries. It suits invoice values that span several
  orders of magnitude; it would not suit payroll or a population with a fixed price list.
- Sequence checks cannot see a number missing before the first or after the last one present.
- Not performed here, and part of a full programme: entries to seldom-used accounts, entries
  dated or entered after the period end, journals with a blank description, and a review of
  who holds the right to post and delete journals.
"""


def write(data: Path, output: Path, folder: Path) -> List[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE_NAME
    write_text(path, render(output, data))
    return [path]
