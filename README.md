# Zenalyst Mini MIS

Run from the repository root with Python 3.9+ on macOS or Linux. The pipeline uses the standard library. The existing uv environment is optional for exploratory analysis.

```sh
./run --input Zenalyst_MIS_Assignment_Data --output output --rules 1_add_to_candidate_data_folder/bonus/rules_sample.md
open output/dashboard.html
python3 -m unittest discover -s tests
```

Use any equivalent input and output directories. Omit --rules for core scoring. Use a dedicated output folder. Each run replaces the database snapshot and report files. Keep company data and outputs private. The July test uses both original folders, compares links by pair, exceptions by record and type, all metrics and standard fields, and checks repeatability.

## Following a payment

1. Parse source dates, normalize Indian grouping and express inflows as positive paise. Resolve ledger and bank names against SAP by normalized prefix and sequence similarity. Identify operating expenses separately.
2. Exclude the later identical voucher within two days. Estimate the most common TDS rate per party from exact settlements among candidate rates. Use nearest rupee with ties to even. Default to 2% for sales and 0.1% for purchases without evidence.
3. Clear monthly charges against the journal, excluding a unique excess line. Match signed amounts within ten days, then same-day groups of up to four vouchers within four days of clearing. Allow small deductions on grouped receipts. Check individual differences up to the greater of ₹100 or 1%, and unique reversed entries. Attribute a shared fee to the first voucher for review.
4. Pair explicit instalments that together cover an invoice. Search eligible same-party invoices for a unique net total of up to four items. Use bank evidence for transcription errors. References strengthen confidence but never override conflicting totals. Keep ambiguous payments for review. A match group represents a voucher.
5. Calculate net sales and purchases by posting date, cash by bank date and invoice closure by final voucher date. Include opening invoices at gross until fully covered. Use statement closing balances directly. Pending clearances at the end of the input may resolve on the next run. Unreconciled totals cover bank lines in the selected month only.

## Bonus rule engine

With OPENAI_API_KEY exported, run the following from the repository root. Only the policy text is sent to the OpenAI API. Do not include confidential records or secrets in that text. API requests can incur charges. OPENAI_MODEL overrides gpt-4.1-mini. Without a key the application uses a limited local parser for the numbered sample format. Pass --offline to force that mode even if credentials exist.

```sh
./run --input Zenalyst_MIS_Assignment_Data --output output --rules 1_add_to_candidate_data_folder/bonus/rules_sample.md
```

To inspect a free-form policy before processing, substitute your own rules file for policy.md. The second command applies the reviewed decision table without network access.

```sh
plan=$(./run --rules policy.md --compile-only --output review)
cat "$plan"
./run --input Zenalyst_MIS_Assignment_Data --output output --plan "$plan"
```

Plans are keyed by compiler version, model and policy content. Changed rules reprocess the entire snapshot. Identical plans reuse the cache in the same output directory. Inspect rule_audit.jsonl for source IDs, amount basis, matched SAP documents, zero-based category rule index and flag names. Null category indexes use Other. Categories use first-match priority. Flag conditions run independently. Predicates support comparisons, string operations and all/any/not groups. No generated code is executed. Conflicts detected by the model produce a review file and halt processing. Identical conflicting category predicates and duplicate flag names are rejected locally. Review overlapping rules manually.

The local parser handles the supplied numbered template, label changes, simple amount thresholds and reference patterns. It assumes the same vendor industries and flag meanings. Use the API for other prose. The model supports category predicates, gross/net SAP amounts, reference formatting and flags. Entity resolution, date normalization, valid same-party references and cash direction remain fixed. Test the mocked API path without a key or data pack with python3 -m unittest discover -s tests -p 'test_bonus.py'. The July regression uses --offline.

### Gemini

Export MIS_PROVIDER=gemini and GEMINI_API_KEY to compile policies through Google instead. GEMINI_MODEL overrides gemini-3.1-flash-lite. Only use policies approved for external processing. The offline option disables both providers.
