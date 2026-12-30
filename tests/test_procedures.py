"""Each test on small hand-built ledgers where the right answer is known by inspection."""
from __future__ import annotations

import unittest
from datetime import date, datetime

from jet import procedures
from jet.ledger import Journal, Line, load_ledger, money, parse_money, pounds

_counter = [0]


def journal(entered="2025-03-11 10:00", amount=12345, source="MAN", user="FC01", debit="6100",
            credit="2150", counterparty="", doc_ref="", description="Test", posting=None, number=None):
    _counter[0] += 1
    entered_at = datetime.strptime(entered, "%Y-%m-%d %H:%M")
    return Journal(
        f"JE-{number or _counter[0]:06d}", date.fromisoformat(posting) if posting else entered_at.date(),
        entered_at, source, user, description, counterparty, doc_ref,
        [Line(1, debit, "", amount, 0), Line(2, credit, "", 0, amount)])


class Money(unittest.TestCase):
    def test_parse_is_exact(self):
        self.assertEqual(parse_money("1234.56"), 123456)
        self.assertEqual(parse_money("0.07"), 7)
        self.assertEqual(parse_money("19.9"), 1990)
        self.assertEqual(parse_money("5"), 500)
        self.assertEqual(parse_money("-2.50"), -250)

    def test_round_trip(self):
        for pence in (0, 1, 99, 100, 123456789, -250):
            self.assertEqual(parse_money(money(pence)), pence)

    def test_display(self):
        self.assertEqual(pounds(2835988815), "£28,359,888.15")
        self.assertEqual(pounds(-5), "-£0.05")

    def test_journal_total_and_accounts(self):
        j = journal(amount=500)
        self.assertEqual(j.total, 500)
        self.assertEqual(j.accounts, "Dr 6100 / Cr 2150")


class Completeness(unittest.TestCase):
    chart = [{"account_code": "6100"}, {"account_code": "2150"}]
    start, end = date(2025, 1, 1), date(2025, 12, 31)

    def check(self, journals, tb=None):
        tb = tb if tb is not None else [
            {"account_code": "6100", "debit": money(sum(j.total for j in journals)), "credit": "0.00"},
            {"account_code": "2150", "debit": "0.00", "credit": money(sum(j.total for j in journals))}]
        return procedures.completeness(journals, tb, self.chart, self.start, self.end)

    def test_clean_ledger_agrees(self):
        result = self.check([journal(amount=100), journal(amount=250)])
        self.assertEqual(result["total_debits"], 350)
        self.assertEqual(result["total_debits"], result["total_credits"])
        self.assertEqual(result["trial_balance_differences"], [])
        self.assertEqual(result["accounts_agreed_to_trial_balance"], 2)

    def test_unbalanced_journal_is_reported(self):
        bad = journal(amount=100)
        bad.lines[1] = Line(2, "2150", "", 0, 90)
        self.assertEqual(self.check([bad])["unbalanced_journals"], [bad.journal_id])

    def test_trial_balance_difference_is_reported(self):
        tb = [{"account_code": "6100", "debit": "1.00", "credit": "0.00"},
              {"account_code": "2150", "debit": "0.00", "credit": "0.99"}]
        differences = self.check([journal(amount=100)], tb)["trial_balance_differences"]
        self.assertEqual(differences, [{"account_code": "2150", "trial_balance": -99, "ledger": -100}])

    def test_account_missing_from_trial_balance_is_a_difference(self):
        tb = [{"account_code": "6100", "debit": "1.00", "credit": "0.00"}]
        differences = self.check([journal(amount=100)], tb)["trial_balance_differences"]
        self.assertEqual(differences, [{"account_code": "2150", "trial_balance": 0, "ledger": -100}])

    def test_unknown_account_and_out_of_period(self):
        stray = journal(debit="9000", posting="2026-01-02")
        result = self.check([stray], tb=[])
        self.assertEqual(result["lines_on_unknown_accounts"], [f"{stray.journal_id}:1"])
        self.assertEqual(result["journals_posted_outside_period"], [stray.journal_id])

    def test_line_with_both_or_neither_side(self):
        odd = journal()
        odd.lines.append(Line(3, "6100", "", 0, 0))
        self.assertEqual(self.check([odd])["lines_not_debit_xor_credit"], [f"{odd.journal_id}:3"])


