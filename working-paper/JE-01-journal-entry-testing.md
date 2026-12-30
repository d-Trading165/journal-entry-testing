# JE-01 Journal entry testing

| | |
|---|---|
| **Client** | Tidewater Wholesale Ltd (a made-up company; every figure is synthetic) |
| **Period** | Year ended 31 December 2025 |
| **Subject** | Testing of journal entries for indicators of error or management override |
| **Prepared by** | Daniel Hill, 30 December 2026 |
| **Reviewed by** | Not reviewed. This is a self-set exercise, not an audit engagement. |
| **Schedules** | JE-01.1a to JE-01.6, in [`output/`](../output) |

## 1. Objective

To identify journal entries with characteristics associated with error or with management
override of controls, and to select them for follow-up. ISA (UK) 240 requires journal entries
to be tested on every audit, because management can override controls however well those
controls are designed.

## 2. Population and completeness

The population is the full journal listing for the year as extracted from the ledger:
**11,486 journals, 29,153 lines** (3,000 sales invoices,
2,266 customer receipts, 3,157 purchase invoices,
2,872 supplier payments, 137 manual journals and 54
payroll, bank and scheduled journals).

Before testing, the listing was agreed to the client's trial balance:

- total debits £28,359,888.15 equal total credits, and each of the 11,486 journals balances;
- the net movement on all 30 accounts agrees to the trial balance, with no differences;
- no line is posted to an account outside the chart of accounts, and no journal is dated outside the period.

The listing is therefore complete as to what is in the ledger. Agreeing it to the trial balance
cannot show a journal that was deleted from both, which is what test 4 addresses.

## 3. Work performed and results

All tests were run over the whole population, not a sample. The rules, and the rules for
setting an item aside, were fixed before the results were seen.

| Schedule | Test | Rule | Flagged | For follow-up |
|---|---|---|---|---|
| JE-01.1a | Duplicates, exact | Same source, counterparty, reference and amount | 12 pairs | 12 pairs |
| JE-01.1b | Duplicates, near | Same supplier and amount, different reference, entered within 14 days | 18 pairs | 18 pairs |
| JE-01.2 | Round sums | Any line an exact multiple of £1,000 | 44 journals | 10 journals |
| JE-01.3 | Weekend and bank-holiday entries | Entry timestamp on a Saturday, Sunday or England and Wales bank holiday | 20 journals | 12 journals |
| JE-01.4 | Sequence gaps | Numbers absent between the first and last seen | 7 journal numbers, 5 sales invoice numbers | 5 and 4 |
| JE-01.5a-c | Benford's law | First two digits of purchase invoice values; Bonferroni-corrected z per digit group | 1 digit group of 90 | 65 invoices |
| JE-01.6 | More than one test | On two or more follow-up lists above | 3 journals | 3 journals |

Items were set aside as follows. Round sums: series where the same source, accounts and amount
recur in six or more months (24 journals: rent and a standing order), and other
entries from non-manual sources (10: transfers between the client's own bank
accounts and a quarterly retainer invoice). Weekend entries: those made by scheduled jobs and the
bank feed (8). Sequence gaps: numbers recorded in the client's void log
(2 journals, 1 sales invoice).

## 4. Findings

### F1. Round-sum manual journals with little or no explanation (JE-01.2)

10 manual journals are one-off entries of an exact multiple of £1,000, £128,000.00 in total.

