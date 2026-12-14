"""Opt-in API checks using artificial records only. Run once per configured provider."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.ingestion import Row
from zenalyst_mis.rules import standardize


def run():
    provider = os.environ.get("MIS_PROVIDER", "openai").strip().lower()
    if (
        provider not in ("openai", "gemini")
        or not os.environ.get(provider.upper() + "_API_KEY", "").strip()
    ):
        raise SystemExit(
            "Set MIS_PROVIDER and its exported API key before this live test."
        )
    sale = Row(
        "sap",
        "1",
        "2026-10-02",
        "Oak Properties",
        "INV-101",
        59000000,
        {},
        "C100",
        50000000,
        "INV-101",
    )
    purchase = Row(
        "sap",
        "2",
        "2026-10-03",
        "Oak Cement",
        "OC/103/26-27",
        -11800000,
        {},
        "V200",
        10000000,
        "OC/103/26-27",
    )
    receipt = Row(
        "bank",
        "3",
        "2026-10-12",
        "Oak Properties",
        "CLG CR 654321",
        52000000,
        {},
        "C100",
    )
    cases = [
        (
            'Use gross amounts. Label records with cement in the SAP party name "Stone" and all others "Other". Keep original references. No flags.',
            [
                ("590000.00", "Other", "INV-101", ""),
                ("118000.00", "Stone", "OC/103/26-27", ""),
                ("520000.00", "Other", "", ""),
            ],
        ),
        (
            'Use net for SAP. Label all records "Entry". Store customer references as AR- followed by number, vendor references as prefix:number. Flag amount strictly above 500000 as "big".',
            [
                ("500000.00", "Entry", "AR-101", ""),
                ("100000.00", "Entry", "OC:103", ""),
                ("520000.00", "Entry", "", "big"),
            ],
        ),
        (
            'Use gross. Label all records "Entry". Keep original references. Apply flag "check" for cheque transactions, "missing" for bank rows with a party but no reference, and "late" when day of month is at least 10 and amount at least 500000.',
            [
                ("590000.00", "Entry", "INV-101", ""),
                ("118000.00", "Entry", "OC/103/26-27", ""),
                ("520000.00", "Entry", "", "check;late;missing"),
            ],
        ),
    ]
    fails = 0
    with tempfile.TemporaryDirectory() as temp:
        out = Path(temp)
        for n, (policy, expected) in enumerate(cases, 1):
            f = out / "policy.md"
            f.write_text(policy)
            rows = standardize([sale, purchase], [], [receipt], f, out)
            cached = standardize([sale, purchase], [], [receipt], f, out)
            if cached != rows:
                raise ValueError("Cached policy replay differed from first application")
            observed = [r[5:] for r in rows]
            if observed != expected:
                for record, actual, wanted in zip(rows, observed, expected):
                    for field, value, target in zip(
                        ("amount", "category", "reference", "flags"), actual, wanted
                    ):
                        if value != target:
                            print("Case", n, "record", record[1], field, "mismatch")
                fails += 1
            else:
                print("Case", n, "passed")
    if fails:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        run()
    except (ValueError, TypeError, OSError) as exc:
        # No provider bodies or key-bearing HTTP request objects in logs.
        message = str(exc)
        if not message.startswith(("OpenAI ", "Gemini ", "Rule compilation failed")):
            message = (
                "Invalid or unsupported plan. Review the policy and provider settings."
            )
        raise SystemExit(message) from None
