import pandas as pd
import sys

file_path = r"D:\Transfer Box\AI DOC\SERPAPI\book_prices_MERGED_77batches_20251027_104933.xlsx"

try:
    xls = pd.ExcelFile(file_path)
    print("=== SHEETS ===")
    print(xls.sheet_names)
    print()

    # Read Price Summary
    df = pd.read_excel(xls, 'Price Summary', nrows=20)
    print("=== PRICE SUMMARY (first 20 rows) ===")
    print(df.to_string())
    print()

    print("=== COLUMNS ===")
    print(df.columns.tolist())
    print()

    print("=== SAMPLE MISSING PRICES ===")
    # Find rows with missing prices
    missing_mask = (
        (df.get('Walmart', pd.Series(['-'])) == '-') |
        (df.get('Amazon', pd.Series(['-'])) == '-') |
        (df.get('Target', pd.Series(['-'])) == '-') |
        (df.get('Barnes & Noble', pd.Series(['-'])) == '-') |
        (df.get('Walmart', pd.Series([''])) == 'No Price Found') |
        (df.get('Amazon', pd.Series([''])) == 'No Price Found') |
        (df.get('Target', pd.Series([''])) == 'No Price Found') |
        (df.get('Barnes & Noble', pd.Series([''])) == 'No Price Found')
    )

    missing_df = df[missing_mask].head(10)
    print(missing_df.to_string())

except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
