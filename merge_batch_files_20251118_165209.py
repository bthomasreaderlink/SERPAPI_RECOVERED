"""
Merge all batch files from the 20251118_165209 batch run (40 batches)
Uses improved file handle management
"""

import os
import pandas as pd
import gc
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

OUTPUT_FOLDER = r"D:\Transfer Box\AI DOC\SERPAPI"

def delete_file_with_retry(file_path: str, max_retries: int = 3, delay: float = 1.0) -> Tuple[bool, Optional[str]]:
    """Delete a file with retry logic to handle Windows file locking issues"""
    import time

    for attempt in range(max_retries):
        try:
            if attempt > 0:
                gc.collect()
                time.sleep(delay)

            os.remove(file_path)
            return True, None
        except PermissionError as e:
            if attempt < max_retries - 1:
                continue
            return False, f"Permission denied after {max_retries} attempts"
        except FileNotFoundError:
            return True, None
        except Exception as e:
            return False, str(e)

    return False, f"Failed after {max_retries} attempts"

def find_batch_files() -> List[str]:
    """Find all batch files from the 16:52:09 run"""
    output_path = Path(OUTPUT_FOLDER)

    # Find all files matching the pattern from the run (16:52-16:55 timeframe)
    batch_files = list(output_path.glob("book_prices_Walmart_Amazon_Target_Barnes&Noble_20251118_1652*.xlsx"))

    # Remove any MERGED or RERUN files
    batch_files = [f for f in batch_files if "MERGED" not in f.name and "RERUN" not in f.name]

    # Sort by modification time
    batch_files.sort(key=lambda x: x.stat().st_mtime)

    return [str(f) for f in batch_files]

def merge_excel_files(output_files: List[str], merged_output_path: str) -> Optional[str]:
    """Merge multiple Excel result files into one with proper file handle management"""
    print(f"\nMerging {len(output_files)} batch files...")

    all_summaries = []
    all_walmart = []
    all_amazon = []
    all_target = []
    all_barnes_noble = []
    all_walmart_titles = []
    all_amazon_titles = []
    total_stats = {
        'Total ISBNs': 0,
        'API Calls': 0,
        'Duration (seconds)': 0,
        'Walmart Results': 0,
        'Amazon Results': 0,
        'Target Results': 0,
        'Barnes & Noble Results': 0
    }

    for i, file_path in enumerate(output_files, 1):
        if i % 10 == 0 or i == 1:
            print(f"  [{i}/{len(output_files)}] Processing files...")

        if not os.path.exists(file_path):
            print(f"    WARNING: {os.path.basename(file_path)} not found, skipping...")
            continue

        xls = None
        try:
            xls = pd.ExcelFile(file_path)

            if 'Price Summary' in xls.sheet_names:
                df = pd.read_excel(xls, 'Price Summary')
                all_summaries.append(df)

            if 'Run Statistics' in xls.sheet_names:
                stats = pd.read_excel(xls, 'Run Statistics')
                if not stats.empty:
                    row = stats.iloc[0]
                    total_stats['Total ISBNs'] += row.get('Total ISBNs', 0)
                    total_stats['API Calls'] += row.get('API Calls', 0)
                    total_stats['Duration (seconds)'] += row.get('Duration (seconds)', 0)
                    total_stats['Walmart Results'] += row.get('Walmart Results', 0)
                    total_stats['Amazon Results'] += row.get('Amazon Results', 0)
                    total_stats['Target Results'] += row.get('Target Results', 0)
                    total_stats['Barnes & Noble Results'] += row.get('Barnes & Noble Results', 0)

            if 'Walmart Results' in xls.sheet_names:
                all_walmart.append(pd.read_excel(xls, 'Walmart Results'))

            if 'Amazon Results' in xls.sheet_names:
                all_amazon.append(pd.read_excel(xls, 'Amazon Results'))

            if 'Target Results' in xls.sheet_names:
                all_target.append(pd.read_excel(xls, 'Target Results'))

            if 'Barnes & Noble Results' in xls.sheet_names:
                all_barnes_noble.append(pd.read_excel(xls, 'Barnes & Noble Results'))

            if 'Walmart Titles' in xls.sheet_names:
                all_walmart_titles.append(pd.read_excel(xls, 'Walmart Titles'))

            if 'Amazon Titles' in xls.sheet_names:
                all_amazon_titles.append(pd.read_excel(xls, 'Amazon Titles'))

        except Exception as e:
            print(f"    ERROR reading {os.path.basename(file_path)}: {str(e)}")
        finally:
            # Explicitly close the file handle
            if xls is not None:
                xls.close()

    # Force garbage collection to release file handles
    gc.collect()

    # Check if we have any data to merge
    if not all_summaries:
        print("\nERROR: No valid data found in any of the output files. Cannot create merge.")
        return None

    print("\nCombining dataframes...")
    # Combine all dataframes
    merged_summary = pd.concat(all_summaries, ignore_index=True)
    merged_walmart = pd.concat(all_walmart, ignore_index=True) if all_walmart else pd.DataFrame()
    merged_amazon = pd.concat(all_amazon, ignore_index=True) if all_amazon else pd.DataFrame()
    merged_target = pd.concat(all_target, ignore_index=True) if all_target else pd.DataFrame()
    merged_barnes_noble = pd.concat(all_barnes_noble, ignore_index=True) if all_barnes_noble else pd.DataFrame()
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
    if not merged_target.empty:
        merged_target = merged_target.drop_duplicates()
    if not merged_barnes_noble.empty:
        merged_barnes_noble = merged_barnes_noble.drop_duplicates()

    # Create merged statistics
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    merged_stats = pd.DataFrame([{
        'Timestamp': timestamp,
        'Total ISBNs': len(merged_summary),
        'API Calls': total_stats['API Calls'],
        'Duration (seconds)': round(total_stats['Duration (seconds)'], 2),
        'Walmart Results': total_stats['Walmart Results'],
        'Amazon Results': total_stats['Amazon Results'],
        'Target Results': total_stats['Target Results'],
        'Barnes & Noble Results': total_stats['Barnes & Noble Results'],
        'Total Results': (total_stats['Walmart Results'] + total_stats['Amazon Results'] +
                         total_stats['Target Results'] + total_stats['Barnes & Noble Results']),
        'Note': f'Merged from {len(output_files)} batch files (40 batches)'
    }])

    # Write merged file
    print(f"\nWriting merged file...")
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
            if not merged_target.empty:
                merged_target.to_excel(writer, sheet_name='Target Results', index=False)
            if not merged_barnes_noble.empty:
                merged_barnes_noble.to_excel(writer, sheet_name='Barnes & Noble Results', index=False)

        # Force garbage collection after writing
        gc.collect()

        print(f"\n{'='*60}")
        print("MERGE COMPLETED SUCCESSFULLY")
        print(f"{'='*60}")
        print(f"Output file: {merged_output_path}")
        print(f"Total unique ISBNs: {len(merged_summary)}")
        print(f"Merged {len(output_files)} batch files")
        return merged_output_path
    except Exception as e:
        print(f"\nERROR: Failed to write merged file: {str(e)}")
        return None

