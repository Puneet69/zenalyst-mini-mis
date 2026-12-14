from collections import Counter

from ..ingestion import cents


def periods(s, t, b, opening):
    dates = [x.month for x in t + b]
    start = opening.get("as_of", "")[:7] or min(
        dates + [x.month for x in s], default=""
    )
    if not start:
        return
    end = max([start] + dates + [x.month for x in s])
    while start <= end:
        yield start
        y, m = map(int, start.split("-"))
        start = f"{y + (m == 12)}-{m % 12 + 1:02}"


def report(s, t, b, links, settled, opening=None):
    opening = opening or {}
    result = {}
    cleared = {
        y: x.month for x, y, k, *_ in links if y.source == "bank" and k != "review"
    }
    closing = opening.get("bank_statement_opening_balance")
    for m in periods(s, t, b, opening):
        bank = [x for x in b if x.month == m]
        if bank:
            closing = cents(bank[-1].raw["Balance"]) / 100
        open_bank = [x for x in bank if cleared.get(x, "z") > m]
        vendors = Counter()
        for i in s:
            if i.month == m and i.amount < 0:
                vendors[i.name] += i.net

        def outstanding(sign, m=m):
            return (
                sum(
                    abs(i.amount)
                    for i in s
                    if i.month <= m < settled.get(i, "z") and i.amount * sign > 0
                )
                / 100
            )

        result[m] = {
            "revenue": sum(i.net for i in s if i.month == m and i.amount > 0) / 100,
            "expenses": sum(vendors.values()) / 100,
            "net_cash_flow": sum(x.amount for x in bank) / 100,
            "closing_bank_balance": closing,
            "receivables_outstanding": outstanding(1),
            "payables_outstanding": outstanding(-1),
            "top_5_vendors": [
                {"vendor": k, "net_amount": v / 100}
                for k, v in sorted(
                    vendors.items(), key=lambda pair: (-pair[1], pair[0])
                )[:5]
            ],
            "unreconciled_count": len(open_bank),
            "unreconciled_amount": sum(abs(x.amount) for x in open_bank) / 100,
        }
    return result
