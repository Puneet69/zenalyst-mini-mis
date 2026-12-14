"""Create an isolated fictional three-month sample. No external files required."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.ingestion import FILES, HEADERS


def create(folder, count=16):
    folder.mkdir(exist_ok=True, parents=True)
    sales = []
    books = []
    bank = []
    balance = 2000000
    for m in (8, 9, 10):
        day = f"2026-{m:02}-"
        for i in range(count):
            n = m * 100000 + i
            incoming = i % 3 != 1
            prefix = "C" if incoming else "V"
            name = [
                "Orchid Homes",
                "Western Cement",
                "Elm Builders",
                "Pearl Steel",
                "River Projects",
                "Hilltop Materials",
            ][i % 6] + f" {chr(65 + i % 26)}"
            ref = f"INV-{n}" if incoming else f"WC/{n}/26-27"
            net = 50000 + 1000 * i + (m - 8) * 13000
            gst = net * 18 // 100
            gross = net + gst
            amount = gross - net // (50 if incoming else 1000)
            sales.append(
                [
                    day + "01",
                    str(n),
                    "Sales" if incoming else "Purchase",
                    prefix + str(i),
                    name,
                    ref,
                    net,
                    gst,
                    gross,
                    day + "28",
                ]
            )
            if i == count - 1:
                continue
            books.append(
                [
                    day + "05",
                    "Receipt" if incoming else "Payment",
                    "V" + str(n),
                    name,
                    "Against " + ref if i % 4 else "Settlement",
                    amount if incoming else "",
                    "" if incoming else amount,
                ]
            )
            if i == 1:
                books.append([*books[-1][:2], "COPY" + str(n), *books[-1][3:]])
            if i == 2:
                amount -= 25
            balance += amount if incoming else -amount
            bank.append(
                [
                    day + "06",
                    day + "06",
                    "NEFT CR-001-" + name if incoming else "NEFT DR-002-" + name,
                    ref,
                    "" if incoming else amount,
                    amount if incoming else "",
                    balance,
                    "B" + str(n),
                ]
            )
        balance -= 100
        bank.append(
            [day + "29", day + "29", "SMS CHGS", "", 100, "", balance, "CH" + str(m)]
        )
    for k, rows in zip(FILES, [sales, books, bank]):
        with (folder / FILES[k]).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(HEADERS[k].split(","))
            w.writerows(rows)
    plan = {
        "categories": [
            ["Customer", ["direction", "eq", "in"]],
            ["Charge", ["kind", "eq", "charges"]],
            ["Purchases", True],
        ],
        "flags": [
            ["large", ["amount", "ge", 80000]],
            ["missing", ["missing", "eq", True]],
        ],
        "customer": "{original}",
        "vendor": "{original}",
        "separator": ";",
        "sap_amount": "gross",
        "warnings": [],
    }
    (folder / "plan.json").write_text(json.dumps(plan))


if __name__ == "__main__":
    create(Path("output/example"), int(sys.argv[1]) if len(sys.argv) > 1 else 16)
