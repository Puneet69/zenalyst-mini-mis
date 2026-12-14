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
