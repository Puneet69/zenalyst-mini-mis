import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.ingestion import FILES, HEADERS


class Snapshot(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="test MIS ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.out = self.base / "reports"
        self.sap = "01.10.2026,1,Sales,C1,Oak,INV-101,1000,180,1180,01.11.2026"
        self.v = "2-Oct-26,Receipt,V1,Oak,Inv 101,1160,"
        self.b = "03/10/2026,03/10/2026,NEFT CR-X-OAK,REF,,1160,1160,B1"
        for source, row in zip(FILES, [self.sap, self.v, self.b]):
            self.write(source, row)

    def write(self, k, row):
        (self.base / FILES[k]).write_text(HEADERS[k] + "\n" + row + "\n")

    def call(self, *options, bad=False):
        result = subprocess.run(
            ["./run", "--input", self.base, "--output", self.out, *options],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode != 0, bad, result.stderr)

    def db(self):
        db = sqlite3.connect(self.out / "mis.sqlite")
        self.addCleanup(db.close)
        return db

    def test_incremental_correction(self):
        self.call()
        (self.base / FILES["sap"]).unlink()
        (self.base / FILES["tally"]).unlink()
        self.write("bank", self.b.replace("1160", "1150"))
        self.call("--incremental")
        db = self.db()
        self.assertEqual(db.execute("select count(*) from history").fetchone()[0], 2)
        self.assertEqual(db.execute("select count(*) from raw").fetchone()[0], 3)
        self.assertEqual(
            db.execute("select exception_type from exceptions").fetchone()[0],
            "amount_mismatch",
        )
        self.assertEqual(db.execute("pragma integrity_check").fetchone()[0], "ok")
        self.assertFalse(db.execute("pragma foreign_key_check").fetchall())
        baseline = (self.out / "mis_summary.json").read_bytes()
        self.write("sap", self.sap)
        self.write("tally", self.v)
        self.call()
        self.assertEqual(baseline, (self.out / "mis_summary.json").read_bytes())

    def test_bad_import_preserves_snapshot(self):
        self.call()
        before = (self.out / "mis.sqlite").read_bytes()
        for row in [
            self.sap.replace("01.10", "32.10"),
            self.sap.replace("1180", "1.2345"),
            self.sap + "\n" + self.sap.replace("Oak", "New"),
            self.sap.replace("1000", ""),
        ]:
            self.write("sap", row)
            self.call(bad=True)
            self.assertEqual(before, (self.out / "mis.sqlite").read_bytes())

    def test_approval_and_stale_review(self):
        self.write("bank", self.b + "\n" + self.b.replace("B1", "B2"))
        self.call()
        digest = self.db().execute("select run from history").fetchone()[0]
        review = self.base / "review.json"
        review.write_text(
            json.dumps(
                {
                    "snapshot": digest,
                    "decisions": [["tally", "V1", "Approve", "checked", "B2"]],
                }
            )
        )
        self.call("--decisions", review)
        self.assertEqual(
            self.db()
            .execute("select right_id from matches where left_source='tally'")
            .fetchone()[0],
            "B2",
        )
        self.write("bank", self.b)
        self.call("--decisions", review, bad=True)

    def test_missing_month(self):
        self.write("bank", "")
        (self.base / "opening_balances.json").write_text(
            json.dumps({"as_of": "2026-09-01", "bank_statement_opening_balance": 100})
        )
        self.call()
        summary = json.loads((self.out / "mis_summary.json").read_text())
        self.assertEqual(
            [v["closing_bank_balance"] for v in summary.values()], [100, 100]
        )

    def test_data_escaping(self):
        self.write("sap", self.sap.replace("Oak", "Oak</script>"))
        self.call()
        self.assertNotIn("Oak</script>", (self.out / "dashboard.html").read_text())

    def summary(self):
        return json.loads((self.out / "mis_summary.json").read_text())

    def test_invoice_before_first_cash_month(self):
        self.write("sap", self.sap.replace("01.10.", "01.09."))
        self.call()
        m = self.summary()
        self.assertEqual(m["2026-09"]["revenue"], 1000)
        self.assertEqual(m["2026-09"]["receivables_outstanding"], 1180)
        self.assertEqual(m["2026-10"]["receivables_outstanding"], 0)

    def test_year_boundary_and_opening_invoice(self):
        self.write("sap", self.sap.replace("01.10.2026", "01.11.2026"))
        self.write("tally", self.v.replace("2-Oct-26", "2-Jan-27"))
        self.write("bank", self.b.replace("03/10/2026", "03/01/2027"))
        (self.base / "opening_balances.json").write_text(
            json.dumps({"as_of": "2026-12-01", "bank_statement_opening_balance": 0})
        )
        self.call()
        m = self.summary()
        self.assertEqual(list(m), ["2026-12", "2027-01"])
        self.assertEqual(m["2026-12"]["revenue"], 0)
        self.assertEqual(m["2026-12"]["receivables_outstanding"], 1180)
        self.assertEqual(m["2027-01"]["receivables_outstanding"], 0)

    def test_invalid_opening_does_not_replace_reports(self):
        self.call()
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        for bad in [
            {"as_of": "2026-02-30"},
            {"bank_statement_opening_balance": ""},
            {"bank_statement_opening_balance": 1.234},
        ]:
            (self.base / "opening_balances.json").write_text(json.dumps(bad))
            self.call(bad=True)
            self.assertEqual(
                before, {p.name: p.read_bytes() for p in self.out.iterdir()}
            )

    def test_gross_mismatch_and_secondary_dates(self):
        for source, row in [
            ("sap", self.sap.replace("1180", "1181")),
            ("sap", self.sap.replace("01.11", "31.11")),
            ("bank", self.b.replace(",03/10", ",32/10")),
        ]:
            self.write(source, row)
            self.call(bad=True)
            self.write(source, self.sap if source == "sap" else self.b)

    def test_indian_grouping_and_invalid_header(self):
        self.write(
            "sap", self.sap.replace("1000,180,1180", '"1,00,000","18,000","1,18,000"')
        )
        self.call()
        self.assertEqual(self.summary()["2026-10"]["revenue"], 100000)
        f = self.base / FILES["sap"]
        f.write_text(
            f.read_text().replace("Net Amount,GST Amount", "GST Amount,Net Amount")
        )
        self.call(bad=True)

    def test_vendor_ties_are_stable(self):
        rows = [
            f"01.10.2026,{n},Purchase,V{n},{name},P-{n},1000,180,1180,01.11.2026"
            for n, name in enumerate("FEDCBA")
        ]
        for group in (rows, rows[::-1]):
            self.write("sap", "\n".join(group))
            self.call()
            m = self.summary()["2026-10"]
            self.assertEqual(m["expenses"], 6000)
            self.assertEqual([x["vendor"] for x in m["top_5_vendors"]], list("ABCDE"))

    def test_bank_before_voucher_is_open_at_month_end(self):
        self.write("bank", self.b.replace("03/10", "30/09"))
        self.call()
        m = self.summary()["2026-09"]
        self.assertEqual((m["unreconciled_count"], m["unreconciled_amount"]), (1, 1160))

    def test_reimport_retains_history_without_duplicate_money(self):
        self.call()
        expected = {p.name: p.read_bytes() for p in self.out.glob("*.csv")}
        self.call("--incremental")
        self.assertEqual(
            expected, {p.name: p.read_bytes() for p in self.out.glob("*.csv")}
        )
        db = self.db()
        self.assertEqual(
            db.execute("select count(*),count(distinct run) from history").fetchone(),
            (2, 1),
        )
        self.assertEqual(db.execute("select count(*) from raw").fetchone()[0], 3)

    def test_history_blocks_edits_and_deletes(self):
        self.call()
        db = self.db()
        for sql in ("UPDATE history SET run='changed'", "DELETE FROM history"):
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(sql)

    def test_verifier_rejects_edited_export(self):
        self.call()
        cmd = [sys.executable, "scripts/verify.py", self.out]
        subprocess.run(cmd, check=True, capture_output=True)
        for f in ["matches.csv", "allocations.csv", "bank_reconciliation.csv"]:
            path = self.out / f
            original = path.read_bytes()
            path.write_bytes(original.splitlines(keepends=True)[0])
            self.assertNotEqual(
                subprocess.run(cmd, capture_output=True).returncode, 0, f
            )
            path.write_bytes(original)

    def test_rejected_incremental_batch_preserves_all_files(self):
        self.call()
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.write("bank", self.b + "\n" + self.b.replace("1160", "1150"))
        self.call("--incremental", bad=True)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})
