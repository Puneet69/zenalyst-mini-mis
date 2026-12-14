"""Optional local inspection. Run with the development dependencies installed."""

import argparse
from pathlib import Path

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description="Inspect SAP column quality locally")
    parser.add_argument("input", type=Path, help="Folder containing sap_invoices.csv")
    args = parser.parse_args()
    sap = pd.read_csv(args.input / "sap_invoices.csv", dtype=str, encoding="utf-8-sig")
    print(f"{len(sap)} invoices, {sap.duplicated().sum()} repeated rows")
    print("Missing values by column")
    print(sap.isna().sum())
    print(sap["Document Type"].value_counts())


if __name__ == "__main__":
    main()
