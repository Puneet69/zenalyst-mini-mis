import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.ingestion import Row
from zenalyst_mis.rules import compile_rules, standardize, validate


def decision():
    return {
        "categories": [["Building supplies", ["party_name", "contains", "cement"]]],
        "flags": [
            [
                "priority",
                [
                    "all",
                    ["amount", "ge", 500000],
                    ["category", "eq", "Building supplies"],
                ],
            ],
            ["batch", ["ref_count", "gt", 1]],
        ],
        "customer": "AR-{number}",
        "vendor": "{year}:{prefix}-{number}",
        "separator": "|",
        "sap_amount": "net",
        "warnings": [],
    }


class Rules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.file = self.out / "rules.md"
        self.file.write_text("Flag building supplies at five lakh as priority.")
        self.vendor = Row(
            "sap",
            "101",
            "2026-10-01",
            "Western Cement",
            "ABC/786/26-27",
            -59000000,
            {},
            "V99999",
            50000000,
            "ABC/786/26-27",
        )

    @patch.dict(os.environ, {"OPENAI_API_KEY": "mock"})
    @patch("urllib.request.urlopen")
    def test_model_compile_cache_and_change(self, send):
        response = send.return_value.__enter__.return_value
        response.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(decision())}}]}
        )
        for _ in range(2):
            rows = standardize([self.vendor], [], [], self.file, self.out)
            self.assertEqual(
                rows[0][5:],
                ("500000.00", "Building supplies", "26-27:ABC-786", "priority"),
            )
        self.assertEqual(send.call_count, 1)
        self.assertNotIn(b"Western Cement", send.call_args.args[0].data)
        self.file.write_text(
            "Flag building supplies strictly above five lakh as priority."
        )
        plan = decision()
        plan["flags"][0][1][1][1] = "gt"
        response.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(plan)}}]}
        )
        self.assertEqual(
            standardize([self.vendor], [], [], self.file, self.out)[0][-1], ""
        )
        self.assertEqual(send.call_count, 2)

    def test_reviewed_plan_multiple_refs(self):
        from dataclasses import replace

        path = self.out / "plan.json"
        path.write_text(json.dumps(decision()))
        second = replace(
            self.vendor, id="102", text="ABC/790/26-27", ref="ABC/790/26-27"
        )
        bank = replace(self.vendor, source="bank", id="T1", text="ABC 790 786 786 999")
        rows = standardize(
            [self.vendor, second], [], [bank], None, self.out, reviewed=path
        )
        self.assertEqual(
            rows[-1][-2:], ("26-27:ABC-786|26-27:ABC-790", "batch;priority")
        )

    def test_reject_unsafe_or_conflicting(self):
        for changes in [
            {"warnings": ["ambiguous"]},
            {"vendor": "{number.__class__}"},
            {"flags": [["bad", ["amount", "run", "something"]]]},
            {"categories": [["A", True], ["B", True]]},
        ]:
            with self.assertRaises(ValueError):
                validate({**decision(), **changes})

    def test_offline_cannot_guess_free_form(self):
        with self.assertRaises(ValueError):
            compile_rules(self.file, self.out, True)