def main():
    import time

    print("="*60)
    print("MERGE BATCH FILES FROM 20251118_165209 RUN")
    print("="*60)

    # Find batch files
    print("\nSearching for batch files from the run...")
    batch_files = find_batch_files()

    print(f"\nFound {len(batch_files)} batch files")
    if len(batch_files) <= 10:
        for i, f in enumerate(batch_files, 1):
            print(f"  {i}. {os.path.basename(f)}")
    else:
        print(f"  First: {os.path.basename(batch_files[0])}")
        print(f"  Last:  {os.path.basename(batch_files[-1])}")

    if len(batch_files) == 0:
        print("\nNo batch files found. Exiting.")
        return

    # Create merged output path
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    merged_path = os.path.join(OUTPUT_FOLDER, f"book_prices_MERGED_40batches_{timestamp}.xlsx")

    # Merge files
    result = merge_excel_files(batch_files, merged_path)

    if result:
        print(f"\n{'='*60}")
        print("SUCCESS! Merged file created.")
        print(f"{'='*60}")

        # Offer to delete individual files
        print("\nWaiting for file handles to be released...")
        gc.collect()
        time.sleep(3)

        delete = input("\nDelete individual batch files? (y/n): ").strip().lower()
        if delete in ['y', 'yes']:
            print(f"Deleting {len(batch_files)} batch files with retry logic...")
            deleted_count = 0
            failed_count = 0
            failed_files = []

            for file in batch_files:
                success, error = delete_file_with_retry(file, max_retries=5, delay=1.5)
                if success:
                    deleted_count += 1
                    if deleted_count % 10 == 0:
                        print(f"  Progress: {deleted_count}/{len(batch_files)} deleted...")
                else:
                    failed_count += 1
                    failed_files.append((os.path.basename(file), error))

            print(f"\nDeleted {deleted_count} file(s), {failed_count} failed")

            if failed_files:
                print("\nFailed to delete:")
                for filename, error in failed_files[:10]:
                    print(f"  - {filename}: {error}")
                if len(failed_files) > 10:
                    print(f"  ... and {len(failed_files) - 10} more")
    else:
        print("\nMerge failed. Please check the error messages above.")

if __name__ == "__main__":
    main()
