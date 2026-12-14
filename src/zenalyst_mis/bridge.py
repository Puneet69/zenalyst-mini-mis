"""Cumulative book-to-bank reconciliation with one adjustment per connected group."""

from .ingestion import cents


def bridge(tally, bank, links, errors, months, opening):
    result = {}
    adjustments = []
    reasons = {r[1]: r[2] for r in errors}
    graph = {x: set() for x in tally + bank}
    for a, b, k, *_ in links:
        if a.source == "tally" and k != "review":
            graph[a].add(b)
            graph[b].add(a)
    groups = []
    seen = set()
    for x in tally + bank:
        if x in seen:
            continue
        todo = [x]
        component = []
        while todo:
            y = todo.pop()
            if y in seen:
                continue
            component.append(y)
            seen.add(y)
            todo.extend(graph[y])
        groups.append(component)
    first = next(iter(months), None)
    if not first:
        return result, adjustments
    if "bank_statement_opening_balance" in opening:
        start = cents(str(opening["bank_statement_opening_balance"]))
    elif bank:
        start = cents(bank[0].raw["Balance"]) - bank[0].amount
    else:
        start = None
    book = (
        cents(str(opening["tally_bank_ledger_opening_balance"]))
        if "tally_bank_ledger_opening_balance" in opening
        else start
    )
    for m, summary in months.items():
        active = lambda x, end=m: first <= x.month <= end
        total = 0
        for component in groups:
            included = [x for x in component if active(x)]
            vs = [x for x in included if x.source == "tally"]
            bs = [x for x in included if x.source == "bank"]
            diff = sum(x.amount for x in bs) - sum(x.amount for x in vs)
            if not diff:
                continue
            reason = (
                "Amount difference"
                if vs and bs
                else (
                    "Unbooked charge" if bs and bs[0].kind == "charges" else "Bank only"
                )
                if bs
                else (
                    "Duplicate"
                    if reasons.get(vs[0].id) == "duplicate"
                    else "Deposit in transit"
                    if vs[0].amount > 0
                    else "Uncleared payment"
                )
            )
            adjustments.append(
                [m, reason, ",".join(sorted(x.id for x in included)), diff / 100]
            )
            total += diff
        book_end = (
            None if book is None else book + sum(x.amount for x in tally if active(x))
        )
        closing = summary["closing_bank_balance"]
        residual = (
            None
            if book_end is None or closing is None
            else (cents(str(closing)) - book_end - total) / 100
        )
        result[m] = [
            None if book is None else book / 100,
            None if start is None else start / 100,
            None if book_end is None else book_end / 100,
            total / 100,
            closing,
            residual,
        ]
    return result, adjustments
