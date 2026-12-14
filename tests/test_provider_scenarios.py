"""Exercise the live checker through fake HTTP responses. Never needs a key."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import test_live


def responses(provider):
    base = dict(
        categories=[["Entry", True]],
        flags=[],
        customer="{original}",
        vendor="{original}",
        separator=";",
        sap_amount="gross",
        warnings=[],
    )
    plans = [
        dict(
            base,
            categories=[
                [
                    "Stone",
                    [
                        "all",
                        ["source", "eq", "sap"],
                        ["party_name", "contains", "cement"],
                    ],
                ],
                ["Other", True],
            ],
        ),
        dict(
            base,
            sap_amount="net",
            customer="AR-{number}",
            vendor="{prefix}:{number}",
            flags=[["big", ["amount", "gt", 500000]]],
        ),
        dict(
            base,
            flags=[
                ["late", ["all", ["day", "ge", 10], ["amount", "ge", 500000]]],
                ["check", ["cheque", "eq", True]],
                ["missing", ["all", ["source", "eq", "bank"], ["missing", "eq", True]]],
            ],
        ),
    ]
    for plan in plans:
        text = json.dumps(plan)
        if provider == "gemini":
            data = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "ignored"},
                                {"text": text},
                            ]
                        }
                    }
                ]
            }
        else:
            data = {"choices": [{"message": {"content": text}}]}
        yield io.BytesIO(json.dumps(data).encode())


class ProviderScenarios(unittest.TestCase):
    def scenarios(self, provider):
        settings = {
            "MIS_PROVIDER": provider,
            provider.upper() + "_API_KEY": "synthetic-key",
        }
        with (
            patch.dict(os.environ, settings),
            patch("urllib.request.urlopen", side_effect=responses(provider)) as send,
            redirect_stdout(io.StringIO()) as log,
        ):
            test_live.run()
        self.assertEqual(log.getvalue().count("passed"), 3)
        self.assertEqual(send.call_count, 3)
        for call in send.call_args_list:
            req = call.args[0]
            self.assertNotIn("synthetic-key", req.full_url)
            for private in (
                b"Oak Properties",
                b"Oak Cement",
                b"654321",
                b"synthetic-key",
            ):
                self.assertNotIn(private, req.data)

    def test_gemini_three_simulated_policies(self):
        self.scenarios("gemini")

    def test_openai_three_simulated_policies(self):
        self.scenarios("openai")

    def test_no_live_claim_without_key(self):
        with (
            patch.dict(os.environ, {"MIS_PROVIDER": "openai", "OPENAI_API_KEY": " "}),
            patch("urllib.request.urlopen") as send,
        ):
            with self.assertRaises(SystemExit):
                test_live.run()
            send.assert_not_called()

    def test_quota_and_timeout_redaction(self):
        for provider in ("gemini", "openai"):
            for failure in (
                HTTPError("", 429, "private-detail", {}, None),
                TimeoutError("private-detail"),
            ):
                with (
                    patch.dict(
                        os.environ,
                        {
                            "MIS_PROVIDER": provider,
                            provider.upper() + "_API_KEY": "synthetic-key",
                        },
                    ),
                    patch("urllib.request.urlopen", side_effect=failure),
                ):
                    with self.assertRaises(ValueError) as error:
                        test_live.run()
                    self.assertNotIn("private-detail", str(error.exception))
                    self.assertNotIn("synthetic-key", str(error.exception))
