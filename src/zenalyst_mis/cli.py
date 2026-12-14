import argparse
import csv
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from .bridge import bridge
from .database import archive, save
from .ingestion import FILES, HEADERS, load, read_opening, checked
from .mis import report
from .reconciliation import reconcile
from .rules import compile_rules, standardize, validate


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def merged(folder, previous, work):
    """Merge keyed corrections into a private staging area, then recompute dependent links."""
    target = work / "inputs"
    target.mkdir()
    with sqlite3.connect(previous) as db:
        for source, name in FILES.items():
            rows = {
                k: json.loads(v)
                for k, v in db.execute(
                    "select id,payload from raw where source=? order by rowid",
                    (source,),
                )
            }
            headers = HEADERS[source].split(",")
            if (folder / name).is_file():
                with (folder / name).open(encoding="utf-8-sig", newline="") as f:
                    reader = csv.DictReader(f)
                    if reader.fieldnames != headers:
                        raise ValueError("Invalid update header " + name)
                    updates = {}
                    for row in checked(reader, source):
                        key = row[
                            {
                                "sap": "Document No",
                                "bank": "Txn ID",
                                "tally": "Voucher No",
                            }[source]
                        ]
                        if key in updates and updates[key] != row:
                            raise ValueError(
                                f"{name} row {reader.line_num}: conflicting update {key}"
                            )
                        updates[key] = row
                    rows.update(updates)
            with (target / name).open("w", newline="") as f:
                writer = csv.DictWriter(f, headers)
                writer.writeheader()
                writer.writerows(rows.values())
        if (folder / "opening_balances.json").is_file():
            shutil.copy(folder / "opening_balances.json", target)
        else:
            import zlib

            payload = db.execute(
                "select snapshot from history order by seq desc limit 1"
            ).fetchone()
            (target / "opening_balances.json").write_text(
                json.dumps(json.loads(zlib.decompress(payload[0]))["opening"])
            )
    return target


