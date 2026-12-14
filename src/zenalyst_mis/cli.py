import argparse
import csv
import json
from pathlib import Path

from .database import save
from .ingestion import load
from .mis import report
from .reconciliation import reconcile
from .rules import compile_rules, standardize


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, default=Path("Zenalyst_MIS_Assignment_Data"))
    p.add_argument("--output", type=Path, default=Path("output"))
    p.add_argument("--rules", type=Path)
    p.add_argument(
        "--offline", action="store_true", help="Use only the numbered rules parser"
    )
    p.add_argument(
        "--compile-only",
        action="store_true",
        help="Review the plan before processing data",
    )
    p.add_argument("--plan", type=Path, help="Apply a reviewed JSON plan locally")
    args = p.parse_args()
    if args.plan and args.rules:
        p.error("Choose --plan or --rules")
    if args.compile_only and not args.rules:
        p.error("--compile-only requires --rules")
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    if args.compile_only:
        print(compile_rules(args.rules, out, args.offline)[1])
        return
    groups = load(args.input)
    s, t, b = groups
    links, errors, settled = reconcile(*groups)
    months = report(*groups, links, settled)
    ids = {v: f"M{k:05}" for k, v in enumerate(t, 1)}
    matches = [
        (ids[a if a.source == "tally" else z], a.source, a.id, z.source, z.id, *rest)
        for a, z, *rest in links
    ]

    def write(name, header, rows):
        with (out / name).open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(header.split())
            w.writerows(rows)

    write(
        "matches.csv",
        "match_id left_source left_id right_source right_id match_type confidence reason",
        matches,
    )
    write("exceptions.csv", "source record_id exception_type note", errors)
    (out / "mis_summary.json").write_text(json.dumps(months, indent=2))
    standard = []
    if args.rules or args.plan:
        standard = standardize(s, t, b, args.rules, out, args.offline, args.plan)
        write(
            "standard_records.csv",
            "source source_id txn_date party_id direction amount category reference flags",
            standard,
        )
    save(out / "mis.sqlite", groups, matches, errors, standard)
    dates = {(x.source, x.id): x.month for x in t + b}
    payload = json.dumps([months, [[dates[e[:2]], *e] for e in errors]]).replace(
        "<", "\\u003c"
    )
    (out / "dashboard.html").write_text(
        Path(__file__)
        .with_name("dashboard.html")
        .read_text()
        .replace("__DATA__", payload)
    )
    print(
        f"{len(s)} invoices · {len(t)} vouchers · {len(b)} bank lines · {len(matches)} links · {len(errors)} exceptions"
    )
    print((out / "dashboard.html").resolve())


if __name__ == "__main__":
    main()
