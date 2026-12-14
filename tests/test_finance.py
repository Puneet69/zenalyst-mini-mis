import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.ingestion import Row
from zenalyst_mis.mis import report
from zenalyst_mis.reconciliation import reconcile


def invoice(n=1, sign=1):
    return Row(
        "sap",
        str(n),
        "2026-10-01",
        "Oak",
        "INV-" + str(n),
        sign * 118000,
        {},
        "C1",
        100000,
        "INV-" + str(n),
    )


def voucher(n, amount=116000, text="Inv 1"):
    return Row("tally", "V" + str(n), f"2026-10-{n:02}", "Oak", text, amount, {}, "C1")


def bank(n=1, amount=116000):
    return Row(
        "bank",
        "B" + str(n),
        "2026-10-04",
        "Oak",
        "Oak",
        amount,
        {"Balance": "1160"},
        "C1",
    )


def run_case(s, t, b):
    links, errors, paid = reconcile(s, t, b)
    return links, errors, report(s, t, b, links, paid)


class Finance(unittest.TestCase):
    def test_reference_breaks_tie(self):
        s = [invoice(), invoice(2)]
        links, _, _ = run_case(s, [voucher(1)], [bank()])
        self.assertEqual(
            [a.id for a, b, k, *_ in links if a.source == "sap" and k != "review"],
            ["1"],
        )

    def test_competition(self):
        for bs in ([bank(), bank(2)], [bank(2), bank()]):
            links, _errors, m = run_case([invoice()], [voucher(1)], bs)
            self.assertEqual(
                [k for a, b, k, *_ in links if b.source == "bank"], ["review", "review"]
            )
            self.assertEqual(m["2026-10"]["unreconciled_count"], 2)

    def test_three_parts(self):
        parts = [20000, 30000, 66000]
        _, _, m = run_case(
            [invoice()],
            [voucher(i, a, "Inv 1 part payment") for i, a in enumerate(parts, 1)],
            [bank(i, a) for i, a in enumerate(parts, 1)],
        )
        self.assertEqual(m["2026-10"]["receivables_outstanding"], 0)

    def test_missing_bank(self):
        self.assertIsNone(
            run_case([invoice()], [voucher(1)], [])[2]["2026-10"][
                "closing_bank_balance"
            ]
        )

    def test_invoice_only(self):
        self.assertEqual(run_case([invoice()], [], [])[2]["2026-10"]["revenue"], 1000)

    def test_vendor_across_months(self):
        t = [
            voucher(1, -60000, "Inv 1 part payment"),
            voucher(2, -56000, "Inv 1 part payment"),
        ]
        t[1].date = "2026-11-02"
        m = run_case([invoice(sign=-1)], t, [])[2]
        self.assertEqual([x["payables_outstanding"] for x in m.values()], [1180, 0])

    def test_five_named_invoices(self):
        t = voucher(1, 580000, "Inv 1, 2, 3, 4, 5")
        self.assertEqual(
            run_case([invoice(i) for i in range(1, 6)], [t], [])[2]["2026-10"][
                "receivables_outstanding"
            ],
            0,
        )

    def test_overpayment(self):
        i, v = invoice(), voucher(1, 125000)
        _, _, result = reconcile([i], [v], [])
        self.assertEqual(result.unapplied[v], 9000)

    def test_duplicate(self):
        _links, errors, _m = run_case([invoice()], [voucher(1), voucher(2)], [bank()])
        self.assertEqual([(e[1], e[2]) for e in errors], [("V2", "duplicate")])

    def test_late_clearing(self):
        line = bank()
        line.date = "2026-11-01"
        v = voucher(1)
        v.date = "2026-10-30"
        _links, errors, m = run_case([invoice()], [v], [line])
        self.assertFalse(errors)
        self.assertEqual(m["2026-10"]["net_cash_flow"], 0)
        self.assertEqual(m["2026-11"]["net_cash_flow"], 1160)

    def test_cheque(self):
        a = bank()
        a.text = "CHQ PAID-12345"
        links, _, _ = run_case(
            [invoice()], [voucher(1, text="Inv 1 CHQ NO 12345")], [a, bank(2)]
        )
        self.assertEqual([b.id for _, b, *_ in links if b.source == "bank"], ["B1"])

    def test_empty(self):
        self.assertEqual(run_case([], [], [])[2], {})
