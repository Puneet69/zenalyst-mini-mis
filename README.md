# Zenalyst Mini MIS Dashboard

Reconcile SAP invoices with Tally vouchers and bank transactions, then review monthly financial figures in a browser. Each match has a reason and confidence score. The optional rule engine turns a written policy into a reusable decision table for categorizing and flagging records.

[Quick start](#quick-start) · [Try synthetic data](#try-synthetic-data) · [Run tests](#run-tests) · [Change the rules](#change-the-rules) · [Test OpenAI and Gemini](#test-openai-and-gemini) · [Modify the code](#modify-the-code) · [Database design](docs/design.md)

## Quick start

**Requirements** — Git with repository access, Python 3.9+ with SQLite support, a POSIX shell on macOS or Linux, and a browser. On Windows use WSL. The core CLI and tests use the Python standard library. No package installation, database server or API key is needed for the offline examples. The optional development environment in `pyproject.toml` uses Python 3.12+ and includes tools such as pandas for exploration.

```sh
git clone https://github.com/Puneet69/zenalyst-mini-mis.git
cd zenalyst-mini-mis
python3 -c 'import sys, sqlite3; print(sys.version, sqlite3.sqlite_version)'
./run --help
```

If you received the project as a ZIP, extract it and open the directory containing `run` and `README.md`. Skip the clone step. If extraction removed executable permissions, use `sh run` in place of `./run`.

Run commands from the repository root. The assignment data and answer keys are distributed separately. If you have the supplied data pack, set the path to the directory containing the three CSVs. Adjust the example path for your machine.

```sh
export MIS_INPUT="$HOME/Downloads/Zenalyst_MIS_Assignment_Data"
./run --input "$MIS_INPUT" --output output/core
```

Open `output/core/dashboard.html` in a browser. On macOS run `open output/core/dashboard.html`. On Linux use `xdg-open output/core/dashboard.html`. Select a month to see its figures, top vendors and exceptions. The trend shows all months. No web server is required.

For the supplied July–September pack, the run reports **1,179 invoices, 785 vouchers, 981 bank lines, 1,830 links and 18 exceptions**. Counts change with new input. For October, pass the complete extended pack including prior open invoices to the same command and use a fresh output directory.

## Try synthetic data

This example works without private files or network access. It creates a ₹1,180 sale and a ₹1,160 receipt after ₹20 TDS. The bank credits the account one day later. Run it in a fresh temporary directory as shown.

```sh
demo=$(mktemp -d)
cat > "$demo/sap_invoices.csv" <<'CSV'
Posting Date,Document No,Document Type,Customer/Vendor ID,Customer/Vendor Name,Reference,Net Amount,GST Amount,Gross Amount,Due Date
01.10.2026,900001,Sales,C001,Orchid Builders,INV-101,1000.00,180.00,1180.00,31.10.2026
CSV
cat > "$demo/tally_vouchers.csv" <<'CSV'
Date,Voucher Type,Voucher No,Party Ledger,Narration,Debit,Credit
2-Oct-26,Receipt,RCT-001,Orchid Builders,Against Inv 101,1160.00,
CSV
cat > "$demo/bank_statement.csv" <<'CSV'
Txn Date,Value Date,Description,Ref / Cheque No,Debit,Credit,Balance,Txn ID
03/10/2026,03/10/2026,NEFT CR-REF001-ORCHID BUILDERS INV-101,REF001,,1160.00,1160.00,B001
CSV
./run --input "$demo" --output output/demo
cat output/demo/matches.csv
cat output/demo/mis_summary.json
```

Expect two links, zero exceptions, ₹1,000 revenue, ₹1,160 net cash flow and zero outstanding receivables. To test a discrepancy, edit the bank credit and balance in the temporary CSV to 1150.00, rerun with `--output output/discrepancy` and inspect `exceptions.csv` for an amount mismatch on RCT-001.

### Bring your own data

Use the filenames, UTF-8 headers and **column order** above. The reader uses column positions. Keep one unique, nonempty ID per source record. Use `Sales` or `Purchase` in SAP. Tally debit and bank credit represent inflows. Quote amounts containing grouping commas. ISO dates such as `2026-10-03` also work. Include statement balances and keep same-day bank lines in statement order. The optional `opening_balances.json` provides `as_of` (ISO date), `tally_bank_ledger_opening_balance` and `bank_statement_opening_balance` in rupees. The month containing `as_of` starts reporting. Earlier open invoices affect outstanding balances only. Without that date, reporting starts at the earliest SAP, Tally or bank month. Gross must equal net plus GST to the paise. Supplied due and value dates are validated. Equal net vendor totals are ordered by vendor name. The bridge infers the initial bank balance from the first statement line and assumes the books agreed. A missing statement carries forward a known balance or displays Unknown.

The default run processes a complete snapshot. Keep the originals unchanged and use separate output directories for comparisons. Reusing a directory replaces core outputs and the SQLite snapshot. Older optional artifacts can remain there.

## Explore the dashboard

- **Overview** displays the nine measures and cumulative bank reconciliation. Click a monthly bar to change period. Expand the trends or adjustments for details.
- **Reconciliation** counts unique bank lines cleared by month end. Its link table includes both sides of cross-month clearing, so link counts cannot be divided by the number of invoices to calculate the rate. Choose a score or match type and open an ID to trace connected items.
- **Exceptions** shows signed amounts and grouped adjustments. Select an ID to record a note or approve a specific bank candidate on an ambiguous Tally voucher. Local storage is browser-dependent. Export decisions before leaving. Decisions do not change balances until explicitly applied.
- **AI rules** shows standardized rows, active configuration, category counts, flags and the last 25 runs in the output database. The payment logic works without this optional layer.

All sections support sorting, search, exact date filtering and filtered downloads. A transaction link matches either endpoint date within the selected month. Click a score bar to filter links, then open a record ID with Enter to inspect the evidence. Escape closes the dialog. The confidence guide explains all five score bands. The exception queue compares signed book and bank group totals through month end. Saving a decision retains active filters. The flag selector matches individual flags even when multiple flags apply.

Export CSV includes the filtered result across all pages. Full report buttons include every month. Narrow screens keep wide tables scrollable inside the results area. The browser workflow captures synthetic screenshots at 1440, 390 and 320 pixels in Chromium and WebKit under the Synthetic-dashboard-screenshots artifact.

The standalone page embeds sensitive transaction-level data. Distribute only to authorized reviewers. Browser CSV exports escape spreadsheet formula prefixes. Treat machine-readable CLI exports as untrusted text when opening third-party data in spreadsheets.

## Inspect the results

| File | What to check |
| --- | --- |
| `matches.csv` | SAP → Tally and Tally → bank pairs, grouped by voucher, with type, confidence and reason |
| `exceptions.csv` | Source ID, exception type and follow-up note for duplicates, missing links, amount differences or uncertain allocations |
| `allocations.csv` | Amount applied to each invoice by each voucher |
| `bank_reconciliation.csv` | Opening balances, closing book balance, cumulative adjustments, bank balance and unexplained residual |
| `adjustments.csv` | Signed corrections by period and connected records, including in-transit and unbooked items |
| `mis_summary.json` | Monthly figures keyed by year and month, with monetary values in rupees |
| `dashboard.html` | Standalone view of the same summary and exceptions |
| `mis.sqlite` | Raw rows, parties, normalized source tables, matches, exceptions and standardized records |
| `standard_records.csv` | One row per normalized source record when a policy or plan is applied |
| `rule_audit.jsonl` | Standard fields, plan name, amount basis, invoice evidence and zero-based category and flag indices |

For example, inspect exceptions without installing a database client.

```sh
python3 - <<'PY'
import sqlite3
with sqlite3.connect("file:output/core/mis.sqlite?mode=ro", uri=True) as db:
    for row in db.execute("SELECT exception_type, COUNT(*) FROM exceptions GROUP BY exception_type"):
        print(*row)
PY
```

### Apply decisions or update an existing snapshot

Run the first command only with a decisions file exported from the same input. Use the second with a folder containing one or more original-format CSVs of additions and corrections. Keep the same output directory for updates. Include your rules again when standardized output is needed.

```sh
./run --input "$MIS_INPUT" --output output/reviewed --decisions "$HOME/Downloads/decisions.json"
./run --input /path/to/updates --output output/reviewed --incremental
```

The import rejects stale decision fingerprints. Existing decisions remain in history. Recheck decisions when inputs change. Each update merges rows by source ID, then recomputes dependent links. Use a full snapshot for deletions. Keep one writer per directory.

## Run tests

**Optional developer tools** — With uv and Python 3.12+, run `uv sync --locked` to install the development environment. Run `uv run scripts/explore_data.py "$MIS_INPUT"` to inspect missing fields and duplicate counts locally, or `uv run ruff format --check scripts/explore_data.py` to check formatting. These tools are optional for the standard-library CLI.


**Without the assignment pack** — run the rule-engine tests. These use simulated provider responses and require no API credit. Use a clean shell or unset the provider override before running the suite.

```sh
unset MIS_PROVIDER
python3 -m unittest discover -s tests -p 'test_bonus.py' -v
python3 -m unittest discover -s tests -p 'test_gemini.py' -v
python3 -m unittest discover -s tests -p 'test_provider_scenarios.py' -v
```

**Full regression suite** — use the original evaluation pack. `MIS_INPUT` must contain the three CSVs and `answer_key_july/`. `MIS_BONUS` must contain `rules_sample.md` and `expected_july_standard_records.csv`. The test harness reads these environment variables. For normal CLI runs pass the input path explicitly.

```sh
export MIS_INPUT="$HOME/Downloads/Zenalyst_MIS_Assignment_Data"
export MIS_BONUS="$HOME/Downloads/1_add_to_candidate_data_folder/bonus"
unset MIS_PROVIDER
python3 -m unittest discover -s tests -v
```

The tests cover cache reuse, provider requests, validation, reviewed plans, changed policies and the July regression. The latter compares 591 link pairs with match types and confidence, five exception classifications, the complete monthly summary and 874 standardized records against the supplied answers. It repeats the run to check stable matches. These checks do not establish accuracy on unseen months or live model responses.

To run just the changed-policy test, use the same exported paths and run `python3 -m unittest discover -s tests -p 'test_july.py' -k policy_revision -v`. It changes the category label, threshold, flag name and reference formats in a temporary copy.

### Independent checks and recording

The following runs a three-month fictional example, independently recomputes figures using SQL, and exercises the embedded JS with a simulated document. Node 22 is optional for dashboard testing. Use the same verification commands with `output/core` or `output/bonus` to inspect the real run.

```sh
python3 scripts/demo.py
./run --input output/example --output output/browser --plan output/example/plan.json
python3 scripts/verify.py output/browser
node scripts/check-dashboard.cjs output/browser
```

[GitHub Actions](../../actions) runs synthetic Python tests plus Chromium and WebKit browser checks at desktop and phone widths. The browser job records a silent demonstration using synthetic rows only. To reproduce locally, install Playwright in a disposable checkout with `npm install --no-save playwright`, run `npx playwright install chromium webkit`, then `node scripts/browser.cjs` after generating the example. Video files go to `output/video/`. WebKit coverage does not certify a particular Safari release.

## Change the rules

Rules affect standardized records. The reconciliation links and MIS calculations are independent of them.

### Offline policy and review

With the two paths set above, apply the supplied numbered template locally. To try variations, copy the Markdown file and change labels, simple amount thresholds or reference patterns while preserving its structure. The local parser assumes the template's vendor industries and flag meanings.

```sh
./run --input "$MIS_INPUT" --output output/bonus --offline --rules "$MIS_BONUS/rules_sample.md"
plan=$(./run --offline --compile-only --rules "$MIS_BONUS/rules_sample.md" --output output/review)
cat "$plan"
cp "$plan" output/review/custom.json
./run --input "$MIS_INPUT" --output output/custom --plan output/review/custom.json
```

Edit `custom.json` and rerun the last command to try an exact change without an API call. For example, a flag entry `["large", ["amount", "ge", 500000]]` includes ₹5,00,000. Change `ge` to `gt` to exclude that boundary. Compare the two `standard_records.csv` files. Use either `--rules` or `--plan` per run.

### Test OpenAI and Gemini

Run these commands from the repository root in a terminal on macOS, Linux or WSL. Python 3.9+ is enough. You can test either provider independently. No assignment files or edits to Python code are needed.

**First, check both integrations without a key.** This uses simulated HTTP responses for three policies per provider and tests missing keys, timeouts and quota errors. It uses no API credit.

```sh
python3 -m unittest discover -s tests -p 'test_provider_scenarios.py' -v
```

**For live tests**, create your own key for the provider you want to try. You need internet access, model access and available API quota. Each successful block makes three requests, which may incur charges. Running both makes six. Only synthetic policy text and compiler instructions are sent. The synthetic transactions stay local.

Paste a block into your terminal, then enter the key at the hidden prompt. The parentheses scope the key to that block. Keep keys out of source files, screenshots, shell history and commits. The CLI reads exported environment variables and does not load `.env` automatically.

#### OpenAI

Create a project key on the [OpenAI API keys page](https://platform.openai.com/api-keys).

```sh
(
  export MIS_PROVIDER=openai
  OPENAI_API_KEY=$(python3 -c 'from getpass import getpass; print(getpass("OpenAI API key: "))') || exit 1
  export OPENAI_API_KEY
  python3 scripts/test_live.py
)
```

#### Gemini

Create a key in [Google AI Studio](https://aistudio.google.com/api-keys).

```sh
(
  export MIS_PROVIDER=gemini
  GEMINI_API_KEY=$(python3 -c 'from getpass import getpass; print(getpass("Gemini API key: "))') || exit 1
  export GEMINI_API_KEY
  python3 scripts/test_live.py
)
```

#### Check the result

Each live run starts with an empty temporary cache. A successful run prints all three lines and exits with status zero.

```text
Case 1 passed
Case 2 passed
Case 3 passed
```

The cases check category overrides and gross amounts, net amounts with custom references and a strict threshold, then multiple flags on one record. Each case also checks that local replay gives identical results. A mismatch identifies the case, record and field. A missing key stops the live checker.

| Provider | Selector | Key variable | Optional model variable | Code default |
| --- | --- | --- | --- | --- |
| OpenAI | `MIS_PROVIDER=openai` | `OPENAI_API_KEY` | `OPENAI_MODEL` | `gpt-4.1-mini` |
| Gemini | `MIS_PROVIDER=gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL` | `gemini-3.1-flash-lite` |

If your project uses a different model, export the corresponding model variable inside the block before running the test. For HTTP 401 or 403, check the key, project and model permissions. For HTTP 429, check rate limits and quota. For a connection failure, check internet access and DNS. The [compiler](src/zenalyst_mis/rules/compiler.py) selects the provider and model. The [live checker](scripts/test_live.py) contains the expected results.

#### Apply a policy to your own input

Set `MIS_INPUT` as described in Quick start. To reuse the hidden prompt, replace the line `python3 scripts/test_live.py` inside either block with the commands below. Alternatively, export the selector and key through your secret manager before running them. Only use policy text approved for the selected provider. The normal CLI can fall back to the limited local parser without an OpenAI key. Gemini requires its key. Use `--offline` for the numbered template.

```sh
mkdir -p output/policy
cat > output/policy/example.md <<'POLICY'
Use gross SAP amounts. Categorize every incoming record as Inflow and every outgoing record as Outflow. Keep original valid references separated by semicolons. Flag amounts of at least 500000 rupees as large.
POLICY
./run --input "$MIS_INPUT" --output output/live --rules output/policy/example.md
```

Inspect the generated `rules-*.json` and check that each row's category follows its direction and that `large` appears at or above the threshold. For review before applying a policy, use the compile-only workflow above without `--offline`.

The compiler caches plans by compiler version, provider, model and policy content in the output folder. Change the policy or use a fresh folder to force a new compilation. The engine validates the decision table, applies the first matching category and evaluates flags independently. It supports comparisons, string tests and nested `all`, `any` and `not` conditions. Explicit universal direction labels override generated category names. A null category index means no category matched. Use the indices in rule_audit.jsonl to find the category and flag conditions in the corresponding plan. Bank reference fields can supply explicit same-party bill or invoice references. A bare cheque ID in that field is insufficient. Review warnings and overlapping conditions before accepting results. Identity, dates and cash direction remain fixed.

## How reconciliation works

1. **Normalize.** Parse source-specific dates and amounts, store signed integer paise, and resolve party names using normalized prefixes and string similarity. Recognize operating entries such as payroll and charges separately.
2. **Identify duplicates and TDS.** Exclude the later identical voucher within two days, breaking same-day ties by voucher ID. Infer the most frequent supported TDS rate per party from observed settlements. Round withholding to whole rupees using ties to even. Defaults are 2% for sales and 0.1% for purchases where evidence is missing.
3. **Link the bank book.** Match monthly charge journals and individual signed amounts within ten days. Prioritize cheques and corroborated invoice references. Competing equally strong single links enter review. Within four days try full same-day totals and subsets of up to four when the daily pool has at most 35 entries. Check small differences and reversed entries. Competing groups and reversals go to review. Cheque evidence requires a complete number. A shared deduction is attributed to the first voucher for review.
4. **Allocate invoices.** Accumulate referenced instalments across months. Only vouchers in the invoice’s direction can support TDS inference or reduce its balance. Opposite-sign bank evidence can flag a possible reversal, but correcting a misposted voucher requires a source update. Use uniquely balancing pairs for missing partial references. Match explicit reference groups or search combinations of up to four eligible same-party invoices after TDS. Above 60 candidates, restrict the inference search to single totals. Ambiguous allocations require review. Unpaid invoices alone are not exceptions.
5. **Calculate month end.** Use net sales and purchases by posting date, cash by bank date, and full gross outstanding until the last settling voucher. Rank vendors by net purchases. Count unlinked bank lines for that month and sum their absolute amounts. Later data may resolve pending clearances.

### Confidence conventions

The score is an evidence band, not a probability. Match reasons name the supporting rule. A Tally voucher groups its invoice and bank links.

| Score | Interpretation |
| --- | --- |
| 1.00 | Confirmed invoice reference, unambiguous equal cash movement or approved bank selection |
| 0.85 | Inferred invoice settlement supported by party and TDS-adjusted evidence |
| 0.80 | Grouped cash movement, charge journal or amount discrepancy |
| 0.65 | Possible opposite-sign reversal |
| 0.50 | Competing candidates for review, excluded from settlement and clearing |

## Modify the code

| Change | Start here |
| --- | --- |
| Input layout, date parsing or party resolution | [Ingestion](src/zenalyst_mis/ingestion/__init__.py) |
| TDS rates, date windows, grouping limits or exception logic | [Reconciliation](src/zenalyst_mis/reconciliation/__init__.py) |
| Monthly measures and vendor ranking | [MIS](src/zenalyst_mis/mis/__init__.py) |
| Provider prompts, validation or offline parsing | [Compiler](src/zenalyst_mis/rules/compiler.py) and [local parser](src/zenalyst_mis/rules/local.py) |
| Apply rules, resolve references or audit flags | [Rule execution](src/zenalyst_mis/rules/__init__.py) |
| Storage and indexes | [SQLite implementation](src/zenalyst_mis/database/__init__.py) and [design note](docs/design.md) |
| CLI, exports or dashboard | [CLI](src/zenalyst_mis/cli.py) and [HTML template](src/zenalyst_mis/dashboard.html) |

For each change, add a small regression case under [tests](tests), run the suite and compare fresh outputs against a baseline. Edit the HTML template in `src`, then rerun the CLI to regenerate the dashboard.

## Troubleshooting

- **Missing CSV or answer key** — check that the supplied paths point directly to the required files. The core command needs just the three CSVs.
- **Permission denied on `./run`** — run `chmod +x run` after extracting a ZIP that dropped executable permissions.
- **Unsupported offline format** — use the numbered template, a reviewed JSON plan, or a configured live provider.
- **HTTP 429** — check the selected provider's rate limits and available quota before retrying. For local evaluation use the offline template or a saved plan.
- **Unexpected old results** — use a new output directory and confirm the command completed successfully before opening the dashboard.
