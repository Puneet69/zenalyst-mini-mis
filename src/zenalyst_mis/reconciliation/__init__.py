import re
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
    index = defaultdict(list)
    for i in sap:
        index[i.party].append(i)
    for v in tally:
        for i in index[v.party]:
            if i.amount * v.amount > 0 and i.date <= v.date:
                for rate in (0, 10, 100, 200, 500, 1000):
                    if net_cash(i, rate) == abs(v.amount):
                        evidence[i.party][rate] += 1
    # Referenced instalments together may be the only evidence for a vendor's rate.
    totals = Counter()
    for v in tally:
        if "part payment" in v.text.lower():
            refs = [
                i
                for i in index[v.party]
                if i.amount * v.amount > 0 and i.date <= v.date and mentions(i, v)
            ]
            if len(refs) == 1:
                totals[refs[0]] += abs(v.amount)
    for i, amount in totals.items():
        for rate in (0, 10, 100, 200, 500, 1000):
            if net_cash(i, rate) == amount:
                evidence[i.party][rate] += 1
    for i in sap:
        rates = evidence[i.party]
        i.due = net_cash(
            i, rates.most_common(1)[0][0] if rates else (200 if i.amount > 0 else 10)
        )


def mentions(i, v):
    text = v.text.upper()
    ref = i.ref.upper()
    if not ref:
        return False
    if ref.startswith("INV-"):
        return any(
            ref[4:] in re.findall(r"\d+", group)
            for group in re.findall(r"\bINV[ -]*(\d+(?:,\s*\d+)*)", text)
        )
    return bool(re.search(r"(?<!\w)" + re.escape(ref) + r"(?!\w)", text))


class Settlement(dict):
    def __init__(self):
        super().__init__()
        self.allocations = {}
        self.remaining = {}
        self.unapplied = {}


