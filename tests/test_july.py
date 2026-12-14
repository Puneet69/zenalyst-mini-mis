import csv
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


def rows(path):
    with path.open() as f:
        return list(csv.reader(f))[1:]


@unittest.skipUnless(
    (
        Path(os.getenv("MIS_INPUT", "Zenalyst_MIS_Assignment_Data")) / "answer_key_july"
    ).is_dir()
    and Path(os.getenv("MIS_BONUS", "1_add_to_candidate_data_folder/bonus")).is_dir(),
    "External July fixtures required",
)
class July(unittest.TestCase):
    def test_pack(self):
        pack = Path(os.getenv("MIS_INPUT", "Zenalyst_MIS_Assignment_Data"))
        bonus = Path(os.getenv("MIS_BONUS", "1_add_to_candidate_data_folder/bonus"))
        key = pack / "answer_key_july"
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            cmd = [
                "./run",
                "--input",
                pack,
                "--output",
                out,
                "--offline",
                "--rules",
                bonus / "rules_sample.md",
            ]
            subprocess.run(cmd, check=True)
            before = (out / "matches.csv").read_bytes()
            subprocess.run(cmd, check=True)
            expected = rows(key / "matches.csv")
            scores = {
                tuple(x[1:5]): (x[5], float(x[6])) for x in rows(out / "matches.csv")
            }
            for x in expected:
                self.assertEqual(scores[tuple(x[1:5])], (x[5], float(x[6])))
            self.assertEqual(before, (out / "matches.csv").read_bytes())
            self.assertEqual(
                json.loads((key / "mis_summary.json").read_text())["2026-07"],
                json.loads((out / "mis_summary.json").read_text())["2026-07"],
            )
            standard = [
                r
                for r in rows(out / "standard_records.csv")
                if r[2].startswith("2026-07")
            ]
            self.assertCountEqual(
                standard, rows(bonus / "expected_july_standard_records.csv")
            )
            ids = {r[1] for r in standard}
            self.assertCountEqual(
                [
                    r[1:5]
                    for r in rows(out / "matches.csv")
                    if (r[1] == "tally" and r[2] in ids) or r[4] in ids
                ],
                [r[1:5] for r in rows(key / "matches.csv")],
            )
            self.assertCountEqual(
                [r[:3] for r in rows(out / "exceptions.csv") if r[1] in ids],
                [r[:3] for r in rows(key / "exceptions.csv")],
            )

    def test_policy_revision(self):
        bonus = Path(os.getenv("MIS_BONUS", "1_add_to_candidate_data_folder/bonus"))
        pack = Path(os.getenv("MIS_INPUT", "Zenalyst_MIS_Assignment_Data"))
        text = (
            (bonus / "rules_sample.md")
            .read_text()
            .replace('"Materials"', '"Supplies"')
            .replace("₹10,00,000 or more", "above ₹5,00,000")
            .replace('"high_value"', '"large"')
            .replace("INV- followed", "AR- followed")
            .replace("prefix/number/26-27", "prefix:number:26-27")
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            policy = out / "updated.md"
            policy.write_text(text)
            subprocess.run(
                [
                    "./run",
                    "--offline",
                    "--rules",
                    policy,
                    "--output",
                    out,
                    "--input",
                    pack,
                ],
                check=True,
            )
            baseline = out / "core"
            subprocess.run(["./run", "--input", pack, "--output", baseline], check=True)
            for name in (
                "matches.csv",
                "exceptions.csv",
                "allocations.csv",
                "mis_summary.json",
                "bank_reconciliation.csv",
                "adjustments.csv",
            ):
                self.assertEqual(
                    (baseline / name).read_bytes(), (out / name).read_bytes(), name
                )
            records = rows(out / "standard_records.csv")
            evidence = [
                json.loads(line)
                for line in (out / "rule_audit.jsonl").read_text().splitlines()
            ]
            self.assertEqual(len(records), len(evidence))
            for record, entry in zip(records, evidence):
                self.assertEqual(
                    record,
                    [
                        entry[k]
                        for k in (
                            "source",
                            "id",
                            "txn_date",
                            "party_id",
                            "direction",
                            "amount",
                            "category",
                            "reference",
                        )
                    ]
                    + [";".join(entry["flags"])],
                )

            self.assertTrue(any(r[6] == "Supplies" and ":" in r[7] for r in records))
            self.assertTrue(any(r[7].startswith("AR-") for r in records))
            for r in records:
                self.assertEqual("large" in r[8].split(";"), float(r[5]) > 500000)
