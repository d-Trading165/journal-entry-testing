"""Run every test over the ledger and write the schedules and a summary."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

from . import benford, chart, procedures
from .generate import ENTITY, FY_END, FY_START
from .ledger import Journal, load_ledger, money, read_csv, write_text

# From the client's purchasing policy: a purchase invoice of £5,000 gross or more
# needs a second approval from the financial controller before it can be paid.
AUTHORISATION_LIMIT = 500_000
LIMIT_BAND = 0.05           # "just under" = within 5% of the limit
RECURRING_SERIES = 6        # same supplier and amount this many times = a fixed recurring charge

BASE_COLUMNS = ["journal_id", "posting_date", "entered_at", "source", "user_id", "accounts",
                "amount", "description", "counterparty", "doc_ref"]


def _base(journal: Journal) -> dict:
    return {
        "journal_id": journal.journal_id, "posting_date": journal.posting_date.isoformat(),
        "entered_at": journal.entered_at.isoformat(sep=" ", timespec="minutes"),
        "source": journal.source, "user_id": journal.user, "accounts": journal.accounts,
        "amount": money(journal.total), "description": journal.description,
        "counterparty": journal.counterparty, "doc_ref": journal.doc_ref,
    }


def _write(path: Path, columns: Sequence[str], rows: Iterable[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _benford_block(result: benford.BenfordResult) -> dict:
    return {
        "n": result.n, "chi_square": round(result.chi_square, 2),
        "degrees_of_freedom": result.degrees_of_freedom, "p_value": float(f"{result.p_value:.3g}"),
        "mad": round(result.mad, 5), "mad_expected_from_noise": round(result.mad_expected_from_noise, 5),
        "conformity": result.conformity, "z_threshold": round(result.z_threshold, 2),
        "flagged_digits": result.flagged_digits,
    }


def _sequence_block(result: procedures.SequenceResult, label, voided: set) -> dict:
    missing = [label(n) for n in result.missing]
    return {
        "first": label(result.first), "last": label(result.last), "present": result.present,
        "missing": missing, "repeated": [label(n) for n in result.repeated],
        "explained_by_void_log": [m for m in missing if m in voided],
        "unexplained": [m for m in missing if m not in voided],
        "unexplained_runs": [
            label(a) if a == b else f"{label(a)} to {label(b)}"
            for a, b in procedures.runs([n for n in result.missing if label(n) not in voided])],
    }


def run(data: Path, output: Path) -> dict:
    data, output = Path(data), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    journals = load_ledger(data / "general_ledger.csv")
    void_log = read_csv(data / "void_log.csv")
    follow_up: Dict[str, List[str]] = defaultdict(list)   # journal id -> tests it needs follow-up under
    by_id = {journal.journal_id: journal for journal in journals}

    # 0. Completeness ---------------------------------------------------------
    completeness = procedures.completeness(
        journals, read_csv(data / "trial_balance.csv"), read_csv(data / "chart_of_accounts.csv"),
        FY_START, FY_END)
    sources = {}
    for source in sorted({j.source for j in journals}):
        chosen = [j for j in journals if j.source == source]
        sources[source] = {"journals": len(chosen), "value": sum(j.total for j in chosen)}
    manual_by_user = Counter(j.user for j in journals if j.source == "MAN")
    all_by_user = Counter(j.user for j in journals)

    # 1. Duplicates -----------------------------------------------------------
    exact = procedures.duplicates_exact(journals)
    rows = []
    for group_no, group in enumerate(sorted(exact, key=lambda g: g[0].entered_at), 1):
        for journal in group:
            rows.append({"group": group_no, **_base(journal),
                         "days_after_first": (journal.entered_at.date() - group[0].entered_at.date()).days})
            follow_up[journal.journal_id].append("duplicate (exact)")
    _write(output / "JE-01.1a_duplicates_exact.csv", ["group"] + BASE_COLUMNS + ["days_after_first"], rows)

    near = procedures.duplicates_near(journals)
    rows = []
    for pair_no, pair in enumerate(near, 1):
        for journal in (pair.first, pair.second):
            rows.append({"pair": pair_no, **_base(journal), "days_apart": pair.days_apart,
                         "same_ref_once_normalised": "Y" if pair.same_ref_once_normalised else "N"})
            follow_up[journal.journal_id].append("duplicate (near)")
    _write(output / "JE-01.1b_duplicates_near.csv",
           ["pair"] + BASE_COLUMNS + ["days_apart", "same_ref_once_normalised"], rows)
    clerks_differ = (all(len({j.user for j in g}) == len(g) for g in exact if g[0].source == "PI")
                     and all(p.first.user != p.second.user for p in near if p.first.source == "PI"))
    duplicates = {
        "invoice_pairs_keyed_by_different_users": clerks_differ,
        "exact_groups": len(exact),
        "exact_groups_by_source": dict(sorted(Counter(g[0].source for g in exact).items())),
        "exact_duplicate_invoice_value": sum(
            j.total for g in exact if g[0].source == "PI" for j in g[1:]),
        "exact_duplicate_payment_value": sum(
            j.total for g in exact if g[0].source == "PP" for j in g[1:]),
        "near_pairs": len(near),
        "near_pairs_by_source": dict(sorted(Counter(p.first.source for p in near).items())),
        "near_invoice_pairs_same_ref_once_normalised": sum(
            1 for p in near if p.first.source == "PI" and p.same_ref_once_normalised),
        "near_invoice_value": sum(p.second.total for p in near if p.first.source == "PI"),
        "near_invoice_same_ref_value": sum(
            p.second.total for p in near if p.first.source == "PI" and p.same_ref_once_normalised),
        "near_window_days": procedures.NEAR_WINDOW_DAYS,
    }

    # 2. Round sums -----------------------------------------------------------
    round_hits = procedures.round_sums(journals)
    _write(output / "JE-01.2_round_sums.csv", BASE_COLUMNS + ["round_amount", "triage"],
           [{**_base(h.journal), "round_amount": money(h.amount), "triage": h.triage} for h in round_hits])
    one_offs = [h for h in round_hits if h.triage == "manual one-off"]
    for hit in one_offs:
        follow_up[hit.journal.journal_id].append("round sum")
    to_sales = [h for h in one_offs if any(line.credit and line.account == "4000" for line in h.journal.lines)]
    round_summary = {
        "unit": procedures.ROUND_UNIT, "flagged": len(round_hits),
        "by_triage": dict(sorted(Counter(h.triage for h in round_hits).items())),
        "manual_one_off_value": sum(h.amount for h in one_offs),
        "manual_one_off_by_user": dict(sorted(Counter(h.journal.user for h in one_offs).items())),
        "manual_one_off_in_last_month": sum(
            1 for h in one_offs if h.journal.posting_date.month == FY_END.month),
        "manual_one_off_crediting_sales": len(to_sales),
        "manual_one_off_crediting_sales_value": sum(h.amount for h in to_sales),
        "manual_one_off_crediting_sales_in_last_month": sum(
            1 for h in to_sales if h.journal.posting_date.month == FY_END.month),
    }

    # 3. Weekend and bank-holiday postings --------------------------------------
    calendar_hits = procedures.weekend_postings(journals)
    _write(output / "JE-01.3_weekend_holiday.csv", BASE_COLUMNS + ["reason", "triage"],
           [{**_base(h.journal), "reason": h.reason, "triage": h.triage} for h in calendar_hits])
    keyed = [h for h in calendar_hits if h.triage == "keyed by a user"]
    for hit in keyed:
        follow_up[hit.journal.journal_id].append("weekend or bank holiday")
    weekend = {
        "flagged": len(calendar_hits),
        "by_triage": dict(sorted(Counter(h.triage for h in calendar_hits).items())),
        "keyed_by_user": dict(sorted(Counter(h.journal.user for h in keyed).items())),
        "keyed_value": sum(h.journal.total for h in keyed),
        "posting_dates_on_non_working_days": procedures.weekend_posting_dates(journals),
    }

    # 4. Sequence gaps ----------------------------------------------------------
    voided = {row["number"] for row in void_log}
    journal_sequence = _sequence_block(
        procedures.sequence_check(j.number for j in journals), lambda n: f"JE-{n:06d}", voided)
    invoice_sequence = _sequence_block(
        procedures.sequence_check(int(j.doc_ref.split("-")[1]) for j in journals if j.source == "SI"),
        lambda n: f"SI-{n:05d}", voided)
    rows = []
    for series, block in (("Journal number", journal_sequence), ("Sales invoice number", invoice_sequence)):
        for number in block["missing"]:
            rows.append({"series": series, "missing_number": number,
                         "in_void_log": "Y" if number in voided else "N"})
    _write(output / "JE-01.4_sequence_gaps.csv", ["series", "missing_number", "in_void_log"], rows)

    # 5. Benford ----------------------------------------------------------------
    invoices = [j for j in journals if j.source == "PI"]
    series_size = Counter((j.counterparty, j.total) for j in invoices)
    recurring = [j for j in invoices if series_size[(j.counterparty, j.total)] >= RECURRING_SERIES]
    non_recurring = [j for j in invoices if series_size[(j.counterparty, j.total)] < RECURRING_SERIES]
    all_two = benford.analyse([j.total for j in invoices], 2)
    core_one = benford.analyse([j.total for j in non_recurring], 1)
    core_two = benford.analyse([j.total for j in non_recurring], 2)
    sales_two = benford.analyse([j.total for j in journals if j.source == "SI"], 2)
    _write(output / "JE-01.5a_benford_first_two_digits.csv",
           ["first_two_digits", "observed", "expected", "z", "flagged",
            "observed_excl_recurring", "expected_excl_recurring", "z_excl_recurring", "flagged_excl_recurring"],
           [{"first_two_digits": a.digits, "observed": a.observed, "expected": f"{a.expected:.1f}",
             "z": f"{a.z:.2f}", "flagged": "Y" if a.flagged else "",
             "observed_excl_recurring": c.observed, "expected_excl_recurring": f"{c.expected:.1f}",
             "z_excl_recurring": f"{c.z:.2f}", "flagged_excl_recurring": "Y" if c.flagged else ""}
            for a, c in zip(all_two.rows, core_two.rows)])

    flagged_buckets = []
    drill = []
    for row in core_two.rows:
        if not row.flagged:
            continue
        members = [j for j in non_recurring if benford.leading_digits(j.total, 2) == row.digits]
        drill.extend(members)
        suppliers = Counter(j.counterparty for j in members).most_common(3)
        flagged_buckets.append({
            "digits": row.digits, "observed": row.observed, "expected": round(row.expected, 1),
            "z": round(row.z, 2), "top_suppliers": [{"supplier": s, "invoices": n} for s, n in suppliers],
            "by_user": dict(sorted(Counter(j.user for j in members).items())),
        })
    drill.sort(key=lambda j: j.entered_at)
    _write(output / "JE-01.5b_benford_flagged_digits.csv", BASE_COLUMNS + ["first_two_digits"],
           [{**_base(j), "first_two_digits": benford.leading_digits(j.total, 2)} for j in drill])
    for journal in drill:
        follow_up[journal.journal_id].append("Benford flagged digits")

    lower = round(AUTHORISATION_LIMIT * (1 - LIMIT_BAND))
    upper = round(AUTHORISATION_LIMIT * (1 + LIMIT_BAND))
    under = sorted((j for j in invoices if lower <= j.total < AUTHORISATION_LIMIT), key=lambda j: j.entered_at)
    over = [j for j in invoices if AUTHORISATION_LIMIT <= j.total < upper]
    _write(output / "JE-01.5c_invoices_just_under_limit.csv", BASE_COLUMNS, [_base(j) for j in under])
    under_suppliers = Counter(j.counterparty for j in under)
    top_three = under_suppliers.most_common(3)
    supplier_totals = Counter(j.counterparty for j in invoices)
    benford_summary = {
        "population": "purchase invoices, gross value of each invoice",
        "invoices": len(invoices),
        "recurring_series_invoices_removed": len(recurring),
        "recurring_series": len({(j.counterparty, j.total) for j in recurring}),
        "all_invoices_first_two": _benford_block(all_two),
        "excluding_recurring_first_digit": _benford_block(core_one),
        "excluding_recurring_first_two": _benford_block(core_two),
        "sales_invoices_first_two": _benford_block(sales_two),
        "flagged_buckets": flagged_buckets,
        "just_under_limit": {
            "limit": AUTHORISATION_LIMIT, "band_from": lower, "band_to": upper,
            "invoices_under": len(under), "invoices_over": len(over),
            "value_under": sum(j.total for j in under),
            "top_three_suppliers": [
                {"supplier": s, "invoices_under": n, "invoices_in_year": supplier_totals[s]}
                for s, n in top_three],
            "top_three_share": sum(n for _, n in top_three),
            "by_user": dict(sorted(Counter(j.user for j in under).items())),
            "top_three_by_user": dict(sorted(Counter(
                j.user for j in under if j.counterparty in dict(top_three)).items())),
            "top_three_value": sum(j.total for j in under if j.counterparty in dict(top_three)),
        },
    }

    # Journals needing follow-up under more than one test -------------------------
    multiple = sorted((jid for jid, tests in follow_up.items() if len(set(tests)) > 1),
                      key=lambda jid: by_id[jid].entered_at)
    _write(output / "JE-01.6_multiple_tests.csv", BASE_COLUMNS + ["tests"],
           [{**_base(by_id[jid]), "tests": "; ".join(sorted(set(follow_up[jid])))} for jid in multiple])

    summary = {
        "entity": ENTITY, "period_start": FY_START.isoformat(), "period_end": FY_END.isoformat(),
        "completeness": completeness, "sources": sources,
        "manual_journals_by_user": dict(sorted(manual_by_user.items())),
        "manual_journals_crediting_sales": sum(
            1 for j in journals if j.source == "MAN"
            and any(line.credit and line.account == "4000" for line in j.lines)),
        "manual_journals_for_follow_up_by_user": dict(sorted(Counter(
            by_id[jid].user for jid in follow_up if by_id[jid].source == "MAN").items())),
        "all_journals_by_user": dict(sorted(all_by_user.items())),
        "duplicates": duplicates, "round_sums": round_summary, "weekend": weekend,
        "sequence": {"journal": journal_sequence, "sales_invoice": invoice_sequence,
                     "void_log_entries": len(void_log)},
        "benford": benford_summary,
        "multiple_tests": {
            "journals": len(multiple),
            "by_user": dict(sorted(Counter(by_id[jid].user for jid in multiple).items())),
            "value": sum(by_id[jid].total for jid in multiple),
        },
    }
    write_text(output / "summary.json", json.dumps(summary, indent=2) + "\n")
    chart.write(output)
    return summary
