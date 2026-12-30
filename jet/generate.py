"""Build the synthetic general ledger.

The company, Tidewater Wholesale Ltd, does not exist. Every figure comes from a
seeded random number generator, so the same ledger is produced on every run.

Two things are generated and kept apart:

* the ledger a client would hand over (journal lines, chart of accounts, trial
  balance, void log), and
* an answer key (``seeded_anomalies.csv``) listing the entries that were planted.

The tests in this package never read the answer key. Only ``jet.score`` does,
after the tests have run.
"""
from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

from .calendar_uk import is_working_day, non_working_reason

SEED = 20251231
ENTITY = "Tidewater Wholesale Ltd"
FY_START = date(2025, 1, 1)
FY_END = date(2025, 12, 31)

N_SALES_INVOICES = 3000
N_PURCHASE_INVOICES = 3000
N_CUSTOMERS = 120
N_SUPPLIERS = 150

# (code, name, type)
CHART = [
    ("1000", "Fixed assets - cost", "Asset"),
    ("1010", "Accumulated depreciation", "Asset"),
    ("1100", "Trade debtors", "Asset"),
    ("1150", "Prepayments", "Asset"),
    ("1200", "Bank current account", "Asset"),
    ("1210", "Bank deposit account", "Asset"),
    ("1300", "Stock", "Asset"),
    ("2100", "Trade creditors", "Liability"),
    ("2150", "Accruals", "Liability"),
    ("2200", "VAT control", "Liability"),
    ("2210", "PAYE and NIC control", "Liability"),
    ("2300", "Director's loan account", "Liability"),
    ("4000", "Sales", "Income"),
    ("5000", "Cost of sales - purchases", "Expense"),
    ("6000", "Rent", "Expense"),
    ("6100", "Utilities", "Expense"),
    ("6200", "Software and subscriptions", "Expense"),
    ("6300", "Motor and travel", "Expense"),
    ("6400", "Repairs and maintenance", "Expense"),
    ("6450", "Insurance", "Expense"),
    ("6500", "Professional fees", "Expense"),
    ("6600", "Consultancy fees", "Expense"),
    ("6700", "Marketing", "Expense"),
    ("6800", "Sundry expenses", "Expense"),
    ("6850", "Bad debts", "Expense"),
    ("6900", "Bank charges", "Expense"),
    ("7000", "Wages and salaries", "Expense"),
    ("7100", "Employer NIC and pension", "Expense"),
    ("8000", "Depreciation charge", "Expense"),
    ("9999", "Suspense", "Liability"),
]
ACCOUNT_NAMES = {code: name for code, name, _ in CHART}

USERS = [
    ("AR01", "Sales ledger clerk"),
    ("AR02", "Sales ledger clerk"),
    ("AP01", "Purchase ledger clerk"),
    ("AP02", "Purchase ledger clerk"),
    ("PAY01", "Payroll bureau import"),
    ("FC01", "Financial controller"),
    ("FD01", "Finance director"),
    ("SYSTEM", "Scheduled jobs and the bank feed"),
]

LEDGER_COLUMNS = [
    "journal_id", "line_no", "posting_date", "entered_at", "source", "user_id",
    "account_code", "account_name", "debit", "credit", "description",
    "counterparty", "doc_ref",
]

Line = Tuple[str, int, int]  # account code, debit pence, credit pence


def money(pence: int) -> str:
    return f"{pence // 100}.{pence % 100:02d}"


def vat_on(net: int) -> int:
    """20% VAT on a net amount in pence, rounded half up."""
    return (net * 20 + 50) // 100


@dataclass
class Event:
    """One journal before it has been given a number."""

    entered_at: datetime
    posting_date: date
    source: str
    user: str
    description: str
    lines: List[Line]
    counterparty: str = ""
    doc_ref: str = ""
    parent: Optional["Event"] = None          # a receipt takes its invoice's number
    seeded: List[Tuple[str, str, str]] = field(default_factory=list)  # test, within rule, note
    order: int = 0
    number: int = 0

    @property
    def journal_id(self) -> str:
        return f"JE-{self.number:06d}"

    @property
    def gross(self) -> int:
        return sum(debit for _, debit, _ in self.lines)


