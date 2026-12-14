from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations


def gap(a, b):
    return abs((date.fromisoformat(a.date) - date.fromisoformat(b.date)).days)


def subsets(rows, target, value, limit=4):
    for n in range(1, min(len(rows), limit) + 1):
        for group in combinations(rows, n):
            if sum(value(i) for i in group) == target:
                yield group


def net_cash(i, rate):
    # Basis points on pre-tax paise, rounded to whole rupees
    return abs(i.amount) - 100 * round(Decimal(i.net * rate) / 1000000)


def infer_rates(sap, tally):
    evidence = defaultdict(Counter)
    for v in tally:
        for i in sap:
            if i.party == v.party and i.date <= v.date:
                for rate in (0, 10, 100, 200, 500, 1000):
                    if net_cash(i, rate) == abs(v.amount):
                        evidence[i.party][rate] += 1
    for i in sap:
        rates = evidence[i.party]
        i.due = net_cash(
            i, rates.most_common(1)[0][0] if rates else (200 if i.amount > 0 else 10)
        )


def reconcile(sap, tally, bank):
    errors = {}
    links = []

    def flag(x, kind, note):
        errors[x] = (x.source, x.id, kind, note)

    def link(a, b, reason, exact=False):
        links.append((a, b, "exact" if exact else "fuzzy", 1 if exact else 0.8, reason))

    seen = {}
    active = []
    for v in tally:
        key = v.name, v.amount, v.text
        if key in seen and gap(v, seen[key]) <= 2:
            flag(v, "duplicate", "Check duplicate of " + seen[key].id)
        else:
            seen[key] = v
            active.append(v)
    infer_rates(sap, active)
    available = set(active)
    pending = set(bank)
    cash = {}

    def clear(vs, b):
        for v in vs:
            available.remove(v)
            cash[v] = b
            diff = b.amount - v.amount
            if len(vs) > 1:
                link(v, b, "Same party and combined voucher total")
            elif diff:
                flag(
                    v,
                    "amount_mismatch",
                    f"Check book {v.amount / 100:.2f} against bank {b.amount / 100:.2f} ({b.id})",
                )
                link(v, b, "Same party and nearby date, amount differs")
            else:
                link(v, b, "Same counterparty, signed amount and date window", True)
        pending.remove(b)

    for v in active:
        if v.kind != "charges":
            continue
        pool = [
            b
            for b in bank
            if b in pending and b.kind == "charges" and b.month == v.month
        ]
        excess = sum(b.amount for b in pool) - v.amount
        if excess:
            extra = [b for b in pool if b.amount == excess]
            if len(extra) != 1:
                continue
            pool.remove(extra[0])
        for b in pool:
            link(v, b, "Monthly charge total agrees to journal", True)
            pending.remove(b)
        available.remove(v)
    for mode in ("single", "batch", "difference"):
        for b in bank:
            if b not in pending or b.kind == "charges":
                continue
            pool = [
                v
                for v in active
                if v in available
                and (v.party, v.kind) == (b.party, b.kind)
                and v.amount * b.amount > 0
                and gap(v, b) <= 10
            ]
            if mode == "batch":
                pool = [v for v in pool if gap(v, b) <= 4]
                groups = [
                    g
                    for g in subsets(pool, b.amount, lambda v: v.amount)
                    if len(g) > 1 and len({v.date for v in g}) == 1
                ]
                if not groups and b.amount > 0:
                    groups = [
                        g
                        for g in combinations(pool, 2)
                        if g[0].date == g[1].date
                        and 0 < sum(x.amount for x in g) - b.amount <= 5000
                    ]
                    if len(groups) == 1:
                        flag(
                            groups[0][0],
                            "amount_mismatch",
                            f"Combined receipts exceed bank {b.id} by {(sum(x.amount for x in groups[0]) - b.amount) / 100:.2f}. Check charges.",
                        )
                if len(groups) == 1:
                    clear(groups[0], b)
            else:
                candidates = [
                    v
                    for v in pool
                    if (
                        v.amount == b.amount
                        if mode == "single"
                        else abs(v.amount - b.amount)
                        <= max(10000, abs(b.amount) * 0.01)
                    )
                ]
                if len(candidates) == 1:
                    clear(candidates, b)
    for b in bank:
        if b not in pending or not b.party:
            continue
        reverse = [
            v
            for v in available
            if v.amount == -b.amount and gap(v, b) <= 3 and v.party == b.party
        ]
        if len(reverse) == 1:
            clear(reverse, b)
    for b in bank:
        if b in pending:
            flag(b, "unmatched", "Check missing book entry for " + b.text)
    for v in active:
        if v in available:
            flag(
                v,
                "unmatched",
                "Confirm clearing date or missing bank line for " + v.name,
            )
    settled = {}

    def pay(group, vs, reason):
        for i in group:
            settled[i] = max(v.month for v in vs)
            for v in vs:
                exact = i.ref in v.text.upper().replace("INV ", "INV-")
                link(i, v, reason + " • " + i.ref, exact)

    parts = [v for v in active if "part payment" in v.text.lower()]
    used = set()
    for a, b in combinations(parts, 2):
        if a in used or b in used or a.party != b.party:
            continue
        found = [
            i
            for i in sap
            if i.party == a.party and i.date <= a.date and i.due == a.amount + b.amount
        ]
        if len(found) == 1:
            pay(found, [a, b], "Two instalments cover net invoice")
            used.update([a, b])
    for v in active:
        if not v.party or v in used:
            continue
        pool = [
            i
            for i in sap
            if i.party == v.party and i.date <= v.date and i not in settled
        ]
        target = abs(v.amount)
        if v in parts:
            refs = [i for i in pool if i.ref.replace("-", " ") in v.text.upper()]
            if len(refs) == 1:
                link(refs[0], v, "Partial receipt against " + refs[0].ref, True)
            else:
                flag(v, "needs_review", "Identify invoice for partial receipt")
            continue
        matches = list(subsets(pool, target, lambda i: i.due))
        if not matches and v in cash and cash[v].amount != v.amount:
            matches = list(subsets(pool, abs(cash[v].amount), lambda i: i.due))
        if len(matches) == 1:
            pay(matches[0], [v], "Party and TDS-adjusted total")
        else:
            flag(v, "needs_review", "Verify SAP reference and TDS for " + v.name)
    return links, list(errors.values()), settled