def build(args, out, prior):
    folder = (
        merged(args.input, prior / "mis.sqlite", out)
        if args.incremental
        else args.input
    )
    opening_file = folder / "opening_balances.json"
    opening = read_opening(opening_file)
    groups = load(folder)
    s, t, b = groups
    rows = s + t + b
    index = {(x.source, x.id): x for x in rows}
    run = fingerprint([opening, [x.raw for x in rows]])
    decisions = []
    approvals = {}
    if args.decisions:
        review = json.loads(args.decisions.read_text())
        if review["snapshot"] != run:
            raise ValueError("Stale review. Export from this input snapshot.")
        for source, key, status, note, target in review["decisions"]:
            if (source, key) not in index or status not in (
                "Reviewed",
                "Investigate",
                "Approve",
            ):
                raise ValueError("Invalid review")
            if status == "Approve":
                if source != "tally" or ("bank", target) not in index:
                    raise ValueError("Invalid approval")
                approvals[key] = target
            decisions.append([source, key, status, note, target])
    links, errors, settled = reconcile(*groups, approvals)
    if not all(
        any(
            a.source == "tally" and a.id == v and y.id == bk and k != "review"
            for a, y, k, *_ in links
        )
        for v, bk in approvals.items()
    ):
        raise ValueError("Approval did not resolve a link")
    months = report(s, t, b, links, settled, opening)
    br, adjustments = bridge(t, b, links, errors, months, opening)
    ids = {v: f"M{k:05}" for k, v in enumerate(t, 1)}
    matches = [
        (ids[a if a.source == "tally" else z], a.source, a.id, z.source, z.id, *rest)
        for a, z, *rest in links
    ]

    def write(name, header, records):
        with (out / name).open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(header.split())
            w.writerows(records)

    write(
        "matches.csv",
        "match_id left_source left_id right_source right_id match_type confidence reason",
        matches,
    )
    write("exceptions.csv", "source record_id exception_type note", errors)
    write(
        "bank_reconciliation.csv",
        "month opening_book opening_bank closing_book adjustments closing_bank residual",
        [[m, *r] for m, r in br.items()],
    )
    write("adjustments.csv", "month item records signed_amount", adjustments)
    write(
        "allocations.csv",
        "invoice voucher allocated",
        [(i.id, v.id, a / 100) for (i, v), a in settled.allocations.items()],
    )
    (out / "mis_summary.json").write_text(json.dumps(months, indent=2))
    standard = []
    audit = []
    plan = None
    provider = "none"
    model = ""
    if args.rules or args.plan:
        if args.rules:
            provider = "local" if args.offline else os.getenv("MIS_PROVIDER", "openai")
            if provider == "openai" and not os.getenv("OPENAI_API_KEY"):
                provider = "local"
            if provider == "gemini":
                model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
            if provider == "openai":
                model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
            plan, path = compile_rules(args.rules, out, args.offline)
        else:
            provider = "reviewed"
            plan = validate(json.loads(args.plan.read_text()))
            path = out / "reviewed.json"
            path.write_text(json.dumps(plan, indent=2))
        standard = standardize(s, t, b, None, out, reviewed=path)
        write(
            "standard_records.csv",
            "source source_id txn_date party_id direction amount category reference flags",
            standard,
        )
        audit = [
            json.loads(line)
            for line in (out / "rule_audit.jsonl").read_text().splitlines()
        ]
    meta = {
        "provider": provider,
        "model": model,
        "policy": fingerprint(plan) if plan else "",
        "records": len(rows),
        "links": len(matches),
        "snapshot": run,
    }
    db = out / "mis.sqlite"
    if (prior / db.name).exists():
        shutil.copyfile(prior / db.name, db)
    save(db, groups, matches, errors, standard)
    history = archive(
        db,
        groups,
        settled,
        run,
        opening,
        meta,
        decisions,
        months,
        plan,
        matches,
        errors,
    )
    records = {
        x.source + "/" + x.id: [
            x.date,
            x.name,
            x.amount / 100,
            x.text,
            x.party,
            settled.unapplied.get(x, 0) / 100,
        ]
        for x in rows
    }
    evidence = [
        [settled.allocations.get((a, z), 0) / 100, a.date, z.date] for a, z, *_ in links
    ]
    payload = json.dumps(
        {
            "months": months,
            "bridge": br,
            "adjustments": adjustments,
            "records": records,
            "links": matches,
            "evidence": evidence,
            "errors": errors,
            "plan": plan,
            "history": history,
            "meta": meta,
            "standard": standard,
            "audit": audit,
            "decisions": decisions,
        },
        allow_nan=False,
    ).replace("<", "\\u003c")
    (out / "dashboard.html").write_text(
        Path(__file__)
        .with_name("dashboard.html")
        .read_text()
        .replace("__DATA__", payload)
    )
    return f"{len(s)} invoices · {len(t)} vouchers · {len(b)} bank lines · {len(matches)} links · {len(errors)} exceptions"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, default=Path("Zenalyst_MIS_Assignment_Data"))
    p.add_argument("--output", type=Path, default=Path("output"))
    group = p.add_mutually_exclusive_group()
    group.add_argument("--rules", type=Path)
    group.add_argument("--plan", type=Path)
    p.add_argument(
        "--decisions",
        type=Path,
        help="Apply reviewed bank selections from a dashboard export",
    )
    p.add_argument(
        "--incremental",
        action="store_true",
        help="Merge new or corrected rows into an existing run",
    )
    p.add_argument("--offline", action="store_true")
    p.add_argument("--compile-only", action="store_true")
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.compile_only:
        if not args.rules:
            p.error("--compile-only requires --rules")
        print(compile_rules(args.rules, out, args.offline)[1])
        return
    if args.incremental and (
        not (out / "mis.sqlite").exists() or not args.input.is_dir()
    ):
        p.error("Need an existing snapshot and update directory")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        for old in out.glob("rules-*.json"):
            shutil.copy(old, stage)
        try:
            message = build(args, stage, out)
        except Exception:
            for f in stage.glob("review-*.json"):
                os.replace(f, out / f.name)
            raise
        for f in stage.iterdir():
            if f.is_file():
                os.replace(f, out / f.name)
        for name in ("standard_records.csv", "rule_audit.jsonl", "reviewed.json"):
            if (
                not (args.rules or args.plan)
                and (out / name).is_file()
                and args.plan != out / name
            ):
                (out / name).unlink()
    print(message)
    print(out / "dashboard.html")


if __name__ == "__main__":
    main()
