"""Apply validated decisions locally. No generated code runs here."""

import json
import operator
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .compiler import compile_rules, validate

OPS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "ge": operator.ge,
    "lt": operator.lt,
    "le": operator.le,
    "contains": operator.contains,
    "starts": str.startswith,
    "ends": str.endswith,
    "in": lambda a, b: a in b,
}


def fold(x):
    if isinstance(x, str):
        return x.casefold()
    if isinstance(x, list):
        return [fold(v) for v in x]
    if isinstance(x, float):
        return Decimal(str(x))
    return x


def matches(c, env):
    if isinstance(c, bool):
        return c
    if c[0] == "all":
        return all(matches(i, env) for i in c[1:])
    if c[0] == "any":
        return any(matches(i, env) for i in c[1:])
    if c[0] == "not":
        return not matches(c[1], env)
    field, op, v = c
    return OPS[op](fold(env[field]), fold(v))


def standardize(s, t, b, file, out, offline=False, reviewed=None):
    if reviewed:
        plan, path = validate(json.loads(reviewed.read_text())), reviewed
    else:
        plan, path = compile_rules(file, out, offline)
    names = {i.party: i.name for i in s}
    index = defaultdict(list)
    for i in s:
        parts = i.ref.split("/")
        vendor = len(parts) > 1
        number = parts[1] if vendor else i.ref.split("-")[-1]
        prefix = parts[0] if vendor else i.ref.split("-")[0]
        fmt = plan["vendor" if vendor else "customer"]
        formatted = fmt.format(
            number=number,
            prefix=prefix,
            year=parts[-1] if vendor else "",
            original=i.ref,
        )
        index[i.party, number].append((i, formatted, vendor))
    rows = []
    with (out / "rule_audit.jsonl").open("w") as audit:
        for x in s + t + b:
            party = x.party
            text = x.text.upper()
            primary_numbers = set(re.findall(r"\d+", text))
            # Do not interpret a numeric cheque ID as a second invoice.
            secondary = x.raw.get("Ref / Cheque No", "").upper()
            if x.source == "bank" and re.search(r"[A-Z]+[-/]\d+", secondary):
                text += " " + secondary
            refs = set()
            evidence = set()
            for num in set(re.findall(r"\d+", text)):
                for i, formatted, vendor in index[party, num]:
                    if x.source == "sap" and x != i:
                        continue
                    if (
                        x.source == "bank"
                        and num not in primary_numbers
                        and not re.search(
                            r"(?<!\w)" + re.escape(i.ref.upper()) + r"(?!\w)", secondary
                        )
                    ):
                        continue
                    if x.source == "tally" and vendor and i.ref.upper() not in text:
                        continue
                    evidence.add(i.id)
                    if formatted:
                        refs.add(formatted)
            reference = plan["separator"].join(sorted(refs))
            kind = x.kind or (
                "vendor"
                if party.startswith("V")
                else ("sale" if x.source == "sap" else "collection")
                if party
                else "other"
            )
            basis = plan["sap_amount"] if x.source == "sap" else "cash"
            amount = Decimal(abs(x.net if basis == "net" else x.amount)) / 100
            env = {
                "source": x.source,
                "source_id": x.id,
                "party_id": party,
                "party_name": names.get(party, ""),
                "direction": "in" if x.amount > 0 else "out",
                "text": text,
                "txn_date": x.date,
                "day": int(x.date[-2:]),
                "weekday": date.fromisoformat(x.date).strftime("%A"),
                "amount": amount,
                "kind": kind,
                "reference": reference,
                "ref_count": len(refs),
                "missing": bool(party and not refs and x.source != "sap"),
                "cheque": bool(re.search(r"CHQ PAID|CLG CR|CHQ NO|CHEQUE NO", text)),
                "voucher_type": x.raw.get("Voucher Type", ""),
            }
            rule = next(
                (j for j, (_, c) in enumerate(plan["categories"]) if matches(c, env)),
                None,
            )
            env["category"] = (
                plan["categories"][rule][0] if rule is not None else "Other"
            )
            flag_indices = [
                j for j, (_, c) in enumerate(plan["flags"]) if matches(c, env)
            ]
            flags = sorted(plan["flags"][j][0] for j in flag_indices)
            rows.append(
                (
                    x.source,
                    x.id,
                    x.date,
                    party,
                    env["direction"],
                    format(amount, ".2f"),
                    env["category"],
                    reference,
                    ";".join(flags),
                )
            )
            audit.write(
                json.dumps(
                    {
                        "source": x.source,
                        "id": x.id,
                        "plan": path.name,
                        "category_index": rule,
                        "flag_indices": flag_indices,
                        "txn_date": x.date,
                        "party_id": party,
                        "direction": env["direction"],
                        "reference": reference,
                        "category": env["category"],
                        "amount": format(amount, ".2f"),
                        "flags": flags,
                        "invoice_ids": sorted(evidence),
                        "amount_basis": basis,
                        "kind": kind,
                    }
                )
                + "\n"
            )
    return rows