class Duplicates(unittest.TestCase):
    def invoice(self, ref, entered="2025-03-11 10:00", amount=120000, supplier="SUP-001", source="PI"):
        return journal(entered, amount, source, counterparty=supplier, doc_ref=ref)

    def test_exact_needs_all_four_to_match(self):
        a, b = self.invoice("INV-1"), self.invoice("INV-1", "2025-06-01 09:00")
        others = [self.invoice("INV-1", amount=120001), self.invoice("INV-1", supplier="SUP-002"),
                  self.invoice("INV-2"), self.invoice("INV-1", source="PP")]
        groups = procedures.duplicates_exact([a, b] + others)
        self.assertEqual([[j.journal_id for j in g] for g in groups], [[a.journal_id, b.journal_id]])

    def test_exact_ignores_journals_without_a_reference(self):
        self.assertEqual(procedures.duplicates_exact([journal(), journal()]), [])

    def test_exact_group_of_three(self):
        group = [self.invoice("INV-9", f"2025-03-1{i} 10:00") for i in range(3)]
        self.assertEqual(len(procedures.duplicates_exact(group)[0]), 3)

    def test_near_window_is_inclusive_of_day_14_only(self):
        first = self.invoice("INV-1", "2025-03-03 10:00")
        day_14 = self.invoice("INV-2", "2025-03-17 10:00")
        day_15 = self.invoice("INV-3", "2025-03-18 10:00", amount=99900)
        first_b = self.invoice("INV-4", "2025-03-03 10:00", amount=99900)
        pairs = procedures.duplicates_near([first, day_14, day_15, first_b])
        self.assertEqual([(p.first.doc_ref, p.second.doc_ref, p.days_apart) for p in pairs],
                         [("INV-1", "INV-2", 14)])

    def test_near_leaves_exact_duplicates_to_the_exact_test(self):
        self.assertEqual(procedures.duplicates_near([self.invoice("INV-1"), self.invoice("INV-1")]), [])

    def test_near_does_not_cross_suppliers_or_sources(self):
        journals = [self.invoice("INV-1"), self.invoice("INV-2", supplier="SUP-002"),
                    self.invoice("INV-3", source="PP"), self.invoice("INV-4", source="SI")]
        self.assertEqual(procedures.duplicates_near(journals), [])

    def test_normalised_reference(self):
        same = ["INV-28520", "inv-28520", "INV28520", "INV-2852O", "INV-0028520", "INV 28520"]
        self.assertEqual({procedures.normalise_ref(r) for r in same}, {"INV28520"})
        self.assertNotEqual(procedures.normalise_ref("INV-28520A"), procedures.normalise_ref("INV-28520"))
        self.assertNotEqual(procedures.normalise_ref("INV-28520"), procedures.normalise_ref("INV-28521"))
        self.assertEqual(procedures.normalise_ref("INV-1005"), "INV1005")   # inner zeros are kept

    def test_near_marks_rekeyed_references(self):
        pairs = procedures.duplicates_near([self.invoice("INV-28520"), self.invoice("INV-2852O"),
                                            self.invoice("A-1", amount=5000), self.invoice("A-7", amount=5000)])
        self.assertEqual(sorted(p.same_ref_once_normalised for p in pairs), [False, True])


class RoundSums(unittest.TestCase):
    def test_only_exact_multiples_of_the_unit(self):
        flagged = journal(amount=500000)
        others = [journal(amount=750000), journal(amount=99999), journal(amount=100001), journal(amount=50000)]
        hits = procedures.round_sums([flagged] + others)
        self.assertEqual([(h.journal.journal_id, h.amount) for h in hits], [(flagged.journal_id, 500000)])

    def test_unit_can_be_changed(self):
        self.assertEqual(len(procedures.round_sums([journal(amount=750000)], unit=50000)), 1)

    def test_a_round_line_inside_a_larger_journal_counts(self):
        j = journal(amount=720000, source="PI")
        j.lines[:] = [Line(1, "6000", "", 600000, 0), Line(2, "2200", "", 120000, 0),
                      Line(3, "2100", "", 0, 720000)]
        self.assertEqual(procedures.round_sums([j])[0].amount, 600000)

    def test_triage(self):
        monthly = [journal(f"2025-{m:02d}-03 10:00", 100000, "BNK", "SYSTEM", "2300", "1200") for m in range(1, 7)]
        five_months = [journal(f"2025-{m:02d}-03 10:00", 200000) for m in range(1, 6)]
        transfer = journal(amount=3000000, source="BNK")
        hits = {h.journal.journal_id: h.triage for h in procedures.round_sums(monthly + five_months + [transfer])}
        self.assertEqual({hits[j.journal_id] for j in monthly}, {"recurring series"})
        self.assertEqual({hits[j.journal_id] for j in five_months}, {"manual one-off"})
        self.assertEqual(hits[transfer.journal_id], "non-manual source")

    def test_recurring_needs_the_same_accounts(self):
        mixed = [journal(f"2025-{m:02d}-03 10:00", 100000, debit=f"6{m}00") for m in range(1, 8)]
        self.assertEqual({h.triage for h in procedures.round_sums(mixed)}, {"manual one-off"})


