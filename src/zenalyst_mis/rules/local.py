"""Offline parser for the numbered assignment format. Other prose needs the model."""

import re

# Industry synonyms resolve descriptions to vendor names, independent of vendor IDs.
GROUPS = [
    (
        "cement",
        "cement steel sand aggregate concrete brick hardware electrical plumbing paint tile glass timber granite waterproof",
    ),
    (
        "labour",
        "labour shuttering bar_bending fabrication painting electrical_contractor earthwork",
    ),
    ("earthmover", "earthmover crane transit_mixer scaffold"),
    ("consultant", "consultant architect surveyor security laborator"),
    ("transport", "roadline transport diesel fuel"),
]


def parse(text):
    def need(pattern, s=text):
        match = re.search(pattern, s, re.IGNORECASE)
        if not match:
            raise ValueError(
                "Unsupported offline rule format. Set OPENAI_API_KEY for free-form rules."
            )
        return match.group(1)

    cats = []

    def add(kind, label):
        cats.append([label, ["kind", "eq", kind]])

    add("sale", need(r'Sales invoices are "([^"]+)"'))
    add("collection", need(r'Money received from customers is "([^"]+)"'))
    vendors = []
    for label, desc in re.findall(r'- "([^"]+)": ([^\n]+)', text):
        words = [
            w.replace("_", " ")
            for key, terms in GROUPS
            if key in desc.lower()
            for w in terms.split()
        ]
        if not words:
            raise ValueError("Unknown vendor industry. Set OPENAI_API_KEY.")
        vendors.append(
            [
                label,
                [
                    "all",
                    ["kind", "eq", "vendor"],
                    ["any", *(["party_name", "contains", w] for w in words)],
                ],
            ]
        )
    # Longer contractor terms must win over electrical and paint material keywords.
    cats.extend(sorted(vendors, key=lambda r: "electrical contractor" not in str(r)))
    for kinds, phrase in [
        ("salary", "Salaries are"),
        ("gst tds pf", "PF/ESI payments are"),
        ("rent", "Office rent is"),
        ("loan", "Loan instalments are"),
        ("charges", "Bank charges are"),
        ("interest", "Interest credited by the bank is"),
    ]:
        for k in kinds.split():
            add(k, need(phrase + r' "([^"]+)"'))
    if text.count("**Flags.**") != 1:
        raise ValueError("Expected one numbered Flags section")
    flags = []
    for line in text.split("**Flags.**")[-1].splitlines()[1:]:
        if not line.strip():
            continue
        label = need(r'- "([^"]+)"', line)
        m = re.search(
            r"amount is (above |over |at least |more than )?[₹ ]*([\d,]+(?:\.\d+)?) *(or more|or above)?\.?$",
            line,
            re.IGNORECASE,
        )
        if m:
            cond = [
                "amount",
                "gt"
                if (m[1] or "").lower() in ("above ", "over ", "more than ")
                else "ge",
                float(m[2].replace(",", "")),
            ]
        elif "has no reference" in line:
            cond = ["missing", "eq", True]
        elif "cheque payments" in line:
            cond = ["cheque", "eq", True]
        else:
            raise ValueError("Unsupported flag. Set OPENAI_API_KEY.")
        flags.append([label, cond])
    customer = need(r"Customer invoices: (\S+) followed by the number") + "{number}"
    vendor = (
        need(r"Vendor bills: ([^,]+)")
        .replace("prefix", "{prefix}")
        .replace("number", "{number}")
        .replace("26-27", "{year}")
    )
    return {
        "categories": cats,
        "flags": flags,
        "customer": customer,
        "vendor": vendor,
        "separator": need(r'separate them with "([^"]+)"'),
        "sap_amount": need(r"For SAP invoices, use the (gross|net) amount").lower(),
        "warnings": [],
    }
