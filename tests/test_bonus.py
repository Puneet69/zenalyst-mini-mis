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

    @patch.dict(os.environ, {"OPENAI_API_KEY": "mock", "MIS_PROVIDER": "openai"})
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

    def test_multi_flags_and_date(self):
        plan = decision()
        plan["flags"].extend(
            [
                ["october", ["txn_date", "starts", "2026-10"]],
                ["small", ["amount", "lt", 500000]],
                ["first", ["all", ["day", "eq", 1], ["not", ["cheque", "eq", True]]]],
            ]
        )
        path = self.out / "custom.json"
        path.write_text(json.dumps(plan))
        self.assertEqual(
            standardize([self.vendor], [], [], None, self.out, reviewed=path)[0][-1],
            "first;october;priority",
        )

    @patch.dict(os.environ, {"MIS_PROVIDER": "openai", "OPENAI_API_KEY": "mock"})
    @patch("urllib.request.urlopen")
    def test_provider_failures(self, send):
        from urllib.error import HTTPError

        for error in [TimeoutError(), HTTPError("", 429, "", {}, None)]:
            send.side_effect = error
            with self.assertRaises((TimeoutError, ValueError)):
                compile_rules(self.file, self.out)
        send.side_effect = None
        send.return_value.__enter__.return_value.read.return_value = "invalid"
        with self.assertRaises(ValueError):
            compile_rules(self.file, self.out)
        self.assertFalse(list(self.out.glob("rules-*.json")))

    def test_plan_rejects_invalid_literals(self):
        for c in (
            ["amount", "ge", float("nan")],
            ["amount", "gt", float("inf")],
            ["day", "eq", 32],
            ["source", "eq", "unknown"],
            ["direction", "eq", "incoming"],
            ["missing", "gt", True],
            ["ref_count", "eq", -1],
        ):
            with self.subTest(condition=c), self.assertRaises(ValueError):
                validate({**decision(), "flags": [["bad", c]]})

    def test_reference_in_secondary_field_and_party_isolation(self):
        from dataclasses import replace

        path = self.out / "plan.json"
        path.write_text(json.dumps(decision()))
        line = replace(
            self.vendor,
            source="bank",
            id="b",
            text="Transfer",
            raw={"Ref / Cheque No": self.vendor.ref},
        )
        other = replace(line, party="V00001", id="c")
        rows = standardize(
            [self.vendor], [], [line, other], None, self.out, reviewed=path
        )
        self.assertEqual([r[7] for r in rows], ["26-27:ABC-786", "26-27:ABC-786", ""])

    def test_split_vendor_categories_and_audit(self):
        from dataclasses import replace

        second = replace(self.vendor, name="Silver Steel", party="V2", id="102")
        plan = decision()
        plan["categories"] = [
            ["Concrete", ["party_name", "contains", "CEMENT"]],
            ["Metal", ["party_name", "contains", "steel"]],
        ]
        plan["flags"] = [["bulk", ["amount", "ge", 500000]]]
        path = self.out / "reviewed.json"
        path.write_text(json.dumps(plan))
        rows = standardize([self.vendor, second], [], [], None, self.out, reviewed=path)
        self.assertEqual([r[6] for r in rows], ["Concrete", "Metal"])
        audit = [
            json.loads(line)
            for line in (self.out / "rule_audit.jsonl").read_text().splitlines()
        ]
        self.assertEqual([r["category_index"] for r in audit], [0, 1])
        self.assertEqual(audit[0]["flag_indices"], [0])
        self.assertEqual(audit[0]["direction"], "out")
        self.assertEqual(audit[0]["party_id"], "V99999")

    @patch("urllib.request.urlopen")
    def test_cache_isolation_replay_and_new_data(self, send):
        from dataclasses import replace

        plan = json.dumps(decision())
        response = send.return_value.__enter__.return_value
        for provider, model in [
            ("openai", "alpha"),
            ("openai", "beta"),
            ("gemini", "gemini-test"),
            ("openai", "alpha"),
        ]:
            response.read.return_value = json.dumps(
                {"choices": [{"message": {"content": plan}}]}
                if provider == "openai"
                else {"candidates": [{"content": {"parts": [{"text": plan}]}}]}
            )
            with patch.dict(
                os.environ,
                {
                    "MIS_PROVIDER": provider,
                    provider.upper() + "_MODEL": model,
                    provider.upper() + "_API_KEY": "mock",
                },
            ):
                first = standardize([self.vendor], [], [], self.file, self.out)
                second = standardize(
                    [self.vendor, replace(self.vendor, id="102", net=49999999)],
                    [],
                    [],
                    self.file,
                    self.out,
                )
                self.assertEqual(first, second[:1])
                self.assertEqual(second[1][-1], "")
        self.assertEqual(send.call_count, 3)
        self.assertEqual(len(list(self.out.glob("rules-*.json"))), 3)

    @patch("urllib.request.urlopen")
    def test_incomplete_responses_not_cached(self, send):
        for provider in ("gemini", "openai"):
            with patch.dict(
                os.environ,
                {"MIS_PROVIDER": provider, provider.upper() + "_API_KEY": "mock"},
            ):
                for bad in (
                    {},
                    {"choices": [], "candidates": []},
                    {
                        "choices": [{"message": {"content": None}}],
                        "candidates": [{"content": {"parts": None}}],
                    },
                ):
                    send.return_value.__enter__.return_value.read.return_value = (
                        json.dumps(bad)
                    )
                    with (
                        self.subTest(provider=provider, response=bad),
                        self.assertRaises(ValueError),
                    ):
                        compile_rules(self.file, self.out)
        self.assertFalse(list(self.out.glob("rules-*.json")))

    @patch("urllib.request.urlopen")
    def test_warning_requires_review(self, send):
        with patch.dict(
            os.environ, {"MIS_PROVIDER": "openai", "OPENAI_API_KEY": "mock"}
        ):
            plan = {**decision(), "warnings": ["Conflicting amounts"]}
            send.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"choices": [{"message": {"content": json.dumps(plan)}}]}
            )
            with self.assertRaises(ValueError):
                compile_rules(self.file, self.out)
        self.assertEqual(len(list(self.out.glob("review-*.json"))), 1)
        self.assertFalse(list(self.out.glob("rules-*.json")))
