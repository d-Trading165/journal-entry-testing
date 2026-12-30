"""Benford's law tests on leading digits, with the statistics written out in full.

Three measures are reported, because each has a known weakness on its own:

* chi-square: sensitive, and rejects almost any real data set once N is large;
* mean absolute deviation (MAD) with Nigrini's conformity bands: the usual
  measure in audit practice, but the bands take no account of sample size, so
  the MAD that sampling noise alone would give is reported beside it;
* a z-statistic per digit, with a Bonferroni threshold, to say *which* digits
  are over-represented. That is what leads to entries an auditor can look at.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist
from typing import Dict, Iterable, List, Optional

MINIMUM_PENCE = 1000   # amounts under £10.00 are left out, as is usual for a first-two-digits test

# Nigrini, Benford's Law (Wiley, 2012): upper bounds of the MAD conformity bands.
MAD_BANDS = {
    1: [(0.006, "close conformity"), (0.012, "acceptable conformity"),
        (0.015, "marginally acceptable conformity")],
    2: [(0.0012, "close conformity"), (0.0018, "acceptable conformity"),
        (0.0022, "marginally acceptable conformity")],
}


def leading_digits(pence: int, places: int) -> Optional[int]:
    """First ``places`` significant digits of an amount held in pence."""
    digits = str(abs(pence)).lstrip("0")
    return int(digits[:places]) if len(digits) >= places else None


def expected_proportion(digits: int) -> float:
    return math.log10(1 + 1 / digits)


def _gamma_q(a: float, x: float) -> float:
    """Regularised upper incomplete gamma function Q(a, x)."""
    if x <= 0:
        return 1.0
    log_prefactor = -x + a * math.log(x) - math.lgamma(a)
    if x < a + 1:                                   # series for P, then Q = 1 - P
        term = total = 1 / a
        n = a
        while abs(term) > abs(total) * 1e-15:
            n += 1
            term *= x / n
            total += term
        return 1 - total * math.exp(log_prefactor)
    tiny = 1e-300                                   # continued fraction (modified Lentz)
    b = x + 1 - a
    c = 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 10000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return h * math.exp(log_prefactor)


def chi_square_p_value(statistic: float, degrees_of_freedom: int) -> float:
    return _gamma_q(degrees_of_freedom / 2, statistic / 2)


@dataclass
class DigitRow:
    digits: int
    observed: int
    expected: float
    observed_proportion: float
    expected_proportion: float
    z: float
    flagged: bool


@dataclass
class BenfordResult:
    places: int
    n: int
    chi_square: float
    degrees_of_freedom: int
    p_value: float
    mad: float
    mad_expected_from_noise: float
    conformity: str
    z_threshold: float
    rows: List[DigitRow]

    @property
    def flagged_digits(self) -> List[int]:
        return [row.digits for row in self.rows if row.flagged]


def analyse(amounts_pence: Iterable[int], places: int = 2, alpha: float = 0.05) -> BenfordResult:
    """Compare the leading digits of ``amounts_pence`` with Benford's law.

    A digit is flagged when it is *over*-represented with a one-sided p-value
    below alpha / (number of digit groups): a Bonferroni correction, so that
    testing 90 groups at once does not produce four or five flags by chance.
    """
    low, high = 10 ** (places - 1), 10 ** places
    counts: Dict[int, int] = {d: 0 for d in range(low, high)}
    for pence in amounts_pence:
        if abs(pence) >= MINIMUM_PENCE:
            counts[leading_digits(pence, places)] += 1
    n = sum(counts.values())
    if n == 0:
        raise ValueError("no amounts of £10 or more to test")
    z_threshold = NormalDist().inv_cdf(1 - alpha / len(counts))
    rows, chi_square, absolute_deviation, noise = [], 0.0, 0.0, 0.0
    for digits, observed in counts.items():
        p = expected_proportion(digits)
        expected = n * p
        observed_p = observed / n
        chi_square += (observed - expected) ** 2 / expected
        absolute_deviation += abs(observed_p - p)
        standard_error = math.sqrt(p * (1 - p) / n)
        noise += standard_error * math.sqrt(2 / math.pi)
        gap = abs(observed_p - p)
        correction = 1 / (2 * n)
        z = (gap - correction if gap > correction else gap) / standard_error
        z = math.copysign(z, observed_p - p)
        rows.append(DigitRow(digits, observed, expected, observed_p, p, z, z > z_threshold))
    mad = absolute_deviation / len(counts)
    conformity = "nonconformity"
    for upper, label in MAD_BANDS.get(places, []):
        if mad <= upper:
            conformity = label
            break
    dof = len(counts) - 1
    return BenfordResult(places, n, chi_square, dof, chi_square_p_value(chi_square, dof), mad,
                         noise / len(counts), conformity, z_threshold, rows)