| Journal | Entered | User | Accounts | Amount | Description |
|---|---|---|---|---:|---|
| JE-001758 | Tue 11 Mar, 16:42 | FD01 | Dr Consultancy fees, Cr Accruals | £10,000.00 | Adjustment |
| JE-003960 | Sat 17 May, 22:40 | FD01 | Dr Sundry expenses, Cr Bank current account | £5,000.00 | Per FD |
| JE-004952 | Thu 19 Jun, 11:05 | FC01 | Dr Suspense, Cr Bank current account | £15,000.00 | Misc |
| JE-005869 | Wed 16 Jul, 10:10 | FC01 | Dr Bad debts, Cr Trade debtors | £3,000.00 | Bad debt provision - CUS-044 in administration, per administrator's letter |
| JE-008205 | Wed 24 Sep, 17:48 | FD01 | Dr Consultancy fees, Cr Accruals | £12,000.00 | Consultancy accrual |
| JE-008663 | Thu 9 Oct, 09:49 | FC01 | Dr Cost of sales - purchases, Cr Stock | £2,000.00 | Stock obsolescence provision - slow-moving lines per Q3 count |
| JE-008775 | Sun 12 Oct, 21:15 | FD01 | Dr Sundry expenses, Cr Director's loan account | £9,000.00 | Reclass |
| JE-010710 | Mon 8 Dec, 09:12 | FC01 | Dr Professional fees, Cr Accruals | £7,000.00 | Fees |
| JE-011339 | Sun 28 Dec, 23:10 | FD01 | Dr Trade debtors, Cr Sales | £25,000.00 | Year end sales adj |
| JE-011449 | Tue 30 Dec, 18:20 | FD01 | Dr Trade debtors, Cr Sales | £40,000.00 | Sales adjustment |

2 of them (JE-005869 and JE-008663) carry a specific description and name
their basis. The other 8 are described in four words or fewer. 6 of the 10 were posted by FD01, the finance director, who
posted 11 journals in the year, all of them manual; 9 of those 11 are on a follow-up list in this paper.

The two that matter most are JE-011339 and JE-011449: debit trade debtors, credit sales,
£65,000.00 in total, entered by FD01 on 28 and 30 December. No other manual journal in the year
credits sales. ISA (UK) 240 presumes a risk of fraud in revenue recognition, and these are
manual credits to revenue in the last four days of the year.

*Follow-up:* obtain the supporting documentation and the business reason for each of the 8;
for the two revenue entries, the underlying contract or delivery evidence and the cash received
after the year end; ask who authorised journals posted by the finance director.

### F2. Purchase invoices clustered just under the authorisation limit (JE-01.5a-c)

The first-two-digits test was run on the gross value of 3,157 purchase invoices. Across all
of them, 5 digit groups exceed the corrected threshold (z > 3.26). 4 of these
(43, 50, 72 and 79) are fixed monthly charges, and no longer stand out once the 7 recurring
series (84 invoices: rent and subscriptions) are removed. One remains:

- invoices beginning **49**: 68 observed against 27.0 expected (z = 7.84).

