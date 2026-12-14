from collections import Counter


def report(s, t, b, links, settled):
    result = {}
    cleared = {y: x.month for x, y, *_ in links if y.source == "bank"}
    for m in sorted({x.month for x in b + t}):
        bank = [x for x in b if x.month == m]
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
            "closing_bank_balance": float(
                [x for x in b if x.month <= m][-1].raw["Balance"].replace(",", "")
            ),
            "receivables_outstanding": outstanding(1),
            "payables_outstanding": outstanding(-1),
            "top_5_vendors": [
                {"vendor": k, "net_amount": v / 100} for k, v in vendors.most_common(5)
            ],
            "unreconciled_count": len(open_bank),
            "unreconciled_amount": sum(abs(x.amount) for x in open_bank) / 100,
        }
    return result
