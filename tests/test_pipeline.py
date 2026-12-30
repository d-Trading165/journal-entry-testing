"""The whole run: the ledger is reproducible, the tests never see the answer key,
and the committed schedules, scorecard and memo are exactly what the code produces."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jet import generate, memo, procedures, run, score
from jet.ledger import load_ledger, read_csv

ROOT = Path(__file__).resolve().parent.parent


class Generator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = generate.build()

    def test_same_seed_same_ledger(self):
        again = generate.build()
        self.assertEqual(generate.ledger_rows(self.ledger), generate.ledger_rows(again))
        self.assertEqual(self.ledger.answer_key, again.answer_key)

    def test_different_seed_different_ledger(self):
        other = generate.build(seed=generate.SEED + 7)
        self.assertNotEqual(generate.ledger_rows(self.ledger)[:50], generate.ledger_rows(other)[:50])

    def test_every_journal_balances(self):
        for event in self.ledger.events:
            self.assertEqual(sum(d for _, d, _ in event.lines), sum(c for _, _, c in event.lines))

    def test_committed_data_is_what_the_generator_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            generate.write(self.ledger, Path(folder))
            for path in sorted(Path(folder).iterdir()):
                self.assertEqual(path.read_bytes(), (ROOT / "data" / path.name).read_bytes(), path.name)

    def test_ledger_carries_no_label_for_planted_entries(self):
        self.assertNotIn("seed", " ".join(generate.LEDGER_COLUMNS))
        planted = {row["journal_id"] for row in self.ledger.answer_key}
        self.assertTrue(planted)
        words = " ".join(e.description.lower() for e in self.ledger.events if e.journal_id in planted)
        for giveaway in ("planted", "seeded", "anomal", "fraud", "duplicate"):
            self.assertNotIn(giveaway, words)

    def test_control_ledger_is_the_same_business_with_nothing_planted(self):
        control = generate.build(with_anomalies=False)
        self.assertEqual(control.answer_key, [])
        self.assertEqual(sum(e.source == "SI" for e in control.events), generate.N_SALES_INVOICES)
        self.assertEqual({e.user for e in control.events} & {"FD01"}, set())
        ordinary = lambda ledger: sorted(  # noqa: E731
            (e.entered_at, e.source, e.gross) for e in ledger.events if e.source in ("SI", "CR", "PAY", "SYS"))
        self.assertEqual(ordinary(control), ordinary(self.ledger))


class AnswerKeyIsolation(unittest.TestCase):
    def test_only_the_generator_and_the_scorer_mention_the_key(self):
        mentions = sorted(path.name for path in (ROOT / "jet").glob("*.py")
                          if "seeded_anomalies" in path.read_text(encoding="utf-8"))
        self.assertEqual(mentions, ["generate.py", "score.py"])

    def test_tests_run_without_the_key_present(self):
        with tempfile.TemporaryDirectory() as folder:
            data, output = Path(folder) / "data", Path(folder) / "output"
            generate.write(generate.build(), data)
            (data / "seeded_anomalies.csv").unlink()
            summary = run.run(data, output)
        self.assertEqual(summary, json.loads((ROOT / "output" / "summary.json").read_text(encoding="utf-8")))


class CommittedResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.output = Path(cls.folder.name) / "output"
        cls.paper = Path(cls.folder.name) / "working-paper"
        cls.summary = run.run(ROOT / "data", cls.output)
        cls.scorecard = score.score(ROOT / "data", cls.output)
        memo.write(ROOT / "data", cls.output, cls.paper)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_schedules_and_scorecard_reproduce_byte_for_byte(self):
        produced = sorted(p.name for p in self.output.iterdir())
        self.assertEqual(produced, sorted(p.name for p in (ROOT / "output").iterdir()))
        for name in produced:
            self.assertEqual((self.output / name).read_bytes(), (ROOT / "output" / name).read_bytes(), name)

    def test_memo_reproduces_byte_for_byte(self):
        self.assertEqual((self.paper / memo.FILE_NAME).read_bytes(),
                         (ROOT / "working-paper" / memo.FILE_NAME).read_bytes())

    def test_readme_shows_the_current_scorecard(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        table = (ROOT / "output" / "scorecard.md").read_text(encoding="utf-8").split("\n\n")[0]
        self.assertIn(table, readme)

    def test_readme_states_the_current_number_of_tests(self):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"# {suite.countTestCases()} tests", readme)

    def test_population_agrees_to_the_trial_balance(self):
        c = self.summary["completeness"]
        self.assertEqual(c["total_debits"], c["total_credits"])
        self.assertEqual(c["accounts_agreed_to_trial_balance"], c["accounts_in_trial_balance"])
        for key in ("unbalanced_journals", "trial_balance_differences", "lines_on_unknown_accounts",
                    "journals_posted_outside_period", "lines_not_debit_xor_credit"):
            self.assertEqual(c[key], [], key)

    def test_every_planted_entry_inside_a_rule_is_found(self):
        for row in self.scorecard["tests"]:
            if row["test"].startswith("5a"):
                continue        # Benford flags digit groups, not every invoice in the cluster
            self.assertEqual(row["planted_found"], row["planted_inside_rule"], row["test"])

    def test_near_misses_are_missed(self):
        key = read_csv(ROOT / "data" / "seeded_anomalies.csv")
        outside = sorted({row["journal_id"] for row in key if row["within_rule"] == "N"})
        self.assertEqual([m["journal_id"] for m in self.scorecard["missed"]], outside)
        self.assertEqual(len(outside), 4)

    def test_benford_flags_only_the_planted_digit_group(self):
        benford = self.summary["benford"]
        self.assertEqual(benford["excluding_recurring_first_two"]["flagged_digits"], [49])
        self.assertEqual(benford["sales_invoices_first_two"]["flagged_digits"], [])
        # Figures quoted in the README.
        self.assertEqual(len(benford["all_invoices_first_two"]["flagged_digits"]), 5)
        in_flagged_group = next(r for r in self.scorecard["tests"] if r["test"].startswith("5a"))
        self.assertEqual((in_flagged_group["planted_found"], in_flagged_group["planted"]), (30, 48))

    def test_control_run_flags_nothing_that_was_planted_for(self):
        control = self.scorecard["control_with_nothing_planted"]
        self.assertEqual(control["exact_duplicate_groups"], 0)
        self.assertEqual(control["unexplained_journal_gaps"], 0)
        self.assertEqual(control["unexplained_sales_invoice_gaps"], 0)
        self.assertEqual(control["benford_flagged_digits_excluding_recurring"], [])
        # ...and still flags the ordinary items a reviewer would have to clear.
        self.assertGreater(control["near_duplicate_pairs"], 0)
        self.assertGreater(control["round_sum_manual_one_offs"], 0)
        self.assertGreater(control["weekend_entries_keyed_by_a_user"], 0)

    def test_voided_numbers_are_not_reported_as_unexplained(self):
        voided = {row["number"] for row in read_csv(ROOT / "data" / "void_log.csv")}
        sequence = self.summary["sequence"]
        for block in (sequence["journal"], sequence["sales_invoice"]):
            self.assertFalse(voided & set(block["unexplained"]))
            self.assertTrue(voided & set(block["explained_by_void_log"]))

    def test_schedule_journals_exist_in_the_ledger(self):
        known = {j.journal_id for j in load_ledger(ROOT / "data" / "general_ledger.csv")}
        for path in sorted((ROOT / "output").glob("JE-01.*.csv")):
            rows = read_csv(path)
            if rows and "journal_id" in rows[0]:
                self.assertTrue({r["journal_id"] for r in rows} <= known, path.name)

    def test_sequence_check_matches_the_ledger_file(self):
        journals = load_ledger(ROOT / "data" / "general_ledger.csv")
        result = procedures.sequence_check(j.number for j in journals)
        self.assertEqual(result.last - result.first + 1, result.present + len(result.missing))


if __name__ == "__main__":
    unittest.main()