![First two digits of purchase invoice values against Benford's law](../output/benford_first_two_digits.svg)

The summary measures alone would not have raised this. The mean absolute deviation is 0.00191,
in Nigrini's "marginally acceptable conformity" band, against 0.00143 expected from sampling
noise alone at this population size; the sales invoices, tested the same way, show no flagged
digit group (MAD 0.00135). It was the test of each digit group that pointed to an amount.

The client's policy requires a second approval for purchase invoices of £5,000 or more. Profiling
the invoices either side of that limit (JE-01.5c):

- 65 invoices fall within 5% below the limit, against 15 within 5% above it;
- 48 of the 65 come from three suppliers (SUP-061, SUP-097 and SUP-133, 16 each), worth
  £235,541.31; those three raised 73 invoices in the whole year;
- all 48 were keyed by one user, AP02, a purchase ledger clerk.

This pattern is consistent with invoices or orders being kept under the limit to avoid the
second approval. It does not show that they were.

*Follow-up:* inspect a sample of the 48 invoices with purchase orders and evidence that the
goods or services were received; check whether consecutive invoices relate to one order; confirm
the three suppliers' details against the supplier master file change log and employee records.

### F3. Duplicate purchase invoices and payments (JE-01.1a, JE-01.1b)

- **Exact:** 6 purchase invoices are recorded twice with the same supplier, reference and
  amount (£6,980.63). All 6 were also paid twice (£6,980.63).
- **Near:** 9 further pairs of invoices have the same supplier and amount, different references,
  and entry dates within 14 days (£18,291.81); the matching payments appear as
  9 pairs. In 3 of the 9, the references are identical once punctuation, leading zeros and
  the letter O for zero are ignored (£4,809.60): these are probable re-keyings of one invoice.
  The other 6 may be genuine repeat orders and need the invoices themselves.

In every pair the second invoice was keyed by a different purchase ledger clerk from the first.

*Follow-up:* inspect both invoices in each pair; for confirmed duplicates, check for a credit note
or refund after the year end and propose an adjustment for any that remain; ask why the ledger
accepts a supplier reference that is already in use.

### F4. Unexplained gaps in journal and sales invoice numbers (JE-01.4)

Journal numbers run from JE-000001 to JE-011493. 7 numbers are absent; 2 are in the void log,
leaving 5 unexplained: JE-002388, JE-003029 and JE-007828 to JE-007830. Sales invoice numbers run from
SI-00001 to SI-03005. 5 are absent; 1 is in the void log, leaving 4 unexplained:
SI-00286, SI-00385 and SI-01581 to SI-01582. No number is used twice.

A missing journal number may be a journal deleted after posting. A missing sales invoice number
bears on the completeness of revenue.

*Follow-up:* obtain the system's audit trail of deleted and voided documents for these numbers;
ask whether a user can delete a posted journal, and who has that right.

### F5. Journals keyed on weekends and bank holidays (JE-01.3)

12 journals were keyed by a user on a non-working day (£61,720.55). 3 are the January
month-end accruals and prepayment release, keyed by FC01 on Saturday 1 February with full
descriptions, and look routine. Of the other 9, 8 were entered between 19:00 and 06:00, 2 on
a bank holiday, and 6 by FD01 (the groups overlap). The test uses the entry
timestamp, not the posting date, because month-end journals are routinely dated to a month end
that falls on a weekend.

*Follow-up:* ask for the reason for each of the 9, and review remote-access logs for those dates.

### F6. Journals on more than one follow-up list (JE-01.6)

| Journal | Entered | Accounts | Amount | Description | Tests |
|---|---|---|---:|---|---|
| JE-003960 | Sat 17 May, 22:40 | Dr Sundry expenses, Cr Bank current account | £5,000.00 | Per FD | round sum; weekend or bank holiday |
| JE-008775 | Sun 12 Oct, 21:15 | Dr Sundry expenses, Cr Director's loan account | £9,000.00 | Reclass | round sum; weekend or bank holiday |
| JE-011339 | Sun 28 Dec, 23:10 | Dr Trade debtors, Cr Sales | £25,000.00 | Year end sales adj | round sum; weekend or bank holiday |

All 3 were posted by FD01 (£39,000.00). These are the first entries to take to the client.

## 5. Conclusion

The tests produced the follow-up items above. None is shown to be a misstatement or a fraud by
this work: data analysis selects entries, and only the evidence behind each entry can clear it
or confirm it. Journal entry testing is not complete until F1 to F5 are followed up. The
priorities are the two year-end credits to sales (F1), which bear directly on revenue, and the
invoices under the authorisation limit (F2), because of their value.

## 6. Limitations

- Each rule finds only what it defines. A round sum that is not a multiple of £1,000, an entry
  keyed late on a working day, or a duplicate re-entered after 14 days would pass these tests.
- Benford's law describes populations, not entries. It suits invoice values that span several
  orders of magnitude; it would not suit payroll or a population with a fixed price list.
- Sequence checks cannot see a number missing before the first or after the last one present.
- Not performed here, and part of a full programme: entries to seldom-used accounts, entries
  dated or entered after the period end, journals with a blank description, and a review of
  who holds the right to post and delete journals.
