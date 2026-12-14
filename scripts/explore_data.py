import pandas as pd

sap = pd.read_csv(
    "data/raw/sap_invoices.csv",
    dtype=str,
)

print(sap.head())
print(sap.shape)
print(sap.columns)
print(sap.info())
print(sap.isnull().sum())
print(sap.duplicated().sum())

print("\nDocument Types:")
print(sap["Document Type"].value_counts())