@dataclass
class Supplier:
    code: str
    account: str
    prefix: str
    counter: int

    def next_ref(self, rng: random.Random) -> str:
        self.counter += rng.randint(1, 40)
        return f"{self.prefix}{self.counter}"


@dataclass
class Ledger:
    events: List[Event]
    void_log: List[dict]
    answer_key: List[dict]


def _next_working_day(day: date) -> date:
    while not is_working_day(day):
        day += timedelta(days=1)
    return day


def _prev_working_day(day: date) -> date:
    while not is_working_day(day):
        day -= timedelta(days=1)
    return day


def _month_end(year: int, month: int) -> date:
    first_of_next = date(year + (month == 12), month % 12 + 1, 1)
    return first_of_next - timedelta(days=1)


def _payment_run(day: date) -> date:
    """The weekly payment run: Friday, or the working day before if Friday is a holiday."""
    while day.weekday() != 4:
        day += timedelta(days=1)
    return _prev_working_day(day)


class _Builder:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)           # the ordinary business
        self.seed_rng = random.Random(seed + 1)  # the planted entries
        self.events: List[Event] = []
        self.working_days = [
            FY_START + timedelta(days=i)
            for i in range((FY_END - FY_START).days + 1)
            if is_working_day(FY_START + timedelta(days=i))
        ]
        self.suppliers: List[Supplier] = []
        self.purchase_invoices: List[Event] = []

    # -- helpers ---------------------------------------------------------------
    def stamp(self, rng: random.Random, day: date, start: float = 8.5, end: float = 17.5) -> datetime:
        seconds = rng.randint(int(start * 3600), int(end * 3600) - 1)
        return datetime.combine(day, time.min) + timedelta(seconds=seconds)

    def add(self, event: Event) -> Event:
        assert sum(d for _, d, _ in event.lines) == sum(c for _, _, c in event.lines), event
        event.order = len(self.events)
        self.events.append(event)
        return event

    # -- sales ledger ----------------------------------------------------------
    def sales(self) -> None:
        rng = self.rng
        for _ in range(N_SALES_INVOICES):
            day = rng.choice(self.working_days)
            customer = f"CUS-{rng.randint(1, N_CUSTOMERS):03d}"
            net = max(2000, round(rng.lognormvariate(math.log(1400), 1.1) * 100))
            vat = vat_on(net)
            invoice = self.add(Event(
                self.stamp(rng, day), day, "SI", rng.choice(["AR01", "AR02"]), "Sales invoice",
                [("1100", net + vat, 0), ("4000", 0, net), ("2200", 0, vat)], customer))
            if rng.random() < 0.85:
                paid = _next_working_day(day + timedelta(days=rng.randint(20, 60)))
                if paid <= FY_END:
                    self.add(Event(
                        self.stamp(rng, paid, 6.0, 7.0), paid, "CR", "SYSTEM", "Customer receipt",
                        [("1200", net + vat, 0), ("1100", 0, net + vat)], customer, parent=invoice))

    # -- purchase ledger -------------------------------------------------------
    def make_suppliers(self) -> None:
        rng = self.rng
        accounts = ["5000", "6100", "6200", "6300", "6400", "6500", "6700"]
        weights = [60, 5, 7, 8, 8, 4, 8]
        prefixes = ["INV-", "INV-", "INV-", "SI", "IN/", "", "A-"]
        for i in range(1, N_SUPPLIERS + 1):
            self.suppliers.append(Supplier(
                f"SUP-{i:03d}", rng.choices(accounts, weights)[0], rng.choice(prefixes),
                rng.randint(10000, 90000)))
        # Fixed-role suppliers: landlord, six subscriptions, the accountants.
        self.suppliers[0].account = "6000"
        for s in self.suppliers[1:7]:
            s.account = "6200"
        self.suppliers[7].account = "6500"
        # Three ordinary suppliers used later for the planted invoice cluster.
        for index, account in ((60, "6400"), (96, "6600"), (132, "6400")):
            self.suppliers[index].account = account
            self.suppliers[index].prefix = "INV-"
        # Make sure enough suppliers use a dashed prefix for the altered-reference cases.
        for s in self.suppliers[8:40]:
            s.prefix = "INV-"

    def purchase_invoice(self, rng: random.Random, supplier: Supplier, day: date, net: int,
                         ref: str, user: str, entered: Optional[datetime] = None) -> Event:
        vat = vat_on(net)
        invoice = self.add(Event(
            entered or self.stamp(rng, day), day, "PI", user, f"Purchase invoice {ref}",
            [(supplier.account, net, 0), ("2200", vat, 0), ("2100", 0, net + vat)],
            supplier.code, ref))
        self.purchase_invoices.append(invoice)
        return invoice

    def pay(self, rng: random.Random, invoice: Event) -> Optional[Event]:
        run = _payment_run(invoice.entered_at.date() + timedelta(days=30))
        if run > FY_END:
            return None
        return self.add(Event(
            self.stamp(rng, run, 14.0, 16.0), run, "PP", "FC01", f"BACS payment {invoice.doc_ref}",
            [("2100", invoice.gross, 0), ("1200", 0, invoice.gross)],
            invoice.counterparty, invoice.doc_ref, parent=invoice))

    def purchases(self) -> None:
        rng = self.rng
        general = self.suppliers[8:]
        weights = [1 / (rank ** 0.8) for rank in range(1, len(general) + 1)]
        for _ in range(N_PURCHASE_INVOICES):
            supplier = rng.choices(general, weights)[0]
            day = rng.choice(self.working_days)
            net = max(1500, round(rng.lognormvariate(math.log(650), 1.25) * 100))
            self.purchase_invoice(rng, supplier, day, net, supplier.next_ref(rng),
                                  rng.choice(["AP01", "AP02"]))
        # Recurring invoices: rent and subscriptions monthly, accountants quarterly.
        subscription_net = [14900, 8900, 42000, 125000, 3599, 66000]
        for month in range(1, 13):
            first = _next_working_day(date(2025, month, 1))
            landlord = self.suppliers[0]
            self.purchase_invoice(rng, landlord, first, 600000, landlord.next_ref(rng), "AP01")
            for supplier, net in zip(self.suppliers[1:7], subscription_net):
                day = _next_working_day(date(2025, month, rng.randint(2, 6)))
                self.purchase_invoice(rng, supplier, day, net, supplier.next_ref(rng), "AP01")
            if month % 3 == 0:
                accountants = self.suppliers[7]
                day = _next_working_day(date(2025, month, 10))
                self.purchase_invoice(rng, accountants, day, 200000, accountants.next_ref(rng), "AP02")
        # Repeat orders: the same supplier really did bill the same amount twice in a fortnight.
        for _ in range(5):
            supplier = rng.choice(general[:30])
            day = rng.choice([d for d in self.working_days if d < date(2025, 11, 1)])
            net = max(20000, round(rng.lognormvariate(math.log(900), 0.6) * 100))
            self.purchase_invoice(rng, supplier, day, net, supplier.next_ref(rng), "AP01")
            again = _next_working_day(day + timedelta(days=rng.randint(1, 10)))
            self.purchase_invoice(rng, supplier, again, net, supplier.next_ref(rng), "AP02")
        for invoice in list(self.purchase_invoices):
            self.pay(rng, invoice)

    # -- payroll, bank and scheduled journals -----------------------------------
    def payroll_and_system(self) -> None:
        rng = self.rng
        for month in range(1, 13):
            label = date(2025, month, 1).strftime("%b %Y")
            payday = _prev_working_day(date(2025, month, 28))
            gross = 3800000 + rng.randint(-150000, 150000)
            employer = gross * 138 // 1000
            deductions = gross * 27 // 100
            self.add(Event(
                self.stamp(rng, payday, 9.0, 11.0), payday, "PAY", "PAY01", f"Payroll {label}",
                [("7000", gross, 0), ("7100", employer, 0),
                 ("2210", 0, deductions + employer), ("1200", 0, gross - deductions)],
                doc_ref=f"PAY-2025-{month:02d}"))
            end = _month_end(2025, month)
            self.add(Event(
                datetime.combine(end, time(0, 5)), end, "SYS", "SYSTEM", f"Depreciation {label}",
                [("8000", 231667, 0), ("1010", 0, 231667)]))
            first = date(2025, month, 1)
            charge = rng.randint(4000, 9000)
            self.add(Event(
                self.stamp(rng, first, 6.0, 6.5), first, "BNK", "SYSTEM", "Bank charges",
                [("6900", charge, 0), ("1200", 0, charge)]))
            fifteenth = _next_working_day(date(2025, month, 15))
            self.add(Event(
                self.stamp(rng, fifteenth, 6.0, 6.5), fifteenth, "BNK", "SYSTEM",
                "Standing order - director's loan repayment",
                [("2300", 100000, 0), ("1200", 0, 100000)]))
        for _ in range(6):
            day = rng.choice(self.working_days)
            amount = rng.choice([2000000, 3000000, 4000000, 5000000])
            self.add(Event(
                self.stamp(rng, day), day, "BNK", "FC01", "Transfer to deposit account",
                [("1210", amount, 0), ("1200", 0, amount)]))

    # -- ordinary manual journals ------------------------------------------------
    def manual(self) -> None:
        rng = self.rng
        expense = ["5000", "6100", "6200", "6300", "6400", "6500", "6700"]
        for month in range(1, 13):
            end = _month_end(2025, month)
            label = end.strftime("%b %Y")
            close_days = []
            day = end + timedelta(days=1)
            while len(close_days) < 5:
                if is_working_day(day):
                    close_days.append(day)
                day += timedelta(days=1)
            # The January close was done on a Saturday: a real weekend entry with an ordinary reason.
            close = date(2025, 2, 1) if month == 1 else rng.choice(close_days[1:4])

            def closing(description: str, debit: str, credit: str, pence: int) -> None:
                self.add(Event(self.stamp(rng, close, 10.0, 13.0), end, "MAN", "FC01", description,
                               [(debit, pence, 0), (credit, 0, pence)]))

            closing(f"Audit fee accrual {label}", "6500", "2150", 150000)
            closing(f"Utilities accrual {label} - estimate from meter readings", "6100", "2150",
                    rng.randint(60000, 140000))
            closing(f"Insurance prepayment release {label}", "6450", "1150", 86250)
            if month % 3 == 0:
                closing(f"Stock count adjustment Q{month // 3} per count sheets", "5000", "1300",
                        rng.randint(150000, 900000))
            in_month = [d for d in self.working_days if d.month == month]
            for _ in range(rng.randint(5, 8)):
                day = rng.choice(in_month)
                wrong, right = rng.sample(expense, 2)
                pence = max(1500, round(rng.lognormvariate(math.log(300), 1.0) * 100))
                self.add(Event(
                    self.stamp(rng, day), day, "MAN", rng.choice(["FC01", "FC01", "AP01", "AR01"]),
                    f"Reclass {ACCOUNT_NAMES[wrong]} to {ACCOUNT_NAMES[right]} - miscoded invoice "
                    f"{rng.randint(10000, 99999)}",
                    [(right, pence, 0), (wrong, 0, pence)]))
        one_offs = [
            (date(2025, 7, 16), "Bad debt provision - CUS-044 in administration, per administrator's letter",
             "6850", "1100", 300000),
            (date(2025, 10, 9), "Stock obsolescence provision - slow-moving lines per Q3 count",
             "5000", "1300", 200000),
        ]
        for day, description, debit, credit, pence in one_offs:
            self.add(Event(self.stamp(rng, day), day, "MAN", "FC01", description,
                           [(debit, pence, 0), (credit, 0, pence)]))

    # -- planted entries ----------------------------------------------------------
    def plant_duplicates(self) -> None:
        rng = self.seed_rng
        ordinary = [e for e in self.purchase_invoices
                    if int(e.counterparty[4:]) > 8 and e.gross >= 30000
                    and e.entered_at.date() < date(2025, 10, 15)]
        dashed = [e for e in ordinary if e.doc_ref.startswith("INV-")]
        other_clerk = {"AP01": "AP02", "AP02": "AP01"}

        def copy(original: Event, days: int, ref: str, tag: Tuple[str, str, str]) -> None:
            supplier = self.suppliers[int(original.counterparty[4:]) - 1]
            day = _next_working_day(original.entered_at.date() + timedelta(days=days))
            net = original.lines[0][1]
            duplicate = self.purchase_invoice(rng, supplier, day, net, ref, other_clerk[original.user])
            duplicate.seeded.append(tag)
            payment = self.pay(rng, duplicate)
            if payment is not None:
                payment.seeded.append((
                    "duplicate_payment", tag[1],
                    f"payment of planted duplicate invoice {ref} ({original.counterparty})"))

        chosen = rng.sample(ordinary, 6)
        for original in chosen:
            copy(original, rng.randint(2, 20), original.doc_ref,
                 ("duplicate_exact", "Y", f"same supplier, reference and amount as invoice {original.doc_ref}"))

        with_zero = [e for e in dashed if "0" in e.doc_ref and e not in chosen]
        picks = rng.sample([e for e in dashed if e not in chosen and e not in with_zero], 4)
        zero_pick = rng.choice(with_zero)
        variants = [
            (picks[0], picks[0].doc_ref + "A", rng.randint(3, 12), "Y", "suffix A added"),
            (picks[1], picks[1].doc_ref.replace("-", ""), rng.randint(3, 12), "Y", "dash removed"),
            (picks[2], picks[2].doc_ref.replace("INV-", "INV-00"), rng.randint(3, 12), "Y", "leading zeros added"),
            (zero_pick, zero_pick.doc_ref.replace("0", "O", 1), rng.randint(3, 12), "Y", "digit 0 typed as letter O"),
            (picks[3], picks[3].doc_ref + "-1", 40, "N",
             "suffix -1 added and re-entered 40 days later, outside the 14-day window"),
        ]
        for original, ref, days, within, how in variants:
            copy(original, days, ref,
                 ("duplicate_near", within, f"copy of invoice {original.doc_ref}: {how}"))

    def plant_threshold_cluster(self) -> None:
        """48 invoices just under the £5,000 authorisation limit, from three suppliers."""
        rng = self.seed_rng
        days = [d for d in self.working_days if d < date(2025, 12, 1)]
        for i in range(48):
            supplier = self.suppliers[(60, 96, 132)[i % 3]]
            gross = rng.randint(480000, 499500)
            net = round(gross / 1.2)
            invoice = self.purchase_invoice(rng, supplier, rng.choice(days), net,
                                            supplier.next_ref(rng), "AP02")
            invoice.seeded.append(("benford", "Y", "invoice just under the £5,000 authorisation limit"))
            self.pay(rng, invoice)

    def plant_manual(self) -> None:
        ROUND, WEEKEND = "round_sum", "weekend_holiday"
        plan = [
            # entered, posting date, user, description, debit, credit, pence, [(test, within rule)]
            ("2025-03-11 16:42", None, "FD01", "Adjustment", "6600", "2150", 1000000, [(ROUND, "Y")]),
            ("2025-05-17 22:40", None, "FD01", "Per FD", "6800", "1200", 500000, [(ROUND, "Y"), (WEEKEND, "Y")]),
            ("2025-12-28 23:10", "2025-12-31", "FD01", "Year end sales adj", "1100", "4000", 2500000,
             [(ROUND, "Y"), (WEEKEND, "Y")]),
            ("2025-06-19 11:05", None, "FC01", "Misc", "9999", "1200", 1500000, [(ROUND, "Y")]),
            ("2025-09-24 17:48", None, "FD01", "Consultancy accrual", "6600", "2150", 1200000, [(ROUND, "Y")]),
            ("2025-10-12 21:15", None, "FD01", "Reclass", "6800", "2300", 900000, [(ROUND, "Y"), (WEEKEND, "Y")]),
            ("2025-12-30 18:20", None, "FD01", "Sales adjustment", "1100", "4000", 4000000, [(ROUND, "Y")]),
            ("2025-12-08 09:12", None, "FC01", "Fees", "6500", "2150", 700000, [(ROUND, "Y")]),
            ("2025-11-20 15:30", None, "FD01", "Adjustment", "6600", "2150", 750000, [(ROUND, "N")]),
            ("2025-02-09 01:20", None, "AP01", "Supplier adj", "5000", "2100", 348120, [(WEEKEND, "Y")]),
            ("2025-04-05 21:05", None, "FD01", "Marketing", "6700", "1200", 226400, [(WEEKEND, "Y")]),
            ("2025-07-20 20:15", None, "AP02", "Expenses", "6300", "1200", 187245, [(WEEKEND, "Y")]),
            ("2025-09-06 23:30", None, "FD01", "Accrual release", "2150", "6500", 441000, [(WEEKEND, "Y")]),
            ("2025-04-18 19:45", None, "FD01", "Sundry", "6800", "1200", 96830, [(WEEKEND, "Y")]),
            ("2025-12-26 11:30", None, "FC01", "Write off", "9999", "1100", 612550, [(WEEKEND, "Y")]),
            ("2025-11-14 23:52", None, "FD01", "Misc", "6800", "1200", 295000, [(WEEKEND, "N")]),
        ]
        notes = {
            (ROUND, "Y"): "one-off round-sum manual journal",
            (ROUND, "N"): "£7,500: round, but not a multiple of the £1,000 unit the test uses",
            (WEEKEND, "Y"): "keyed by a user on a weekend or bank holiday",
            (WEEKEND, "N"): "keyed at 23:52 on a Friday: out of hours, but a working day",
        }
        for entered, posting, user, description, debit, credit, pence, tags in plan:
            entered_at = datetime.strptime(entered, "%Y-%m-%d %H:%M")
            for test, within in tags:
                if test == WEEKEND:
                    assert bool(non_working_reason(entered_at.date())) == (within == "Y"), entered
            posting_date = date.fromisoformat(posting) if posting else entered_at.date()
            event = self.add(Event(entered_at, posting_date, "MAN", user, description,
                                   [(debit, pence, 0), (credit, 0, pence)]))
            event.seeded.extend((test, within, notes[(test, within)]) for test, within in tags)

    # -- numbering ------------------------------------------------------------------
    def number(self, with_anomalies: bool) -> Ledger:
        events = sorted(self.events, key=lambda e: (e.entered_at, e.order))
        void_log: List[dict] = []
        answer_key: List[dict] = []

        def key_row(test: str, journal_id: str, within: str, note: str) -> None:
            answer_key.append({"anomaly_id": f"A{len(answer_key) + 1:03d}", "test": test,
                               "journal_id": journal_id, "within_rule": within, "note": note})

        # Journal numbers: two voided numbers with paperwork, and (if planting) five without.
        n = len(events)
        void_at = sorted(self.rng.sample(range(500, n - 500), 2))
        skips = {index: ("void", 1) for index in void_at}
        if with_anomalies:
            single_a, single_b, run = sorted(self.seed_rng.sample(range(500, n - 500), 3))
            skips.update({single_a: ("gap", 1), single_b: ("gap", 1), run: ("gap", 3)})
        counter = 0
        for index, event in enumerate(events):
            kind, width = skips.get(index, ("", 0))
            for _ in range(width):
                counter += 1
                if kind == "void":
                    void_log.append({
                        "doc_type": "JOURNAL", "number": f"JE-{counter:06d}",
                        "voided_on": event.entered_at.date().isoformat(),
                        "reason": "Keyed in error and voided before posting",
                        "authorised_by": "FC01"})
                else:
                    key_row("sequence_gap_journal", f"JE-{counter:06d}", "Y",
                            "journal number missing from the listing, not in the void log")
            counter += 1
            event.number = counter

        # Sales invoice numbers: one voided with paperwork, and (if planting) four without.
        invoices = [e for e in events if e.source == "SI"]
        void_index = self.rng.randrange(200, len(invoices) - 200)
        skips = {void_index: ("void", 1)}
        if with_anomalies:
            a, b, pair = sorted(self.seed_rng.sample(range(200, len(invoices) - 200), 3))
            skips.update({a: ("gap", 1), b: ("gap", 1), pair: ("gap", 2)})
        counter = 0
        for index, invoice in enumerate(invoices):
            kind, width = skips.get(index, ("", 0))
            for _ in range(width):
                counter += 1
                if kind == "void":
                    void_log.append({
                        "doc_type": "SALES_INVOICE", "number": f"SI-{counter:05d}",
                        "voided_on": invoice.entered_at.date().isoformat(),
                        "reason": "Raised to wrong customer; cancelled and re-raised",
                        "authorised_by": "FC01"})
                else:
                    key_row("sequence_gap_sales_invoice", f"SI-{counter:05d}", "Y",
                            "sales invoice number missing from the listing, not in the void log")
            counter += 1
            invoice.doc_ref = f"SI-{counter:05d}"
        for event in events:
            if event.source == "CR":
                event.doc_ref = event.parent.doc_ref

        for event in events:
            for test, within, note in event.seeded:
                key_row(test, event.journal_id, within, note)
        answer_key.sort(key=lambda row: (row["test"], row["journal_id"]))
        for i, row in enumerate(answer_key, 1):
            row["anomaly_id"] = f"A{i:03d}"
        return Ledger(events, void_log, answer_key)


