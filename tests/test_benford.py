"""The Benford statistics, checked against values that can be looked up or derived by hand."""
from __future__ import annotations

import math
import random
import unittest
from datetime import date

from jet import benford
from jet.calendar_uk import BANK_HOLIDAYS, is_working_day, non_working_reason


def benford_sample(n, places=2):
    """Amounts in pence whose leading digits follow Benford's law as closely as whole counts allow."""
    low, high = 10 ** (places - 1), 10 ** places
    amounts = []
    for digits in range(low, high):
        amounts += [digits * 1000] * round(n * benford.expected_proportion(digits))
    return amounts


class Digits(unittest.TestCase):
    def test_leading_digits_of_pence(self):
        self.assertEqual(benford.leading_digits(485000, 2), 48)      # £4,850.00
        self.assertEqual(benford.leading_digits(485000, 1), 4)
        self.assertEqual(benford.leading_digits(1099, 2), 10)        # £10.99
        self.assertEqual(benford.leading_digits(-730000, 2), 73)
        self.assertIsNone(benford.leading_digits(7, 2))

    def test_expected_proportions(self):
        self.assertAlmostEqual(benford.expected_proportion(1), 0.30103, places=5)
        self.assertAlmostEqual(benford.expected_proportion(9), 0.04576, places=5)
        self.assertAlmostEqual(sum(benford.expected_proportion(d) for d in range(1, 10)), 1.0)
        self.assertAlmostEqual(sum(benford.expected_proportion(d) for d in range(10, 100)), 1.0)


class ChiSquare(unittest.TestCase):
    def test_p_values_at_published_critical_values(self):
        # Upper 5% and 1% points of chi-square from standard tables.
        for statistic, dof, p in ((3.841, 1, 0.05), (15.507, 8, 0.05), (20.090, 8, 0.01),
                                  (112.022, 89, 0.05), (122.942, 89, 0.01)):
            self.assertAlmostEqual(benford.chi_square_p_value(statistic, dof), p, places=4)

    def test_even_degrees_of_freedom_closed_form(self):
        # For 2k degrees of freedom: Q = exp(-x/2) * sum_{i<k} (x/2)^i / i!
        for x in (0.5, 4.0, 9.0, 30.0):
            closed = math.exp(-x / 2) * sum((x / 2) ** i / math.factorial(i) for i in range(4))
            self.assertAlmostEqual(benford.chi_square_p_value(x, 8), closed, places=12)

    def test_limits(self):
        self.assertEqual(benford.chi_square_p_value(0, 8), 1.0)
        self.assertLess(benford.chi_square_p_value(1000, 8), 1e-100)


class Analyse(unittest.TestCase):
    def test_conforming_sample(self):
        result = benford.analyse(benford_sample(5000), 2)
        self.assertEqual(result.flagged_digits, [])
        self.assertEqual(result.conformity, "close conformity")
        self.assertGreater(result.p_value, 0.99)
        self.assertEqual(result.degrees_of_freedom, 89)

    def test_first_digit_test(self):
        result = benford.analyse(benford_sample(3000, 1), 1)
        self.assertEqual((len(result.rows), result.degrees_of_freedom), (9, 8))
        self.assertEqual(result.conformity, "close conformity")

    def test_planted_spike_is_the_only_flag(self):
        result = benford.analyse(benford_sample(3000) + [485000] * 40, 2)
        self.assertEqual(result.flagged_digits, [48])
        row = next(r for r in result.rows if r.digits == 48)
        self.assertGreater(row.z, 6)
        self.assertEqual(row.observed, round(3000 * benford.expected_proportion(48)) + 40)

    def test_shortfalls_are_not_flagged(self):
        amounts = [a for a in benford_sample(5000) if benford.leading_digits(a, 2) != 10]
        result = benford.analyse(amounts, 2)
        self.assertLess(next(r for r in result.rows if r.digits == 10).z, -10)
        self.assertNotIn(10, result.flagged_digits)

    def test_uniform_digits_do_not_conform(self):
        rng = random.Random(1)
        result = benford.analyse([rng.randint(100000, 999999) for _ in range(5000)], 1)
        self.assertEqual(result.conformity, "nonconformity")
        self.assertLess(result.p_value, 1e-6)

    def test_amounts_under_ten_pounds_are_left_out(self):
        self.assertEqual(benford.analyse([999, 1000, 250000], 2).n, 2)
        with self.assertRaises(ValueError):
            benford.analyse([1, 50, 999], 2)

    def test_threshold_is_bonferroni(self):
        result = benford.analyse(benford_sample(2000), 2)
        self.assertAlmostEqual(result.z_threshold, 3.26, places=2)   # one-sided 0.05 / 90
        self.assertAlmostEqual(benford.analyse(benford_sample(2000, 1), 1).z_threshold, 2.54, places=2)

    def test_noise_only_mad_matches_simulation(self):
        # Draw from Benford's law itself; the average MAD should match the formula for pure noise.
        rng = random.Random(7)
        n, mads = 3000, []
        for _ in range(40):
            sample = [round(10 ** (rng.random() * 4 + 3)) for _ in range(n)]
            mads.append(benford.analyse(sample, 2).mad)
        predicted = benford.analyse(sample, 2).mad_expected_from_noise
        self.assertAlmostEqual(sum(mads) / len(mads), predicted, delta=predicted * 0.05)

    def test_lognormal_amounts_conform(self):
        rng = random.Random(3)
        sample = [round(rng.lognormvariate(math.log(650), 1.25) * 100) for _ in range(20000)]
        self.assertEqual(benford.analyse(sample, 2).flagged_digits, [])


class Calendar(unittest.TestCase):
    def test_bank_holidays_fall_on_weekdays(self):
        for day in BANK_HOLIDAYS:
            self.assertLess(day.weekday(), 5, day)

    def test_eight_bank_holidays_a_year(self):
        for year in (2025, 2026):
            self.assertEqual(sum(1 for day in BANK_HOLIDAYS if day.year == year), 8)

    def test_reasons(self):
        self.assertEqual(non_working_reason(date(2025, 12, 27)), "Saturday")
        self.assertEqual(non_working_reason(date(2025, 12, 28)), "Sunday")
        self.assertEqual(non_working_reason(date(2025, 12, 26)), "Bank holiday: Boxing Day")
        self.assertEqual(non_working_reason(date(2025, 12, 24)), "")
        self.assertTrue(is_working_day(date(2025, 12, 29)))
        self.assertFalse(is_working_day(date(2026, 12, 28)))   # Boxing Day falls on a Saturday in 2026


if __name__ == "__main__":
    unittest.main()
