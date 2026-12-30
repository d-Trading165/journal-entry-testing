"""Read the journal listing into memory. Money is held as whole pence throughout."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List


@dataclass(frozen=True)
class Line:
    line_no: int
    account: str
    account_name: str
    debit: int
    credit: int


@dataclass
class Journal:
    journal_id: str
    posting_date: date
    entered_at: datetime
    source: str
    user: str
    description: str
    counterparty: str
    doc_ref: str
    lines: List[Line] = field(default_factory=list)

    @property
    def number(self) -> int:
        return int(self.journal_id.split("-")[1])

    @property
    def total(self) -> int:
        """Value of the journal: the sum of its debit lines, in pence."""
        return sum(line.debit for line in self.lines)

    @property
    def accounts(self) -> str:
        debit = "+".join(line.account for line in self.lines if line.debit)
        credit = "+".join(line.account for line in self.lines if line.credit)
        return f"Dr {debit} / Cr {credit}"


def parse_money(text: str) -> int:
    """'1234.5' -> 123450. Exact: no floating point."""
    text = text.strip()
    negative = text.startswith("-")
    pounds, _, pence = text.lstrip("-").partition(".")
    value = int(pounds or "0") * 100 + int((pence + "00")[:2])
    return -value if negative else value


def money(pence: int) -> str:
    sign = "-" if pence < 0 else ""
    pence = abs(pence)
    return f"{sign}{pence // 100}.{pence % 100:02d}"


def pounds(pence: int) -> str:
    """Display form with thousands separators: 1234567 -> '£12,345.67'."""
    sign = "-" if pence < 0 else ""
    pence = abs(pence)
    return f"{sign}£{pence // 100:,}.{pence % 100:02d}"


def write_text(path: Path, text: str) -> None:
    """Write with Unix line endings on every platform, so regenerated files are byte-identical."""
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def read_csv(path: Path) -> List[dict]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_ledger(path: Path) -> List[Journal]:
    """Group the journal lines into journals, in the order they appear in the file."""
    journals: Dict[str, Journal] = {}
    for row in read_csv(path):
        journal = journals.get(row["journal_id"])
        if journal is None:
            journal = journals[row["journal_id"]] = Journal(
                journal_id=row["journal_id"],
                posting_date=date.fromisoformat(row["posting_date"]),
                entered_at=datetime.fromisoformat(row["entered_at"]),
                source=row["source"], user=row["user_id"], description=row["description"],
                counterparty=row["counterparty"], doc_ref=row["doc_ref"])
        journal.lines.append(Line(int(row["line_no"]), row["account_code"], row["account_name"],
                                  parse_money(row["debit"]), parse_money(row["credit"])))
    return list(journals.values())