def build(seed: int = SEED, with_anomalies: bool = True) -> Ledger:
    """Generate the ledger. ``with_anomalies=False`` gives the same business with nothing planted."""
    b = _Builder(seed)
    b.make_suppliers()
    b.sales()
    b.purchases()
    b.payroll_and_system()
    b.manual()
    if with_anomalies:
        b.plant_duplicates()
        b.plant_threshold_cluster()
        b.plant_manual()
    return b.number(with_anomalies)


def ledger_rows(ledger: Ledger) -> List[dict]:
    rows = []
    for event in ledger.events:
        for line_no, (account, debit, credit) in enumerate(event.lines, 1):
            rows.append({
                "journal_id": event.journal_id, "line_no": line_no,
                "posting_date": event.posting_date.isoformat(),
                "entered_at": event.entered_at.isoformat(timespec="seconds"),
                "source": event.source, "user_id": event.user,
                "account_code": account, "account_name": ACCOUNT_NAMES[account],
                "debit": money(debit), "credit": money(credit),
                "description": event.description,
                "counterparty": event.counterparty, "doc_ref": event.doc_ref,
            })
    return rows


def trial_balance_rows(ledger: Ledger) -> List[dict]:
    debits = {code: 0 for code, _, _ in CHART}
    credits = dict(debits)
    for event in ledger.events:
        for account, debit, credit in event.lines:
            debits[account] += debit
            credits[account] += credit
    return [{"account_code": code, "account_name": name,
             "debit": money(debits[code]), "credit": money(credits[code])}
            for code, name, _ in CHART]


def _write(path: Path, columns: List[str], rows: List[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write(ledger: Ledger, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / "general_ledger.csv", LEDGER_COLUMNS, ledger_rows(ledger))
    _write(folder / "chart_of_accounts.csv", ["account_code", "account_name", "type"],
           [{"account_code": c, "account_name": n, "type": t} for c, n, t in CHART])
    _write(folder / "users.csv", ["user_id", "role"], [{"user_id": u, "role": r} for u, r in USERS])
    _write(folder / "trial_balance.csv", ["account_code", "account_name", "debit", "credit"],
           trial_balance_rows(ledger))
    _write(folder / "void_log.csv", ["doc_type", "number", "voided_on", "reason", "authorised_by"],
           ledger.void_log)
    _write(folder / "seeded_anomalies.csv",
           ["anomaly_id", "test", "journal_id", "within_rule", "note"], ledger.answer_key)