class WeekendPostings(unittest.TestCase):
    def reasons(self, *entered, user="FC01"):
        return [(h.reason, h.triage) for h in procedures.weekend_postings(journal(e, user=user) for e in entered)]

    def test_weekdays_pass_whatever_the_hour(self):
        self.assertEqual(self.reasons("2025-11-14 23:52", "2025-03-11 03:00"), [])

    def test_saturday_sunday_and_bank_holiday(self):
        self.assertEqual(
            self.reasons("2025-05-17 22:40", "2025-10-12 21:15", "2025-04-18 19:45"),
            [("Bank holiday: Good Friday", "keyed by a user"), ("Saturday", "keyed by a user"),
             ("Sunday", "keyed by a user")])

    def test_system_entries_are_triaged_apart(self):
        self.assertEqual(self.reasons("2025-05-31 00:05", user="SYSTEM"), [("Saturday", "scheduled or system")])

    def test_entry_date_is_used_not_posting_date(self):
        month_end = journal("2025-06-03 10:00", posting="2025-05-31")
        self.assertEqual(procedures.weekend_postings([month_end]), [])
        self.assertEqual(procedures.weekend_posting_dates([month_end]), 1)


class Sequence(unittest.TestCase):
    def test_gaps_and_repeats(self):
        result = procedures.sequence_check([1, 2, 4, 5, 5, 9, 10])
        self.assertEqual((result.first, result.last, result.present), (1, 10, 6))
        self.assertEqual(result.missing, [3, 6, 7, 8])
        self.assertEqual(result.repeated, [5])

    def test_complete_sequence(self):
        result = procedures.sequence_check(range(100, 200))
        self.assertEqual((result.missing, result.repeated), ([], []))

    def test_order_does_not_matter(self):
        self.assertEqual(procedures.sequence_check([5, 1, 3]).missing, [2, 4])

    def test_runs(self):
        self.assertEqual(procedures.runs([3, 4, 5, 9, 11, 12]), [(3, 5), (9, 9), (11, 12)])
        self.assertEqual(procedures.runs([]), [])


class Loading(unittest.TestCase):
    def test_lines_are_grouped_into_journals(self):
        import tempfile
        from pathlib import Path
        text = (
            "journal_id,line_no,posting_date,entered_at,source,user_id,account_code,account_name,debit,credit,"
            "description,counterparty,doc_ref\n"
            "JE-000007,1,2025-01-02,2025-01-02T09:00:00,PI,AP01,5000,Purchases,100.00,0.00,x,SUP-001,INV-1\n"
            "JE-000007,2,2025-01-02,2025-01-02T09:00:00,PI,AP01,2200,VAT,20.00,0.00,x,SUP-001,INV-1\n"
            "JE-000007,3,2025-01-02,2025-01-02T09:00:00,PI,AP01,2100,Creditors,0.00,120.00,x,SUP-001,INV-1\n"
            "JE-000008,1,2025-01-03,2025-01-03T09:00:00,MAN,FC01,6100,Utilities,5.00,0.00,y,,\n"
            "JE-000008,2,2025-01-03,2025-01-03T09:00:00,MAN,FC01,2150,Accruals,0.00,5.00,y,,\n")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gl.csv"
            path.write_text(text, encoding="utf-8")
            first, second = load_ledger(path)
        self.assertEqual((first.number, first.total, len(first.lines)), (7, 12000, 3))
        self.assertEqual(first.accounts, "Dr 5000+2200 / Cr 2100")
        self.assertEqual((second.user, second.total, second.counterparty), ("FC01", 500, ""))


if __name__ == "__main__":
    unittest.main()
