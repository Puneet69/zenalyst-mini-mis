# Release verification

## Reproduce locally

Run the README commands with the supplied input and bonus folders. The GitHub tests skip private fixtures. The local regression includes them. Test provider integrations with simulated responses by default. Live checks are opt-in and use artificial policy text.

| Check | Evidence |
| --- | --- |
| Baseline failures | Equal invoice totals, competing bank lines, three receipts, missing bank history and an invoice-only period each failed before the changes. All five regression cases now pass. |
| July | 591 pairs with matching confidence and type, 5 exception classifications, all MIS values and 874 standardized records agree with the supplied answers. |
| Three supplied months | 2,945 source rows, 1,830 links and 18 exceptions. The book-to-bank residual is zero in each month. |
| Data safety | Validation rejects conflicting IDs, invalid dates and malformed amounts. Re-import, correction, review fingerprint and rollback checks pass. |
| Policy | Numbered policy, edited policy, reviewed JSON, provider request mocks, cache reuse, malformed responses, conflicting instructions and multi-flag conditions are covered. |
| UI | Simulated document tests verify counts, navigation, searching, pagination, drill-down and export generation. CI exercises Chromium and WebKit on synthetic inputs. |

## Month-end and storage checks

Each of the three supplied month ends also matched all nine measures when later transactions were excluded. The verifier compares exported links, exceptions and allocated paise to SQLite and checks cumulative bank adjustments against the book and statement balances. Regression cases cover vendor ties, Indian currency grouping, a December opening invoice settled in January, rejected corrections, repeated imports, protected history and edited exports.

## Policy verification

The synthetic checker tests gross amounts and category overrides, net amounts with changed reference templates and a strict threshold, then overlapping cheque, missing-reference and date flags. Tests inject separate Gemini and OpenAI response formats. Each provider scenario makes three simulated requests, then reuses each plan locally. Real model interpretation and quota require a separate live run. The private fixture test compares every revised audit row with its CSV record and verifies that six core financial outputs remain unchanged.

## What remains unproven

Only July has authoritative answers. The SQL verification checks report consistency against normalized records and stored allocations. It cannot prove that every inferred allocation is economically correct. Monthly bridges can balance even if a transaction is classified incorrectly. Ambiguous groups require a reviewer. Live model responses depend on provider and quota. Treat synthetic tests as a reproducible demonstration, not a prediction of the hidden score.

## Review walkthrough

1. Run the three-month synthetic demo and inspect the CSVs. Explain why net sales exclude GST and why cash comes from the statement.
2. Trace a payment by ID. Compare a confirmed reference with an inferred amount match. Open a duplicate in the review queue.
3. Change one flag boundary from ge to gt in a copy of the reviewed plan. Regenerate in a separate directory. Confirm that classification changes do not affect MIS totals.
4. Run the three-instalment test with `python3 -m unittest discover -s tests -k three_parts -v`. Show how remaining paise reach zero only on the final payment.
5. Explain the role of per-party candidate sets, primary keys, history and tenant partitioning using the design note.
