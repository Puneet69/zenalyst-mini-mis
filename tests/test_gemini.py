import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zenalyst_mis.rules import compile_rules


class Gemini(unittest.TestCase):
    @patch.dict(
        os.environ,
        {
            "MIS_PROVIDER": "gemini",
            "GEMINI_API_KEY": "mock",
            "OPENAI_API_KEY": "unused",
        },
    )
    @patch("urllib.request.urlopen")
    def test_gemini(self, send):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            f = out / "example.md"
            f.write_text("Label all records Test")
            plan = {
                "categories": [["Test", True]],
                "flags": [],
                "customer": "{original}",
                "vendor": "{original}",
                "separator": ";",
                "sap_amount": "gross",
                "warnings": [],
            }
            send.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"candidates": [{"content": {"parts": [{"text": json.dumps(plan)}]}}]}
            )
            for _ in range(2):
                self.assertEqual(compile_rules(f, out)[0], plan)
            send.assert_called_once()
            req = send.call_args.args[0]
            self.assertEqual(req.host, "generativelanguage.googleapis.com")
            self.assertEqual(req.get_header("X-goog-api-key"), "mock")
            self.assertNotIn("mock", req.full_url)
            self.assertFalse(req.has_header("Authorization"))

    def test_direction_policy_overrides_invented_labels(self):
        from zenalyst_mis.rules.compiler import enforce_policy

        policy = 'Classify all outgoing transactions as "Expenses" and all incoming transactions as "Cash received".'
        result = enforce_policy(policy, {"categories": [["Sale", True]], "flags": []})
        self.assertEqual(
            result["categories"],
            [
                ["Cash received", ["direction", "eq", "in"]],
                ["Expenses", ["direction", "eq", "out"]],
            ],
        )
        with self.assertRaises(ValueError):
            enforce_policy(policy + " " + policy, {})
