import csv
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache


def cents(x):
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


def load(folder):
    groups = []
    for source, file, fmt in [
        ("sap", "sap_invoices", "%d.%m.%Y"),
        ("tally", "tally_vouchers", "%d-%b-%y"),
        ("bank", "bank_statement", "%d/%m/%Y"),
    ]:
        rows = {}
        with (folder / (file + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            for raw in csv.DictReader(f):
                v = list(raw.values())
                date = (
                    datetime.strptime(
                        v[0], "%Y-%m-%d" if re.match(r"^\d{4}-", v[0]) else fmt
                    )
                    .date()
                    .isoformat()
                )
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
                if not x.id or (x.id in rows and rows[x.id].raw != raw):
                    raise ValueError("Missing or conflicting ID " + x.id)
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