def reconcile(sap, tally, bank, approvals=None):
    approvals = approvals or {}
    sap = sorted(sap, key=lambda x: (x.date, x.id))
    tally = sorted(tally, key=lambda x: (x.date, x.id))
    bank = sorted(bank, key=lambda x: (x.date, x.id))
    by_party = defaultdict(list)
    for i in sap:
        by_party[i.party].append(i)
    errors = {}
    links = []

    def flag(x, kind, note):
        priority = {
            "duplicate": 4,
            "amount_mismatch": 3,
            "needs_review": 2,
            "unmatched": 1,
        }
        if x in errors and priority[errors[x][2]] >= priority[kind]:
            return
        errors[x] = (x.source, x.id, kind, note)

    def link(a, b, reason, exact=False):
        score = 1.0 if exact else (0.85 if a.source == "sap" else 0.8)
        if "reversal" in reason:
            score = 0.65
        links.append((a, b, "exact" if exact else "fuzzy", score, reason))

    def review(a, b, reason):
        links.append((a, b, "review", 0.5, reason))
        flag(b, "needs_review", reason)
        if a.source == "tally":
            flag(a, "needs_review", reason)

    seen = {}
    active = []
    for v in tally:
        key = v.party, v.name, v.amount, v.text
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
                link(
                    v,
                    b,
                    (
                        "Possible reversal"
                        if v.amount * b.amount < 0
                        else "Same party and nearby date"
                    )
                    + f", bank minus book {diff / 100:.2f}",
                )
            else:
                link(
                    v,
                    b,
                    (
                        "Approved bank selection"
                        if v.id in approvals
                        else "Verified cheque"
                        if strength(v, b) == 3
                        else "Same counterparty and signed amount"
                    )
                    + f" • {gap(v, b)} days",
                    True,
                )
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
            link(v, b, "Monthly charge total agrees to journal")
            pending.remove(b)
        available.remove(v)
    # Keep the strongest evidence on both sides. An equally strong competitor
    # must not disappear simply because its bank line is processed later.
    blocks = defaultdict(list)
    for v in active:
        blocks[v.party, v.kind].append(v)

    def strength(v, b):
        cheque = re.search(r"(?:CHQ|CHEQUE)\s*(?:NO[. ]*)?(\d+)", v.text.upper())
        if cheque and cheque[1] in re.findall(r"\d+", b.text):
            return 3
        if any(mentions(i, v) and mentions(i, b) for i in by_party[v.party]):
            return 2
        return 1

    def compatible(v, b):
        return (
            v in available
            and v.amount * b.amount > 0
            and gap(v, b) <= 10
            and bool(v.party or v.kind)
        )

    for v in active:
        if v.id in approvals and v in available:
            bs = [
                b
                for b in pending
                if b.id == approvals[v.id]
                and (b.party, b.kind) == (v.party, v.kind)
                and compatible(v, b)
            ]
            if len(bs) != 1:
                raise ValueError("Invalid or stale bank approval " + v.id)
            clear([v], bs[0])

    def resolve_groups(proposals, reason):
        uses = Counter(row for group, line in proposals for row in (*group, line))
        reviewed = set()
        for group, line in proposals:
            if any(uses[row] > 1 for row in (*group, line)):
                for v in group:
                    if (v, line) not in reviewed:
                        review(v, line, reason)
                        reviewed.add((v, line))
                    available.discard(v)
                pending.discard(line)
                continue
            diff = sum(v.amount for v in group) - line.amount
            if len(group) > 1 and diff:
                flag(
                    group[0],
                    "amount_mismatch",
                    f"Combined receipts exceed bank {line.id} by {diff / 100:.2f}. Check charges.",
                )
            clear(group, line)

    for mode in ("single", "batch", "difference"):
        if mode != "batch":
            edges = []
            for b in bank:
                if b not in pending or b.kind == "charges":
                    continue
                for v in blocks[b.party, b.kind]:
                    if not compatible(v, b):
                        continue
                    delta = abs(v.amount - b.amount)
                    if (mode == "single" and delta == 0) or (
                        mode == "difference"
                        and delta <= max(10000, abs(b.amount) * 0.01)
                    ):
                        edges.append((strength(v, b), v, b))
            for rank in (3, 2, 1):
                pairs = [
                    (v, b)
                    for r, v, b in edges
                    if r == rank and v in available and b in pending
                ]
                counts = Counter(x for pair in pairs for x in pair)
                for v, b in pairs:
                    if counts[v] == counts[b] == 1:
                        clear([v], b)
                    else:
                        review(
                            v,
                            b,
                            "Competing bank or voucher candidates with equal evidence",
                        )
                        available.discard(v)
                        pending.discard(b)
            continue
        # Collect all candidate groups before consuming either side.
        proposals = []
        for b in bank:
            if b not in pending or b.kind == "charges":
                continue
            pool = [
                v
                for v in blocks[b.party, b.kind]
                if v in available
                and (v.party, v.kind) == (b.party, b.kind)
                and v.amount * b.amount > 0
                and gap(v, b) <= 10
            ]
            if mode == "batch":
                pool = [v for v in pool if gap(v, b) <= 4]
                daily = defaultdict(list)
                for v in pool:
                    daily[v.date].append(v)
                groups = []
                for batch in daily.values():
                    if len(batch) > 1 and sum(v.amount for v in batch) == b.amount:
                        groups.append(tuple(batch))
                    elif len(batch) <= 35:
                        groups.extend(
                            g
                            for g in subsets(batch, b.amount, lambda v: v.amount)
                            if len(g) > 1
                        )

                if not groups and b.amount > 0:
                    groups = [
                        g
                        for g in combinations(pool, 2)
                        if g[0].date == g[1].date
                        and 0 < sum(x.amount for x in g) - b.amount <= 5000
                    ]
                proposals.extend((g, b) for g in groups)
        resolve_groups(proposals, "Competing voucher groups")

    reversals = [
        ((v,), b)
        for b in bank
        if b in pending and b.party
        for v in blocks[b.party, b.kind]
        if v in available and v.amount == -b.amount and gap(v, b) <= 3
    ]
    resolve_groups(reversals, "Competing possible reversals")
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
    settled = Settlement()
    remaining = settled.remaining
    remaining.update({i: i.due for i in sap})
    budget = {v: abs(v.amount) for v in active if v.party}

    def allocate(i, v, amount, reason):
        if not 0 < amount <= min(budget[v], remaining[i]):
            raise ValueError("Allocation exceeded balance")
        remaining[i] -= amount
        budget[v] -= amount
        settled.allocations[i, v] = amount
        if remaining[i] == 0:
            settled[i] = v.month
        exact = mentions(i, v)
        link(
            i,
            v,
            reason
            + " • "
            + i.ref
            + (
                " • reference verified" if exact else " • inferred from party and total"
            ),
            exact,
        )

    # Recover missing references from uniquely balancing split receipts.
    parts = [v for v in budget if "part payment" in v.text.lower()]
    inferred = {}
    for a, b in combinations(parts, 2):
        if a in inferred or b in inferred or a.party != b.party:
            continue
        found = [
            i
            for i in by_party[a.party]
            if i.date <= a.date
            and i.amount * a.amount > 0
            and i.amount * b.amount > 0
            and i.due == budget[a] + budget[b]
        ]
        if len(found) == 1 and found[0] not in inferred.values():
            inferred[a] = inferred[b] = found[0]

    for v in tuple(budget):
        target = budget[v]
        pool = [
            i
            for i in by_party[v.party]
            if i.amount * v.amount > 0 and i.date <= v.date and remaining[i] > 0
        ]
        refs = [i for i in pool if mentions(i, v)]
        if v in inferred and inferred[v] in pool:
            refs = [inferred[v]]
        if len(refs) == 1 and (v in parts or remaining[refs[0]] >= target):
            allocate(
                refs[0],
                v,
                min(target, remaining[refs[0]]),
                "Referenced or balanced instalment",
            )
        else:

            def find(total, refs=refs, pool=pool):
                if refs and sum(remaining[i] for i in refs) == total:
                    return [refs]
                candidates = [i for i in pool if remaining[i] <= total]
                if len(candidates) > 60:
                    # Do not enumerate millions of speculative combinations.
                    singles = [(i,) for i in candidates if remaining[i] == total]
                    return singles if len(singles) != 1 or singles[0][0] in refs else []
                matches = list(subsets(candidates, total, remaining.get))
                if len(matches) > 1 and refs:
                    filtered = [g for g in matches if all(i in g for i in refs)]
                    if filtered:
                        return filtered
                return matches

            matches = find(target)
            if not matches and v in cash and abs(cash[v].amount) < target:
                matches = find(abs(cash[v].amount))
            if len(matches) == 1:
                for i in matches[0]:
                    allocate(i, v, remaining[i], "Party and TDS-adjusted total")
            elif not matches and len(refs) == 1:
                allocate(
                    refs[0],
                    v,
                    min(target, remaining[refs[0]]),
                    "Excess payment retained as unapplied",
                )
            else:
                for i in sorted(set().union(*matches), key=lambda x: x.id):
                    review(i, v, "Multiple invoices explain the same amount")
        if budget[v]:
            settled.unapplied[v] = budget[v]
            flag(
                v,
                "needs_review",
                f"Verify invoice or unapplied balance {budget[v] / 100:.2f} for {v.name}",
            )
    return links, list(errors.values()), settled
