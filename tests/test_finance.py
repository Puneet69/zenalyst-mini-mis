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

    def test_all_withholding_rates_and_directions(self):
        for sign in (1, -1):
            for rate, cash in [
                (0, 118000),
                (10, 117900),
                (100, 117000),
                (200, 116000),
                (500, 113000),
                (1000, 108000),
            ]:
                with self.subTest(sign=sign, basis_points=rate):
                    i, v = invoice(sign=sign), voucher(1, sign * cash)
                    links, errors, paid = reconcile(
                        [i], [v], [bank(amount=sign * cash)]
                    )
                    self.assertEqual(i.due, cash)
                    self.assertEqual(paid.allocations[i, v], cash)
                    self.assertEqual(paid.remaining[i], 0)
                    self.assertFalse(errors)
                    self.assertEqual([x[3] for x in links], [1.0, 1.0])

    def test_half_rupee_rounding(self):
        from zenalyst_mis.reconciliation import net_cash

        for net, withheld in [
            (102499, 2000),
            (102500, 2000),
            (102501, 2100),
            (107500, 2200),
        ]:
            i = invoice()
            i.net = net
            self.assertEqual(net_cash(i, 200), i.amount - withheld)

    def test_wrong_sign_cannot_pay_invoice(self):
        i, v = invoice(), voucher(1, -118000)
        _, _, paid = reconcile([i], [v], [])
        self.assertNotIn(i, paid)
        self.assertEqual(i.due, 116000)
        self.assertEqual(paid.unapplied[v], 118000)

    def test_reversal_score_and_competition(self):
        v, a, b = voucher(1), bank(1, -116000), bank(2, -116000)
        links, errors, _ = reconcile([invoice()], [v], [a])
        self.assertEqual(links[0][2:4], ("fuzzy", 0.65))
        self.assertEqual(errors[0][2], "amount_mismatch")
        for lines in ([a, b], [b, a]):
            links, _, _ = reconcile([invoice()], [v], lines)
            self.assertEqual(
                [x[2] for x in links if x[1].source == "bank"], ["review"] * 2
            )

    def test_cheque_partial_digits_not_proof(self):
        a, b = bank(), bank(2)
        a.text = "CHQ PAID-123456"
        links, _, _ = reconcile([], [voucher(1, text="CHQ NO 12345")], [a, b])
        self.assertEqual([x[2] for x in links], ["review"] * 2)

    def test_same_day_duplicate_order(self):
        a, b = voucher(1), voucher(2)
        b.date = a.date
        for rows in ([a, b], [b, a]):
            _, errors, _ = reconcile([invoice()], rows, [bank()])
            self.assertEqual([e[1] for e in errors if e[2] == "duplicate"], ["V2"])

    def test_competing_group_deposits(self):
        a, b = voucher(1, 40000), voucher(2, 76000)
        b.date = a.date
        links, _, _ = reconcile([], [a, b], [bank(), bank(2)])
        self.assertEqual([x[2] for x in links], ["review"] * 4)

    def test_missing_or_mistyped_reference(self):
        for text in ("Receipt", "Inv 999"):
            links, _, _ = reconcile([invoice()], [voucher(1, text=text)], [bank()])
            self.assertEqual(links[-1][2:4], ("fuzzy", 0.85))
            self.assertTrue(links[-1][4])

    def test_separate_references_allow_repeated_amounts(self):
        lines = [bank(1), bank(2)]
        lines[0].text, lines[1].text = "INV-1", "INV-2"
        links, errors, paid = reconcile(
            [invoice(), invoice(2)], [voucher(1), voucher(2, text="Inv 2")], lines
        )
        self.assertFalse(errors)
        self.assertEqual(len(paid), 2)
        self.assertEqual(
            [(a.id, b.id) for a, b, *_ in links if b.source == "bank"],
            [("V1", "B1"), ("V2", "B2")],
        )

    def test_charge_journal_and_interest(self):
        fee, interest = voucher(1, -3000), voucher(2, 4000)
        a, b, c = bank(1, -1000), bank(2, -2000), bank(3, 4000)
        for row in [fee, interest, a, b, c]:
            row.party = ""
            row.kind = "charges" if row.amount < 0 else "interest"
        links, errors, _ = reconcile([], [fee, interest], [a, b, c])
        self.assertFalse(errors)
        self.assertEqual(
            {y.id: score for x, y, k, score, r in links},
            {"B1": 0.8, "B2": 0.8, "B3": 1.0},
        )

    def test_misposted_receipt_leaves_vendor_open(self):
        i, v, b = invoice(sign=-1), voucher(1, 117900), bank(1, -117900)
        links, errors, m = run_case([i], [v], [b])
        self.assertEqual(m["2026-10"]["payables_outstanding"], 1180)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0][3], 0.65)
        self.assertEqual([x[2] for x in errors], ["amount_mismatch"])
