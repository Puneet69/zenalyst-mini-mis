"""Cross-check exported monthly figures using independent SQL over the stored rows."""

import csv
import json
import sqlite3
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path


def verify(out):
    def rows(name):
        with (out / name).open() as f:
            return list(csv.DictReader(f))

    def money(value):
        return int(Decimal(str(value)) * 100)

    db = sqlite3.connect((out / "mis.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    assert db.execute("pragma integrity_check").fetchone() == ("ok",)
    assert not db.execute("pragma foreign_key_check").fetchall()
    scalar = lambda sql, args=(): db.execute(sql, args).fetchone()[0]
    for table in ("matches", "exceptions"):
        assert scalar("SELECT count(*) FROM " + table) == len(rows(table + ".csv"))
    assert not scalar(
        "SELECT count(*) FROM matches WHERE confidence NOT BETWEEN 0 AND 1 OR reason=''"
    )
    for table in ("bank", "tally"):
        assert not scalar(
            f"""SELECT count(*) FROM {table} a WHERE NOT EXISTS
   (SELECT 1 FROM exceptions e WHERE e.source=? AND e.record_id=a.id)
   AND NOT EXISTS (SELECT 1 FROM matches m WHERE (m.left_source=? AND m.left_id=a.id) OR (m.right_source=? AND m.right_id=a.id))""",
            (table, table, table),
        )
    if (out / "standard_records.csv").exists():
        ids = Counter(
            (r["source"], r["source_id"]) for r in rows("standard_records.csv")
        )
        assert ids == Counter(db.execute("select source,id from raw"))
        assert ids == Counter(
            (r["source"], r["id"])
            for r in map(
                json.loads, (out / "rule_audit.jsonl").read_text().splitlines()
            )
        )
    for m, x in json.loads((out / "mis_summary.json").read_text()).items():
        for sign, k, ar in [
            (">", "revenue", "receivables_outstanding"),
            ("<", "expenses", "payables_outstanding"),
        ]:
            assert money(x[k]) == scalar(
                f"SELECT coalesce(sum(net_paise),0) FROM sap WHERE signed_paise{sign}0 AND substr(txn_date,1,7)=?",
                (m,),
            ), (m, k)
            assert money(x[ar]) == scalar(
                f"""SELECT coalesce(sum(abs(signed_paise)),0) FROM sap s
   WHERE signed_paise{sign}0 AND substr(txn_date,1,7)<=? AND due_paise>
   (SELECT coalesce(sum(a.paise),0) FROM allocations a JOIN tally t ON t.id=a.voucher WHERE a.invoice=s.id AND substr(t.txn_date,1,7)<=?)""",
                (m, m),
            ), (m, ar)
        vendors = db.execute(
            """SELECT p.name,sum(s.net_paise) FROM sap s JOIN parties p ON p.id=s.party
   WHERE s.signed_paise<0 AND substr(s.txn_date,1,7)=? GROUP BY p.name ORDER BY sum(s.net_paise) DESC,min(s.rowid) LIMIT 5""",
            (m,),
        ).fetchall()
        assert vendors == [
            (r["vendor"], money(r["net_amount"])) for r in x["top_5_vendors"]
        ], (m, vendors)
        assert scalar(
            "SELECT coalesce(sum(signed_paise),0) FROM bank WHERE substr(txn_date,1,7)=?",
            (m,),
        ) == money(x["net_cash_flow"])
        line = db.execute(
            "SELECT payload FROM raw JOIN bank USING(id) WHERE source='bank' AND substr(txn_date,1,7)<=? ORDER BY txn_date DESC,bank.rowid DESC LIMIT 1",
            (m,),
        ).fetchone()
        if line:
            assert money(json.loads(line[0])["Balance"].replace(",", "")) == money(
                x["closing_bank_balance"]
            )
        unmatched = db.execute(
            """SELECT count(*),coalesce(sum(abs(b.signed_paise)),0) FROM bank b WHERE substr(b.txn_date,1,7)=? AND NOT EXISTS
  (SELECT 1 FROM matches l JOIN tally t ON t.id=l.left_id WHERE l.right_source='bank' AND l.right_id=b.id AND l.match_type!='review' AND substr(t.txn_date,1,7)<=?)""",
            (m, m),
        ).fetchone()
        assert unmatched == (x["unreconciled_count"], money(x["unreconciled_amount"]))
        print(m, "financial checks passed")
    for r in rows("bank_reconciliation.csv"):
        if r["residual"]:
            assert money(r["residual"]) == 0, r
    db.close()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
