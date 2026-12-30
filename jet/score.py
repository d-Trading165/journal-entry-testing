"""Mark the tests against the answer key.

This is the only module that reads ``seeded_anomalies.csv``. It runs after the
tests, on the schedules they wrote, and changes nothing they produced.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import List, Set

from . import generate, run
from .ledger import read_csv, write_text


def _ids(rows: List[dict], **where: str) -> Set[str]:
    return {row["journal_id"] for row in rows if all(row[k] == v for k, v in where.items())}


def control() -> dict:
    """Run the same tests over the same business with nothing planted.

    Whatever is flagged here is flagged for ordinary reasons, so these counts are
    the false-positive floor of each test on this ledger.
    """
    with tempfile.TemporaryDirectory() as folder:
        data, output = Path(folder) / "data", Path(folder) / "output"
        generate.write(generate.build(with_anomalies=False), data)
        summary = run.run(data, output)
    benford = summary["benford"]
    return {
        "journals": summary["completeness"]["journals"],
        "exact_duplicate_groups": summary["duplicates"]["exact_groups"],
        "near_duplicate_pairs": summary["duplicates"]["near_pairs"],
        "round_sum_manual_one_offs": summary["round_sums"]["by_triage"].get("manual one-off", 0),
        "weekend_entries_keyed_by_a_user": summary["weekend"]["by_triage"].get("keyed by a user", 0),
        "unexplained_journal_gaps": len(summary["sequence"]["journal"]["unexplained"]),
        "unexplained_sales_invoice_gaps": len(summary["sequence"]["sales_invoice"]["unexplained"]),
        "benford_flagged_digits_all_invoices": benford["all_invoices_first_two"]["flagged_digits"],
        "benford_flagged_digits_excluding_recurring": benford["excluding_recurring_first_two"]["flagged_digits"],
        "benford_mad_excluding_recurring": benford["excluding_recurring_first_two"]["mad"],
        "benford_conformity_excluding_recurring": benford["excluding_recurring_first_two"]["conformity"],
        "invoices_just_under_limit": benford["just_under_limit"]["invoices_under"],
        "invoices_just_over_limit": benford["just_under_limit"]["invoices_over"],
    }


def score(data: Path, output: Path) -> dict:
    data, output = Path(data), Path(output)
    key = read_csv(data / "seeded_anomalies.csv")

    def planted(*tests: str) -> List[dict]:
        return [row for row in key if row["test"] in tests]

    exact = read_csv(output / "JE-01.1a_duplicates_exact.csv")
    near = read_csv(output / "JE-01.1b_duplicates_near.csv")
    rounds = read_csv(output / "JE-01.2_round_sums.csv")
    weekend = read_csv(output / "JE-01.3_weekend_holiday.csv")
    gaps = read_csv(output / "JE-01.4_sequence_gaps.csv")
    digits = read_csv(output / "JE-01.5b_benford_flagged_digits.csv")
    under = read_csv(output / "JE-01.5c_invoices_just_under_limit.csv")

    def row(test: str, rule: str, key_rows: List[dict], flagged: Set[str], items: int, unit: str,
            follow_up: Set[str], follow_up_items: int) -> dict:
        ids = {r["journal_id"] for r in key_rows}
        within = {r["journal_id"] for r in key_rows if r["within_rule"] == "Y"}
        return {
            "test": test, "rule": rule,
            "planted": len(ids), "planted_inside_rule": len(within),
            "planted_found": len(ids & flagged),
            "planted_missed": sorted(ids - flagged),
            "items_flagged": items, "unit": unit,
            "items_for_follow_up": follow_up_items,
            "planted_in_follow_up": len(ids & follow_up),
        }

    def groups_with(rows: List[dict], column: str, source: str) -> int:
        return len({r[column] for r in rows if r["source"] == source})

    def groups_hit(rows: List[dict], column: str, source: str, ids: Set[str]) -> int:
        return len({r[column] for r in rows if r["source"] == source and r["journal_id"] in ids})

    results = []
    for label, rule, tests, rows_, column in (
        ("1a Duplicate invoices, exact", "same supplier, reference and amount", ("duplicate_exact",), exact, "group"),
        ("1b Duplicate invoices, near", "same supplier and amount, different reference, within 14 days",
         ("duplicate_near",), near, "pair"),
    ):
        key_rows = planted(*tests)
        flagged = _ids(rows_, source="PI")
        r = row(label, rule, key_rows, flagged, groups_with(rows_, column, "PI"), "pairs", flagged,
                groups_with(rows_, column, "PI"))
        r["items_containing_planted"] = groups_hit(rows_, column, "PI", {k["journal_id"] for k in key_rows})
        results.append(r)

    key_rows = planted("duplicate_payment")
    flagged = _ids(exact, source="PP") | _ids(near, source="PP")
    items = groups_with(exact, "group", "PP") + groups_with(near, "pair", "PP")
    r = row("1c Duplicate payments", "either rule above, applied to supplier payments", key_rows, flagged,
            items, "pairs", flagged, items)
    planted_ids = {k["journal_id"] for k in key_rows}
    r["items_containing_planted"] = (groups_hit(exact, "group", "PP", planted_ids)
                                     + groups_hit(near, "pair", "PP", planted_ids))
    results.append(r)

    key_rows = planted("round_sum")
    one_offs = _ids(rounds, triage="manual one-off")
    r = row("2 Round sums", "a line that is an exact multiple of £1,000", key_rows, _ids(rounds),
            len(rounds), "journals", one_offs, len(one_offs))
    r["items_containing_planted"] = len(_ids(rounds) & {k["journal_id"] for k in key_rows})
    results.append(r)

    key_rows = planted("weekend_holiday")
    keyed = _ids(weekend, triage="keyed by a user")
    r = row("3 Weekend and bank-holiday entries", "entered on a Saturday, Sunday or bank holiday", key_rows,
            _ids(weekend), len(weekend), "journals", keyed, len(keyed))
    r["items_containing_planted"] = len(_ids(weekend) & {k["journal_id"] for k in key_rows})
    results.append(r)

    for label, test, series in (("4a Journal number gaps", "sequence_gap_journal", "Journal number"),
                                ("4b Sales invoice number gaps", "sequence_gap_sales_invoice",
                                 "Sales invoice number")):
        key_rows = planted(test)
        missing = {g["missing_number"] for g in gaps if g["series"] == series}
        unexplained = {g["missing_number"] for g in gaps if g["series"] == series and g["in_void_log"] == "N"}
        r = row(label, "number absent between the first and last seen", key_rows, missing, len(missing),
                "numbers", unexplained, len(unexplained))
        r["items_containing_planted"] = len(missing & {k["journal_id"] for k in key_rows})
        results.append(r)

    key_rows = planted("benford")
    planted_ids = {k["journal_id"] for k in key_rows}
    r = row("5a Benford, flagged first-two digits", "invoices in a digit group flagged after Bonferroni",
            key_rows, _ids(digits), len(digits), "invoices", _ids(digits), len(digits))
    r["items_containing_planted"] = len(_ids(digits) & planted_ids)
    results.append(r)
    r = row("5b Invoices just under the limit", "gross value within 5% below the £5,000 limit", key_rows,
            _ids(under), len(under), "invoices", _ids(under), len(under))
    r["items_containing_planted"] = len(_ids(under) & planted_ids)
    results.append(r)

    notes = {row["journal_id"]: row["note"] for row in key}
    missed = sorted({jid for r in results if not r["test"].startswith("5a") for jid in r["planted_missed"]})
    scorecard = {
        "tests": results,
        "missed": [{"journal_id": jid, "why": notes[jid]} for jid in missed],
        "control_with_nothing_planted": control(),
    }
    write_text(output / "scorecard.json", json.dumps(scorecard, indent=2) + "\n")
    write_text(output / "scorecard.md", markdown(scorecard))
    return scorecard


def markdown(scorecard: dict) -> str:
    """The scorecard as a Markdown table (also pasted into the README)."""
    lines = [
        "| Test | Planted | Found | Flagged in total | Left for follow-up | Of which planted |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in scorecard["tests"]:
        lines.append(f"| {r['test']} | {r['planted']} | {r['planted_found']} | "
                     f"{r['items_flagged']} {r['unit']} | {r['items_for_follow_up']} | "
                     f"{r['planted_in_follow_up']} |")
    lines.append("")
    lines.append("Planted entries the rules did not find:")
    lines.append("")
    for item in scorecard["missed"]:
        lines.append(f"- {item['journal_id']}: {item['why']}")
    return "\n".join(lines) + "\n"
