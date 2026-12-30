# journal-entry-testing

[![tests](https://github.com/d-Trading165/journal-entry-testing/actions/workflows/tests.yml/badge.svg)](https://github.com/d-Trading165/journal-entry-testing/actions/workflows/tests.yml)

Five journal-entry tests run over a synthetic general ledger of 11,486 journals
(29,153 lines), with the results written up as an audit working paper.

**Read the memo first: [JE-01 Journal entry testing](working-paper/JE-01-journal-entry-testing.md).**

![First two digits of purchase invoice values against Benford's law](output/benford_first_two_digits.svg)

The company, Tidewater Wholesale Ltd, is made up, and so is every figure. I wrote this to learn
how auditors test journals for error and management override, and to see how well simple rules
hold up when the ledger also contains ordinary entries that look just as odd.

## The tests

| | Test | Rule |
|---|---|---|
| 0 | Completeness | Every journal balances; the listing agrees to the trial balance account by account |
| 1 | Duplicates | Same supplier, reference and amount; or same supplier and amount with a different reference inside 14 days |
| 2 | Round sums | Any line that is an exact multiple of £1,000 |
| 3 | Weekend postings | Entered on a Saturday, Sunday or England and Wales bank holiday |
| 4 | Sequence gaps | Journal numbers and sales invoice numbers missing from their run, less those in the void log |
| 5 | Benford's law | First two digits of purchase invoice values: chi-square, MAD, and a Bonferroni-corrected z per digit group |

A flag is not a finding. Each test also applies a fixed rule for setting ordinary items aside
(rent is a round sum every month; depreciation posts itself on a Sunday), and the memo reports
both numbers: what was flagged, and what was left to follow up.

## How I checked that the tests work

The generator plants entries in the ledger and writes an answer key,
[`data/seeded_anomalies.csv`](data/seeded_anomalies.csv). The tests never read it: a unit test
deletes the file and confirms the results are unchanged. Only the scoring step opens it,
afterwards.

| Test | Planted | Found | Flagged in total | Left for follow-up | Of which planted |
|---|---:|---:|---:|---:|---:|
| 1a Duplicate invoices, exact | 6 | 6 | 6 pairs | 6 | 6 |
| 1b Duplicate invoices, near | 5 | 4 | 9 pairs | 9 | 4 |
| 1c Duplicate payments | 11 | 10 | 15 pairs | 15 | 10 |
| 2 Round sums | 9 | 8 | 44 journals | 10 | 8 |
| 3 Weekend and bank-holiday entries | 10 | 9 | 20 journals | 12 | 9 |
| 4a Journal number gaps | 5 | 5 | 7 numbers | 5 | 5 |
| 4b Sales invoice number gaps | 4 | 4 | 5 numbers | 4 | 4 |
| 5a Benford, flagged first-two digits | 48 | 30 | 68 invoices | 68 | 30 |
| 5b Invoices just under the limit | 48 | 48 | 65 invoices | 65 | 48 |

Three things in that table are worth more than the totals.

**The misses are deliberate.** Four planted entries sit just outside a rule, to show where
each rule stops:

- JE-008142: copy of invoice INV-69481: suffix -1 added and re-entered 40 days later, outside the 14-day window
- JE-009238: payment of planted duplicate invoice INV-69481-1 (SUP-010)
- JE-009980: keyed at 23:52 on a Friday: out of hours, but a working day
- JE-010123: £7,500: round, but not a multiple of the £1,000 unit the test uses

**The false positives are real ones.** Run on the same business with nothing planted
(`control_with_nothing_planted` in [`output/scorecard.json`](output/scorecard.json)), the tests
still flag 10 near-duplicate pairs (genuine repeat orders and their payments),
2 round-sum manual journals (two provisions with full
descriptions) and 3 weekend entries (a month-end close done on a Saturday). They
flag no exact duplicates, no unexplained gaps and no Benford digit group.

**Benford's law found an amount, not the entries.** Before recurring charges were removed, it
flagged five digit groups, and four were the rent and subscriptions. Its headline measure, the
mean absolute deviation, barely moved: 0.00191 with the planted invoices
against 0.00179 without, when sampling noise alone gives about 0.00143 at this size. What worked was testing each digit group separately, which
pointed at invoices beginning 49. That group holds 30 of the 48 planted invoices; profiling the
band under the £5,000 authorisation limit found all 48.

Because I wrote both the planted entries and the rules, the scorecard shows that the code does
what the rules say. It is not evidence of how the rules would perform on a real ledger.

## Run it

Python 3.9 or later. No packages to install.

```
python -m jet            # generate the ledger, run the tests, score them, write the memo
python -m unittest       # 69 tests
```

`python -m jet generate`, `test`, `score` and `memo` run one step each. The ledger comes from a
fixed seed, so every file in `data/`, `output/` and `working-paper/` is reproduced byte for
byte, and the test suite fails if any of them differs from what the code writes.

## What is where

| Path | Contents |
|---|---|
| `data/general_ledger.csv` | The journal listing: one row per line, with posting date, entry timestamp, source, user, account, amount, description, counterparty and reference |
| `data/trial_balance.csv`, `chart_of_accounts.csv`, `users.csv`, `void_log.csv` | What a client would supply alongside it |
| `data/seeded_anomalies.csv` | The answer key |
| `jet/generate.py` | Builds the ledger: a year of sales, purchases, payments, payroll and month-end journals |
| `jet/procedures.py` | Completeness, duplicates, round sums, weekend postings, sequence gaps |
| `jet/benford.py` | The Benford statistics, written out without a statistics library |
| `jet/run.py`, `jet/score.py`, `jet/memo.py`, `jet/chart.py` | Schedules, scorecard, memo and chart |
| `output/` | Schedules JE-01.1a to JE-01.6, `summary.json`, the scorecard and the chart |
| `working-paper/` | The findings memo |

Money is held as whole pence throughout; nothing is added up in floating point.

## Limits

- Synthetic data is tidier than a real ledger: one currency, one VAT rate, no reversals, no
  opening balances, and users who behave consistently.
- The tests cover five indicators. A full journal-testing programme would also look at entries
  to seldom-used accounts, entries made after the period end, blank descriptions, and who has
  the right to post and delete journals.
- The memo follows the shape of an audit working paper. It has not been reviewed by an auditor,
  and I am not one.

## References

- ISA (UK) 240, *The Auditor's Responsibilities Relating to Fraud in an Audit of Financial Statements* (Financial Reporting Council).
- M. J. Nigrini, *Benford's Law: Applications for Forensic Accounting, Auditing, and Fraud Detection* (Wiley, 2012), for the conformity bands and the z-statistic.

MIT licence.
