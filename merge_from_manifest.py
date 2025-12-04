"""
Merge Excel files from batch manifest
Reads the batch manifest JSON and merges all unique output files
"""

import json
import pandas as pd
import os
from datetime import datetime

# Path to manifest file
MANIFEST_PATH = r"D:\Transfer Box\AI DOC\SERPAPI\batch_manifest_20251118_145112.json"
OUTPUT_FOLDER = r"D:\Transfer Box\AI DOC\SERPAPI"

def load_manifest(manifest_path):
    """Load batch manifest and extract unique output files"""
    with open(manifest_path, 'r') as f:
        manifest = json.load(f)

    # Extract unique output files from successful batches
    output_files = set()
    for batch_num, batch_info in manifest['batch_status'].items():
        if batch_info['success'] and batch_info['output_file']:
            output_files.add(batch_info['output_file'])

    return list(output_files)

def merge_excel_files(output_files, merged_output_path):
    """Merge multiple Excel result files into one"""
    print(f"\nMerging {len(output_files)} unique files...")

    all_summaries = []
    all_walmart = []
    all_amazon = []
    all_google = []
    all_walmart_titles = []
    all_amazon_titles = []
    total_stats = {
        'Total ISBNs': 0,
        'API Calls': 0,
        'Duration (seconds)': 0,
        'Walmart Results': 0,
        'Amazon Results': 0,
        'Google Results': 0
    }

    for i, file_path in enumerate(output_files, 1):
        print(f"  [{i}/{len(output_files)}] Reading: {os.path.basename(file_path)}")

        if not os.path.exists(file_path):
            print(f"    WARNING: File not found, skipping...")
            continue

        try:
            xls = pd.ExcelFile(file_path)

            if 'Price Summary' in xls.sheet_names:
                df = pd.read_excel(xls, 'Price Summary')
                all_summaries.append(df)
                print(f"    Added {len(df)} rows from Price Summary")

            if 'Run Statistics' in xls.sheet_names:
                stats = pd.read_excel(xls, 'Run Statistics')
                if not stats.empty:
                    row = stats.iloc[0]
                    total_stats['Total ISBNs'] += row.get('Total ISBNs', 0)
                    total_stats['API Calls'] += row.get('API Calls', 0)
                    total_stats['Duration (seconds)'] += row.get('Duration (seconds)', 0)
                    total_stats['Walmart Results'] += row.get('Walmart Results', 0)
                    total_stats['Amazon Results'] += row.get('Amazon Results', 0)
                    total_stats['Google Results'] += row.get('Google Results', 0)

            if 'Walmart Results' in xls.sheet_names:
                all_walmart.append(pd.read_excel(xls, 'Walmart Results'))

            if 'Amazon Results' in xls.sheet_names:
                all_amazon.append(pd.read_excel(xls, 'Amazon Results'))

            if 'Google Results' in xls.sheet_names:
                all_google.append(pd.read_excel(xls, 'Google Results'))

            if 'Walmart Titles' in xls.sheet_names:
                all_walmart_titles.append(pd.read_excel(xls, 'Walmart Titles'))

            if 'Amazon Titles' in xls.sheet_names:
                all_amazon_titles.append(pd.read_excel(xls, 'Amazon Titles'))

        except Exception as e:
            print(f"    ERROR reading file: {str(e)}")

    # Check if we have any data to merge
    if not all_summaries:
        print("\nERROR: No valid data found in any of the output files. Cannot create merge.")
        return None

    print("\nCombining dataframes...")
    # Combine all dataframes
    merged_summary = pd.concat(all_summaries, ignore_index=True)
    merged_walmart = pd.concat(all_walmart, ignore_index=True) if all_walmart else pd.DataFrame()
    merged_amazon = pd.concat(all_amazon, ignore_index=True) if all_amazon else pd.DataFrame()
    merged_google = pd.concat(all_google, ignore_index=True) if all_google else pd.DataFrame()
    merged_walmart_titles = pd.concat(all_walmart_titles, ignore_index=True) if all_walmart_titles else pd.DataFrame()
    merged_amazon_titles = pd.concat(all_amazon_titles, ignore_index=True) if all_amazon_titles else pd.DataFrame()

    print(f"  Total rows before deduplication: {len(merged_summary)}")

    # Remove duplicates
    if not merged_summary.empty:
        merged_summary = merged_summary.drop_duplicates(subset=['ISBN'], keep='first')
        print(f"  Total unique ISBNs: {len(merged_summary)}")

    if not merged_walmart.empty:
        merged_walmart = merged_walmart.drop_duplicates()
    if not merged_amazon.empty:
        merged_amazon = merged_amazon.drop_duplicates()
    if not merged_google.empty:
        merged_google = merged_google.drop_duplicates()

    # Create merged statistics
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    merged_stats = pd.DataFrame([{
        'Timestamp': timestamp,
        'Total ISBNs': len(merged_summary),
        'API Calls': total_stats['API Calls'],
        'Duration (seconds)': round(total_stats['Duration (seconds)'], 2),
        'Walmart Results': total_stats['Walmart Results'],
        'Amazon Results': total_stats['Amazon Results'],
        'Google Results': total_stats['Google Results'],
        'Total Results': total_stats['Walmart Results'] + total_stats['Amazon Results'] + total_stats['Google Results'],
        'Note': f'Merged from {len(output_files)} files (80 batches)'
    }])

    # Write merged file
    print(f"\nWriting merged file: {os.path.basename(merged_output_path)}")
    try:
        with pd.ExcelWriter(merged_output_path, engine='openpyxl') as writer:
            merged_summary.to_excel(writer, sheet_name='Price Summary', index=False)
            merged_stats.to_excel(writer, sheet_name='Run Statistics', index=False)

            if not merged_walmart_titles.empty:
                merged_walmart_titles.to_excel(writer, sheet_name='Walmart Titles', index=False)
            if not merged_amazon_titles.empty:
                merged_amazon_titles.to_excel(writer, sheet_name='Amazon Titles', index=False)
            if not merged_walmart.empty:
                merged_walmart.to_excel(writer, sheet_name='Walmart Results', index=False)
            if not merged_amazon.empty:
                merged_amazon.to_excel(writer, sheet_name='Amazon Results', index=False)
            if not merged_google.empty:
                merged_google.to_excel(writer, sheet_name='Google Results', index=False)

        print(f"\n{'='*60}")
        print("MERGE COMPLETED SUCCESSFULLY")
        print(f"{'='*60}")
        print(f"Output file: {merged_output_path}")
        print(f"Total unique ISBNs: {len(merged_summary)}")
        return merged_output_path
    except Exception as e:
        print(f"\nERROR: Failed to write merged file: {str(e)}")
        return None

