# Financial snapshot design

## Data and constraints

One output directory represents one client. The CLI validates each source before matching. An optional incremental batch merges on source and ID, so corrected rows replace their old values. It recomputes the full snapshot because one payment can change several close dates. A full replacement handles deletions. A staging directory isolates failed calculations. Each finished file replaces its predecessor independently. Run a single writer per directory.

SQLite retains the raw payload by (source, ID). SAP, Tally and bank tables use source IDs as primary keys, ISO dates, signed integer paise and foreign keys to parties. Indexes on (party, date, amount) support investigation by counterparty and date. In memory, party and transaction-kind groups reduce candidate scans. Bounded subset search limits combinatorial matching.

Matches are unique by both source/ID pairs. Save-time checks reject orphan endpoints. Allocations connect invoices and vouchers through foreign keys and store only positive paise. Aggregate checks prevent overspending either side. Unapplied amounts remain visible. Review candidates have no accounting effect. One exception per source ID prevents double counting.

## Audit and recovery

Each run records a fingerprint of the input, policy version, decisions and a compressed snapshot of inputs, links, exceptions and metrics. SQLite triggers reject direct updates and deletes on history, reviews and policies. They do not protect against database owners changing the schema. Duplicate imports add an audit run but no extra current financial records. A rule audit traces standardized fields to a plan, evidence and category index. Archive the database privately with appropriate access and retention controls.

## Scaling to 50 clients × one million transactions per month

For 50 million monthly rows, move from single-client SQLite to PostgreSQL with tenant-scoped keys, row policies and time partitions. Use bulk staging, hash-based change capture and incremental recomputation of affected parties and downstream closes. Index open items by tenant, party, direction and amount. Use indexed pair sums and a review queue for dense candidate pools. Serialize allocations per party and parallelize across independent partitions. Store immutable event deltas and periodic checkpoints instead of per-run copies. Publish versioned reports only after integrity checks. Replace the embedded dataset with server-side pagination. This is a scaling proposal, not a measured capacity claim.
