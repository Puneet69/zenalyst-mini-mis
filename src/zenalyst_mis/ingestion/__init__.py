import csv
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache


def cents(x):
    x = x.strip()
    if x and not re.fullmatch(
        r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?", x
    ):
        raise ValueError("Invalid currency amount")
    return int(Decimal(x.replace(",", "") or "0") * 100)


@dataclass(eq=False)
class Row:
    source: str
    id: str
    date: str
    name: str
    text: str
    amount: int
    raw: dict
    party: str = ""
    net: int = 0
    ref: str = ""
    kind: str = ""
    due: int = 0

    @property
    def month(self):
        return self.date[:7]


def clean(s):
    return re.sub(
        "[^a-z]", "", re.sub(r"\b(sri|private|pvt|ltd|llp|and)\b", "", s.lower())
    )


def special(s):
    for pattern, kind in [
        ("chgs|bank charges", "charges"),
        ("interest|fd int", "interest"),
        ("rent", "rent"),
        ("salar|bulk sal", "salary"),
        ("loan", "loan"),
        ("^gst", "gst"),
        ("^tds|^tax", "tds"),
        ("^pf|epfo", "pf"),
    ]:
        if re.search(pattern, s, re.IGNORECASE):
            return kind
    return ""


HEADERS = {
    "sap": "Posting Date,Document No,Document Type,Customer/Vendor ID,Customer/Vendor Name,Reference,Net Amount,GST Amount,Gross Amount,Due Date",
    "tally": "Date,Voucher Type,Voucher No,Party Ledger,Narration,Debit,Credit",
    "bank": "Txn Date,Value Date,Description,Ref / Cheque No,Debit,Credit,Balance,Txn ID",
}
FILES = {
    "sap": "sap_invoices.csv",
    "tally": "tally_vouchers.csv",
    "bank": "bank_statement.csv",
}


def checked(reader, source):
    if reader.fieldnames != HEADERS[source].split(","):
        raise ValueError(f"{FILES[source]}: invalid headers or order")
    for raw in reader:
        try:
            v = list(raw.values())
            if None in raw or None in v:
                raise ValueError("Column count mismatch")
            if source == "sap":
                if v[2] not in ("Sales", "Purchase") or any(
                    not value.strip() for value in (v[1], v[3], v[4], v[6], v[7], v[8])
                ):
                    raise ValueError("Missing invoice fields or invalid type")
                if any(cents(x) < 0 for x in v[6:9]):
                    raise ValueError("Negative invoice amount")
            else:
                debit, credit = v[5:7] if source == "tally" else v[4:6]
                if (
                    min(cents(debit), cents(credit)) < 0
                    or sum(cents(x) > 0 for x in [debit, credit]) != 1
                ):
                    raise ValueError("Expected one positive debit or credit")
                if source == "bank":
                    if not v[6].strip():
                        raise ValueError("Missing statement balance")
                    cents(v[6])
            yield raw
        except ValueError as e:
            raise ValueError(f"{FILES[source]} row {reader.line_num}: {e}") from e


def load(folder):
    groups = []
    for source, file, fmt in [
        ("sap", "sap_invoices", "%d.%m.%Y"),
        ("tally", "tally_vouchers", "%d-%b-%y"),
        ("bank", "bank_statement", "%d/%m/%Y"),
    ]:
        rows = {}
        with (folder / (file + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for raw in checked(reader, source):
                v = list(raw.values())
                try:
                    date = (
                        datetime.strptime(
                            v[0], "%Y-%m-%d" if re.match(r"^\d{4}-", v[0]) else fmt
                        )
                        .date()
                        .isoformat()
                    )
                except ValueError as exc:
                    raise ValueError(
                        f"{file}.csv row {reader.line_num}: invalid date"
                    ) from exc
                if source == "sap":
                    x = Row(
                        source,
                        v[1],
                        date,
                        v[4],
                        v[5],
                        cents(v[8]) * (1 if v[2] == "Sales" else -1),
                        raw,
                        v[3],
                        cents(v[6]),
                        v[5],
                    )
                elif source == "tally":
                    x = Row(
                        source, v[2], date, v[3], v[4], cents(v[5]) - cents(v[6]), raw
                    )
                else:
                    x = Row(
                        source,
                        v[7],
                        date,
                        v[2].split("-", 2)[-1],
                        v[2],
                        cents(v[5]) - cents(v[4]),
                        raw,
                    )
                if not x.id.strip() or (x.id in rows and rows[x.id].raw != raw):
                    raise ValueError(
                        f"{file}.csv row {reader.line_num}: missing or conflicting ID {x.id}"
                    )
                rows[x.id] = x
        groups.append(sorted(rows.values(), key=lambda x: x.date))
    sap, tally, bank = groups
    master = {i.party: clean(i.name) for i in sap}

    @lru_cache(None)
    def identify(name, incoming):
        key = clean(re.sub(r"\s+(?:INV[- ]?)?\d.*", "", name, flags=re.IGNORECASE))
        scores = sorted(
            (
                max(
                    SequenceMatcher(None, key, n).ratio(),
                    min(len(key), len(n)) / max(len(key), len(n)) ** 0.75
                    if n.startswith(key) or key.startswith(n)
                    else 0,
                ),
                p,
            )
            for p, n in master.items()
            if p.startswith("C" if incoming else "V")
        )
        return scores[-1][1] if scores and scores[-1][0] > 0.38 else ""

    for x in tally + bank:
        x.kind = special(x.name if x.source == "tally" else x.text)
        if not x.kind:
            x.party = identify(
                x.name, x.amount > 0 and "being payment" not in x.text.lower()
            )
    return groups