def main():
    print("="*60)
    print("MERGE FILES FROM BATCH MANIFEST")
    print("="*60)

    # Load manifest
    print(f"\nLoading manifest: {MANIFEST_PATH}")
    output_files = load_manifest(MANIFEST_PATH)

    print(f"\nFound {len(output_files)} unique output files:")
    for i, f in enumerate(output_files, 1):
        print(f"  {i}. {os.path.basename(f)}")

    # Create merged output path
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    merged_path = os.path.join(OUTPUT_FOLDER, f"book_prices_MERGED_80batches_{timestamp}.xlsx")

    # Merge files
    result = merge_excel_files(output_files, merged_path)

    if result:
        print(f"\n{'='*60}")
        print("SUCCESS!")
        print(f"{'='*60}")

        # Ask about deleting individual files
        delete = input("\nDelete individual batch files? (y/n): ").strip().lower()
        if delete in ['y', 'yes']:
            import time
            time.sleep(2)  # Windows file lock delay

            deleted_count = 0
            failed_count = 0
            for file in output_files:
                try:
                    os.remove(file)
                    print(f"  Deleted: {os.path.basename(file)}")
                    deleted_count += 1
                except Exception as e:
                    print(f"  Error deleting {os.path.basename(file)}: {str(e)}")
                    failed_count += 1
            print(f"\nDeleted {deleted_count} file(s), {failed_count} failed")
    else:
        print("\nMerge failed. Please check the error messages above.")

if __name__ == "__main__":
    main()
