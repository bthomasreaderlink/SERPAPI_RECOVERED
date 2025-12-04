# -*- coding: utf-8 -*-
"""
Concurrent Book Search Launcher
Runs multiple instances of the book price search program simultaneously

Place this file in the same directory as your main search program.
"""

import subprocess
import os
import time
from datetime import datetime
import pandas as pd
import tempfile
import shutil
from pathlib import Path
import json
import threading
import gc
from typing import Dict, List, Tuple, Optional

# ===== CONFIGURATION =====
BOOK_SEARCH_SCRIPT = "book_price_search.py"
REVIEW_SCRAPER_SCRIPT = "target_review_scraper.py"
CKB_CSV_PATH = r"D:\Transfer Box\AI DOC\AI PROJECTS\SERPAPI\serpapi-ckb-file.csv"
OUTPUT_FOLDER = r"D:\Transfer Box\AI DOC\SERPAPI"
MAX_CONCURRENT = 100

# ===== HELPER FUNCTIONS =====
def select_program():
    """Select which program to run"""
    print("\n" + "="*60)
    print("SELECT PROGRAM TO RUN")
    print("="*60)
    print("1. Book Price Search (book_price_search.py)")
    print("2. Target Review Scraper (target_review_scraper.py)")
    print("3. Exit")

    while True:
        choice = input("\nSelect program (1-3): ").strip()

        if choice == "1":
            if not os.path.exists(BOOK_SEARCH_SCRIPT):
                print(f"Error: '{BOOK_SEARCH_SCRIPT}' not found in current directory")
                continue
            return BOOK_SEARCH_SCRIPT, "book_search"
        elif choice == "2":
            if not os.path.exists(REVIEW_SCRAPER_SCRIPT):
                print(f"Error: '{REVIEW_SCRAPER_SCRIPT}' not found in current directory")
                continue
            return REVIEW_SCRAPER_SCRIPT, "review_scraper"
        elif choice == "3":
            return None, None
        else:
            print("Invalid choice. Please select 1, 2, or 3.")

def merge_csv_results(csv_files, merged_output_path):
    """Merge multiple CSV result files into one"""
    print("\nMerging CSV results...")

    all_reviews = []

    for file_path in csv_files:
        if not os.path.exists(file_path):
            print(f"  Warning: {file_path} not found")
            continue

        try:
            df = pd.read_csv(file_path, encoding='utf-8-sig')
            all_reviews.append(df)
            print(f"  Loaded: {os.path.basename(file_path)} ({len(df)} reviews)")
        except Exception as e:
            print(f"  Error reading {file_path}: {str(e)}")

    # Check if we have any data to merge
    if not all_reviews:
        print("ERROR: No valid data found in any of the CSV files. Cannot create merge.")
        return None

    # Combine all dataframes
    merged_df = pd.concat(all_reviews, ignore_index=True)

    # Remove duplicates (same ISBN + same review text)
    if not merged_df.empty and 'isbn' in merged_df.columns and 'review_text' in merged_df.columns:
        merged_df = merged_df.drop_duplicates(subset=['isbn', 'review_text'], keep='first')

    # Write merged CSV
    try:
        merged_df.to_csv(merged_output_path, index=False, encoding='utf-8-sig')
        print(f"Merged CSV saved to: {merged_output_path}")
        print(f"Total reviews: {len(merged_df)}")
        return merged_output_path
    except Exception as e:
        print(f"ERROR: Failed to write merged CSV: {str(e)}")
        return None

def delete_file_with_retry(file_path: str, max_retries: int = 3, delay: float = 1.0) -> Tuple[bool, Optional[str]]:
    """
    Delete a file with retry logic to handle Windows file locking issues.

    Args:
        file_path: Path to the file to delete
        max_retries: Maximum number of retry attempts
        delay: Delay in seconds between retries

    Returns:
        Tuple of (success: bool, error_message: Optional[str])
    """
    for attempt in range(max_retries):
        try:
            # Force garbage collection before attempting deletion
            if attempt > 0:
                gc.collect()
                time.sleep(delay)

            os.remove(file_path)
            return True, None
        except PermissionError as e:
            if attempt < max_retries - 1:
                continue
            return False, f"Permission denied after {max_retries} attempts: {str(e)}"
        except FileNotFoundError:
            return True, None  # File already gone, consider it success
        except Exception as e:
            return False, str(e)

    return False, f"Failed after {max_retries} attempts"

# ===== BATCH TRACKING SYSTEM =====
class BatchTracker:
    """Tracks batch execution status and ensures no batches are lost"""

    def __init__(self, total_batches: int, output_folder: str):
        self.total_batches = total_batches
        self.output_folder = output_folder
        self.batch_status: Dict[int, Dict] = {}
        self.lock = threading.Lock()
        self.manifest_file = None

        # Initialize all batches as pending
        for i in range(1, total_batches + 1):
            self.batch_status[i] = {
                'status': 'pending',
                'start_time': None,
                'end_time': None,
                'success': None,
                'output_file': None,
                'error': None,
                'isbn_count': 0,
                'retries': 0
            }

    def create_manifest(self, run_id: str) -> str:
        """Create a manifest file to track this run"""
        self.manifest_file = os.path.join(self.output_folder, f"batch_manifest_{run_id}.json")
        self.save_manifest()
        return self.manifest_file

    def save_manifest(self):
        """Save current state to manifest file"""
        if self.manifest_file:
            with self.lock:
                manifest_data = {
                    'total_batches': self.total_batches,
                    'batch_status': self.batch_status,
                    'last_updated': datetime.now().isoformat()
                }
                with open(self.manifest_file, 'w') as f:
                    json.dump(manifest_data, f, indent=2)

    def start_batch(self, batch_num: int, isbn_count: int):
        """Mark batch as started"""
        with self.lock:
            self.batch_status[batch_num]['status'] = 'running'
            self.batch_status[batch_num]['start_time'] = datetime.now().isoformat()
            self.batch_status[batch_num]['isbn_count'] = isbn_count
        self.save_manifest()

    def complete_batch(self, batch_num: int, success: bool, output_file: Optional[str] = None, error: Optional[str] = None):
        """Mark batch as completed"""
        with self.lock:
            self.batch_status[batch_num]['status'] = 'completed'
            self.batch_status[batch_num]['end_time'] = datetime.now().isoformat()
            self.batch_status[batch_num]['success'] = success
            self.batch_status[batch_num]['output_file'] = output_file
            self.batch_status[batch_num]['error'] = error
        self.save_manifest()

    def retry_batch(self, batch_num: int):
        """Increment retry counter for batch"""
        with self.lock:
            self.batch_status[batch_num]['retries'] += 1
            self.batch_status[batch_num]['status'] = 'retrying'
        self.save_manifest()

    def get_pending_batches(self) -> List[int]:
        """Get list of batches that haven't completed successfully"""
        with self.lock:
            return [
                batch_num for batch_num, status in self.batch_status.items()
                if status['status'] != 'completed' or not status['success']
            ]

    def get_failed_batches(self) -> List[int]:
        """Get list of batches that failed"""
        with self.lock:
            return [
                batch_num for batch_num, status in self.batch_status.items()
                if status['status'] == 'completed' and not status['success']
            ]

    def get_successful_batches(self) -> List[int]:
        """Get list of batches that completed successfully"""
        with self.lock:
            return [
                batch_num for batch_num, status in self.batch_status.items()
                if status['status'] == 'completed' and status['success']
            ]

    def get_output_files(self) -> List[str]:
        """Get list of output files from successful batches"""
        with self.lock:
            files = []
            for status in self.batch_status.values():
                if status['success'] and status['output_file'] and os.path.exists(status['output_file']):
                    files.append(status['output_file'])
            return files

    def print_summary(self):
        """Print a summary of batch execution"""
        successful = len(self.get_successful_batches())
        failed = len(self.get_failed_batches())
        pending = len(self.get_pending_batches())

        print(f"\n{'='*60}")
        print("BATCH TRACKING SUMMARY")
        print(f"{'='*60}")
        print(f"Total batches: {self.total_batches}")
        print(f"Successful: {successful}")
        print(f"Failed: {failed}")
        print(f"Pending/Incomplete: {pending}")

        if failed > 0:
            print(f"\nFailed batches:")
            for batch_num in self.get_failed_batches():
                status = self.batch_status[batch_num]
                print(f"  Batch {batch_num}: {status.get('error', 'Unknown error')}")

        if pending > 0:
            print(f"\nPending/Incomplete batches:")
            for batch_num in self.get_pending_batches():
                status = self.batch_status[batch_num]
                print(f"  Batch {batch_num}: Status={status['status']}, Retries={status['retries']}")

        return successful, failed, pending

def find_batch_output_file(output_folder: str, start_time: float, timeout: int = 30, file_patterns: List[str] = None) -> Optional[str]:
    """
    Find the output file created by a batch after it completes.
    Polls for new files created after start_time.

    Args:
        output_folder: Folder where output files are created
        start_time: Unix timestamp when batch started
        timeout: Maximum seconds to wait for file
        file_patterns: List of glob patterns to search for (default: book_prices_*.xlsx)

    Returns:
        Path to output file, or None if not found
    """
    if file_patterns is None:
        file_patterns = ["book_prices_*.xlsx"]

    output_path = Path(output_folder)
    end_time = time.time() + timeout

    while time.time() < end_time:
        # Search for all patterns
        found_files = []
        for pattern in file_patterns:
            found_files.extend(list(output_path.glob(pattern)))

        # Look for files created after start_time
        for f in found_files:
            # Skip merged/rerun files
            if "MERGED" in f.name or "RERUN" in f.name:
                continue

            # Check if created after start time
            if f.stat().st_mtime >= start_time:
                return str(f)

        # Wait a bit before checking again
        time.sleep(2)

    return None

def retry_failed_batches(tracker: BatchTracker, isbn_batches: List[List[str]], temp_files_map: Dict[int, str],
                         retailers: str, script_name: str, max_retries: int = 2) -> bool:
    """
    Retry failed batches with a limit on retries.

    Args:
        tracker: BatchTracker instance
        isbn_batches: Original ISBN batches (indexed from 0, batch numbers are 1-indexed)
        temp_files_map: Map of batch_num -> temp_file_path
        retailers: Retailer selection string
        script_name: Name of the script to run
        max_retries: Maximum number of retry attempts

    Returns:
        True if all batches eventually succeeded, False otherwise
    """
    retry_round = 1

    while retry_round <= max_retries:
        failed_batches = tracker.get_failed_batches()
        pending_batches = [b for b in tracker.get_pending_batches() if b not in failed_batches]

        if not failed_batches and not pending_batches:
            print(f"\nAll batches completed successfully!")
            return True

        batches_to_retry = failed_batches + pending_batches

        if not batches_to_retry:
            break

        print(f"\n{'='*60}")
        print(f"RETRY ROUND {retry_round}/{max_retries}")
        print(f"{'='*60}")
        print(f"Retrying {len(batches_to_retry)} failed/pending batches: {batches_to_retry}")

        results = {}
        threads = []

        def retry_batch(batch_num, isbn_file, batch_isbn_count):
            tracker.retry_batch(batch_num)
            success, stdout, stderr, output_file = run_search_instance(
                batch_num, isbn_file, retailers, OUTPUT_FOLDER, script_name, tracker, batch_isbn_count
            )
            results[batch_num] = (success, stdout, stderr, output_file)

        # Retry batches
        for batch_num in batches_to_retry:
            isbn_file = temp_files_map[batch_num]
            batch_isbn_count = len(isbn_batches[batch_num - 1])  # batch_num is 1-indexed, list is 0-indexed

            thread = threading.Thread(target=retry_batch, args=(batch_num, isbn_file, batch_isbn_count))
            thread.start()
            threads.append(thread)
            time.sleep(1)

        # Wait for retries to complete
        for thread in threads:
            thread.join()

        print(f"\nRetry round {retry_round} completed")
        successful = sum(1 for success, _, _, _ in results.values() if success)
        print(f"  Successful: {successful}/{len(batches_to_retry)}")

        retry_round += 1

    # Check final status
    failed_batches = tracker.get_failed_batches()
    pending_batches = [b for b in tracker.get_pending_batches() if b not in failed_batches]

    if failed_batches or pending_batches:
        print(f"\nWARNING: {len(failed_batches) + len(pending_batches)} batches still failed after {max_retries} retry attempts")
        return False

    return True

def retry_failed_rerun_batches(tracker: BatchTracker, batches: List[Dict], temp_files_map: Dict[int, Tuple[str, str, str]],
                                script_name: str, max_retries: int = 2) -> bool:
    """
    Retry failed re-run batches with a limit on retries.

    Args:
        tracker: BatchTracker instance
        batches: Original batch dictionaries (indexed from 0, batch numbers are 1-indexed)
        temp_files_map: Map of batch_num -> (isbn_file, title_file, retailers_file)
        script_name: Name of the script to run
        max_retries: Maximum number of retry attempts

    Returns:
        True if all batches eventually succeeded, False otherwise
    """
    retry_round = 1

    while retry_round <= max_retries:
        failed_batches = tracker.get_failed_batches()
        pending_batches = [b for b in tracker.get_pending_batches() if b not in failed_batches]

        if not failed_batches and not pending_batches:
            print(f"\nAll batches completed successfully!")
            return True

        batches_to_retry = failed_batches + pending_batches

        if not batches_to_retry:
            break

        print(f"\n{'='*60}")
        print(f"RETRY ROUND {retry_round}/{max_retries}")
        print(f"{'='*60}")
        print(f"Retrying {len(batches_to_retry)} failed/pending batches: {batches_to_retry}")

        results = {}
        threads = []

        def retry_batch(batch_num, isbn_file, title_file, retailers_file, batch_isbn_count):
            tracker.retry_batch(batch_num)
            success, stdout, stderr, output_file = run_rerun_instance(
                batch_num, isbn_file, title_file, retailers_file, OUTPUT_FOLDER, script_name, tracker, batch_isbn_count
            )
            results[batch_num] = (success, stdout, stderr, output_file)

        # Retry batches
        for batch_num in batches_to_retry:
            isbn_file, title_file, retailers_file = temp_files_map[batch_num]
            batch_isbn_count = len(batches[batch_num - 1])  # batch_num is 1-indexed, list is 0-indexed

            thread = threading.Thread(target=retry_batch, args=(batch_num, isbn_file, title_file, retailers_file, batch_isbn_count))
            thread.start()
            threads.append(thread)
            time.sleep(1)

        # Wait for retries to complete
        for thread in threads:
            thread.join()

        print(f"\nRetry round {retry_round} completed")
        successful = sum(1 for success, _, _, _ in results.values() if success)
        print(f"  Successful: {successful}/{len(batches_to_retry)}")

        retry_round += 1

    # Check final status
    failed_batches = tracker.get_failed_batches()
    pending_batches = [b for b in tracker.get_pending_batches() if b not in failed_batches]

    if failed_batches or pending_batches:
        print(f"\nWARNING: {len(failed_batches) + len(pending_batches)} batches still failed after {max_retries} retry attempts")
        return False

    return True

def load_isbn_list(csv_path):
    """Load all ISBNs from CKB CSV"""
    try:
        df = pd.read_csv(csv_path)
        
        if 'upc' not in df.columns:
            print(f"Error: CSV missing 'upc' column")
            return None
            
        isbn_list = []
        for upc in df['upc'].dropna().unique():
            upc_str = str(upc).strip()
            if upc_str and upc_str != 'nan' and len(upc_str) >= 10:
                isbn_list.append(upc_str)
        
        return isbn_list
        
    except Exception as e:
        print(f"Error loading CSV: {str(e)}")
        return None

def split_list(items, n):
    """Split list into n roughly equal chunks"""
    chunk_size = len(items) // n
    remainder = len(items) % n
    
    chunks = []
    start = 0
    
    for i in range(n):
        # Add 1 extra item to first 'remainder' chunks
        extra = 1 if i < remainder else 0
        end = start + chunk_size + extra
        chunks.append(items[start:end])
        start = end
    
    return chunks

def create_temp_isbn_file(isbn_list, batch_num):
    """Create temporary file with ISBN list for this batch"""
    temp_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix=f'_batch{batch_num}.txt')
    temp_file.write('\n'.join(isbn_list))
    temp_file.close()
    return temp_file.name

def run_search_instance(batch_num, isbn_file, retailers, output_folder, script_name, tracker: Optional[BatchTracker] = None, isbn_count: int = 0):
    """Run a single instance of the search program"""

    # Build the command to run the main script
    # We'll use subprocess with stdin to provide automated responses

    # Prepare automated inputs as a string
    inputs = [
        "2",  # Load from text file
        isbn_file,  # Path to ISBN file
        retailers,  # Retailer selection (R, A, or C)
        "",  # Retailers if custom (empty = use default R)
        "",  # Threshold (empty = default)
        "",  # Unfiltered (empty = default)
        "y",  # Use default output folder
    ]

    input_string = '\n'.join(inputs) + '\n'

    print(f"[Batch {batch_num}] Starting search with {isbn_count} ISBNs...")

    # Record start time for file tracking
    start_time = time.time()

    # Mark batch as started in tracker
    if tracker:
        tracker.start_batch(batch_num, isbn_count)

    try:
        # Run the main script as a subprocess with batch number in environment
        env = os.environ.copy()
        env['BATCH_NUMBER'] = str(batch_num)

        process = subprocess.Popen(
            ['python', script_name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=os.getcwd(),
            env=env
        )

        # Send automated inputs
        stdout, stderr = process.communicate(input=input_string, timeout=3600)  # 1 hour timeout

        # Try to find the output file
        output_file = None
        if process.returncode == 0:
            print(f"[Batch {batch_num}] Process completed, searching for output file...")

            # Determine file patterns based on script name
            # Include batch number in pattern to find the specific batch file
            if "review" in script_name.lower():
                file_patterns = [f"target_reviews_*batch{batch_num}_*.csv", "target_reviews_*.csv"]
            else:
                file_patterns = [f"book_prices_*batch{batch_num}_*.xlsx", "book_prices_*.xlsx"]

            output_file = find_batch_output_file(output_folder, start_time, file_patterns=file_patterns)

            if output_file:
                print(f"[Batch {batch_num}] Completed successfully - Output: {os.path.basename(output_file)}")
                if tracker:
                    tracker.complete_batch(batch_num, True, output_file)
                return True, stdout, stderr, output_file
            else:
                error_msg = "Process completed but output file not found"
                print(f"[Batch {batch_num}] WARNING: {error_msg}")
                if tracker:
                    tracker.complete_batch(batch_num, False, None, error_msg)
                return False, stdout, stderr, None
        else:
            error_msg = f"Failed with return code {process.returncode}"
            print(f"[Batch {batch_num}] {error_msg}")
            if tracker:
                tracker.complete_batch(batch_num, False, None, error_msg)
            return False, stdout, stderr, None

    except subprocess.TimeoutExpired:
        error_msg = "Timed out after 1 hour"
        print(f"[Batch {batch_num}] {error_msg}")
        process.kill()
        if tracker:
            tracker.complete_batch(batch_num, False, None, error_msg)
        return False, "", "Timeout", None
    except Exception as e:
        error_msg = str(e)
        print(f"[Batch {batch_num}] Error: {error_msg}")
        if tracker:
            tracker.complete_batch(batch_num, False, None, error_msg)
        return False, "", error_msg, None

def load_missing_prices_from_excel(file_path):
    """Load ISBNs with missing prices from an existing Excel file"""
    try:
        xls = pd.ExcelFile(file_path)

        if 'Price Summary' not in xls.sheet_names:
            print("Error: 'Price Summary' sheet not found in file")
            return None

        df = pd.read_excel(xls, 'Price Summary')

        # Check required columns
        required_cols = ['ISBN', 'Book Title']
        retailer_cols = ['Walmart', 'Amazon', 'Target', 'Barnes & Noble']

        if not all(col in df.columns for col in required_cols):
            print(f"Error: Missing required columns. Found: {df.columns.tolist()}")
            return None

        missing_data = {}
        missing_indicators = ['-', 'No Price Found', 'No Results', 'Error', '']

        for _, row in df.iterrows():
            isbn = str(row['ISBN']).strip()
            book_title = str(row['Book Title']).strip()

            missing_retailers = []

            # Check each retailer column
            for idx, retailer in enumerate(retailer_cols, 1):
                if retailer in row:
                    value = row[retailer]
                    # Check if missing or invalid
                    if pd.isna(value) or str(value).strip() in missing_indicators:
                        missing_retailers.append(idx)

            # Only add if there are missing prices
            if missing_retailers:
                missing_data[isbn] = {
                    'title': book_title,
                    'missing_retailers': missing_retailers
                }

        return missing_data

    except Exception as e:
        print(f"Error loading Excel file: {str(e)}")
        return None

def create_rerun_input_files(batch_data, batch_num):
    """Create temporary input files for re-run batch"""
    # batch_data is dict: {isbn: {'title': ..., 'missing_retailers': [...]}}

    # Create ISBN list file
    isbn_list = list(batch_data.keys())
    isbn_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix=f'_rerun_batch{batch_num}_isbns.txt')
    isbn_file.write('\n'.join(isbn_list))
    isbn_file.close()

    # Create title mappings JSON file
    title_mappings = {isbn: data['title'] for isbn, data in batch_data.items()}
    title_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix=f'_rerun_batch{batch_num}_titles.json')
    import json
    json.dump(title_mappings, title_file)
    title_file.close()

    # Create retailers per ISBN JSON file
    retailers_per_isbn = {isbn: ','.join(map(str, data['missing_retailers'])) for isbn, data in batch_data.items()}
    retailers_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix=f'_rerun_batch{batch_num}_retailers.json')
    json.dump(retailers_per_isbn, retailers_file)
    retailers_file.close()

    return isbn_file.name, title_file.name, retailers_file.name

def run_rerun_instance(batch_num, isbn_file, title_file, retailers_file, output_folder, script_name, tracker: Optional[BatchTracker] = None, isbn_count: int = 0):
    """Run a single instance of the search program in re-run mode"""

    inputs = [
        "6",  # Re-run mode option
        isbn_file,  # Path to ISBN file
        title_file,  # Path to title mappings JSON
        retailers_file,  # Path to retailers per ISBN JSON
        "",  # Threshold (empty = default)
        "y",  # Use default output folder
    ]

    input_string = '\n'.join(inputs) + '\n'

    print(f"[Batch {batch_num}] Starting re-run search with {isbn_count} ISBNs...")

    # Record start time for file tracking
    start_time = time.time()

    # Mark batch as started in tracker
    if tracker:
        tracker.start_batch(batch_num, isbn_count)

    try:
        # Run the main script as a subprocess with batch number in environment
        env = os.environ.copy()
        env['BATCH_NUMBER'] = str(batch_num)

        process = subprocess.Popen(
            ['python', script_name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=os.getcwd(),
            env=env
        )

        stdout, stderr = process.communicate(input=input_string, timeout=3600)

        # Try to find the output file
        output_file = None
        if process.returncode == 0:
            print(f"[Batch {batch_num}] Process completed, searching for output file...")

            # Determine file patterns based on script name (re-run is always book search)
            # Include batch number in pattern to find the specific batch file
            if "review" in script_name.lower():
                file_patterns = [f"target_reviews_*batch{batch_num}_*.csv", "target_reviews_*.csv"]
            else:
                file_patterns = [f"book_prices_*batch{batch_num}_*.xlsx", "book_prices_*.xlsx"]

            output_file = find_batch_output_file(output_folder, start_time, file_patterns=file_patterns)

            if output_file:
                print(f"[Batch {batch_num}] Completed successfully - Output: {os.path.basename(output_file)}")
                if tracker:
                    tracker.complete_batch(batch_num, True, output_file)
                return True, stdout, stderr, output_file
            else:
                error_msg = "Process completed but output file not found"
                print(f"[Batch {batch_num}] WARNING: {error_msg}")
                if tracker:
                    tracker.complete_batch(batch_num, False, None, error_msg)
                return False, stdout, stderr, None
        else:
            error_msg = f"Failed with return code {process.returncode}"
            print(f"\n[Batch {batch_num}] *** FAILED: {error_msg} ***")
            print(f"[Batch {batch_num}] Last 2000 chars of STDOUT:")
            print(stdout[-2000:] if len(stdout) > 2000 else stdout)
            print(f"\n[Batch {batch_num}] Last 2000 chars of STDERR:")
            print(stderr[-2000:] if len(stderr) > 2000 else stderr)
            print(f"[Batch {batch_num}] Input files:")
            print(f"  ISBN file: {isbn_file}")
            print(f"  Title file: {title_file}")
            print(f"  Retailers file: {retailers_file}")
            if tracker:
                tracker.complete_batch(batch_num, False, None, error_msg)
            return False, stdout, stderr, None

    except subprocess.TimeoutExpired:
        error_msg = "Timed out after 1 hour"
        print(f"[Batch {batch_num}] {error_msg}")
        process.kill()
        if tracker:
            tracker.complete_batch(batch_num, False, None, error_msg)
        return False, "", "Timeout", None
    except Exception as e:
        error_msg = str(e)
        print(f"[Batch {batch_num}] Error: {error_msg}")
        if tracker:
            tracker.complete_batch(batch_num, False, None, error_msg)
        return False, "", error_msg, None

def merge_rerun_results(original_file, rerun_files, output_path):
    """Merge re-run results back into the original file"""
    print("\nMerging re-run results with original file...")

    xls_original = None
    try:
        # Load original file
        xls_original = pd.ExcelFile(original_file)
        df_original = pd.read_excel(xls_original, 'Price Summary')

        # Load all re-run results
        all_rerun_summaries = []
        for file_path in rerun_files:
            if os.path.exists(file_path):
                xls = None
                try:
                    xls = pd.ExcelFile(file_path)
                    if 'Price Summary' in xls.sheet_names:
                        df = pd.read_excel(xls, 'Price Summary')
                        all_rerun_summaries.append(df)
                except Exception as e:
                    print(f"  Warning: Error reading {file_path}: {str(e)}")
                finally:
                    if xls is not None:
                        xls.close()

        # Force garbage collection to release file handles
        gc.collect()

        if not all_rerun_summaries:
            print("  No re-run results found to merge")
            if xls_original is not None:
                xls_original.close()
            return None

        # Combine all re-run results
        df_rerun = pd.concat(all_rerun_summaries, ignore_index=True)
        df_rerun = df_rerun.drop_duplicates(subset=['ISBN'], keep='first')

        # Merge: Update only cells that were missing in original
        missing_indicators = ['-', 'No Price Found', 'No Results', 'Error', '']
        retailer_cols = ['Walmart', 'Amazon', 'Target', 'Barnes & Noble']

        for _, rerun_row in df_rerun.iterrows():
            isbn = rerun_row['ISBN']

            # Find matching row in original
            orig_idx = df_original[df_original['ISBN'] == isbn].index

            if len(orig_idx) > 0:
                orig_idx = orig_idx[0]

                # Update each retailer column if it was missing
                for retailer in retailer_cols:
                    if retailer in df_original.columns and retailer in rerun_row:
                        orig_value = df_original.at[orig_idx, retailer]

                        # Check if original was missing
                        if pd.isna(orig_value) or str(orig_value).strip() in missing_indicators:
                            # Update with new value
                            df_original.at[orig_idx, retailer] = rerun_row[retailer]

        # Copy all other sheets from original file
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            df_original.to_excel(writer, sheet_name='Price Summary', index=False)

            # Copy other sheets if they exist
            for sheet_name in xls_original.sheet_names:
                if sheet_name != 'Price Summary':
                    df_sheet = pd.read_excel(xls_original, sheet_name)
                    df_sheet.to_excel(writer, sheet_name=sheet_name, index=False)

        # Close original file handle
        if xls_original is not None:
            xls_original.close()

        # Force garbage collection
        gc.collect()

        print(f"Merged results saved to: {output_path}")
        return output_path

    except Exception as e:
        if xls_original is not None:
            xls_original.close()
        print(f"Error merging results: {str(e)}")
        return None

def run_rerun_mode():
    """Run re-run mode to fill in missing prices from existing file"""
    print("\n" + "="*60)
    print("RE-RUN MODE - Fill Missing Prices")
    print("="*60)

    # Get Excel file path
    excel_file = input("\nEnter path to existing Excel file: ").strip().strip('"')

    if not os.path.exists(excel_file):
        print(f"Error: File not found: {excel_file}")
        return

    # Load missing prices
    print(f"\nAnalyzing file: {excel_file}")
    missing_data = load_missing_prices_from_excel(excel_file)

    if not missing_data:
        print("No missing prices found or error loading file")
        return

    # Print summary
    total_missing = sum(len(data['missing_retailers']) for data in missing_data.values())
    print(f"\nFound {len(missing_data)} ISBNs with missing prices")
    print(f"Total missing prices: {total_missing}")

    # Show sample
    print("\nSample ISBNs to re-run:")
    retailer_names = {1: 'Walmart', 2: 'Amazon', 3: 'Target', 4: 'Barnes & Noble'}
    for i, (isbn, data) in enumerate(list(missing_data.items())[:5], 1):
        missing_names = [retailer_names[r] for r in data['missing_retailers']]
        print(f"  {i}. {isbn} - {data['title'][:50]}... - Missing: {', '.join(missing_names)}")

    if len(missing_data) > 5:
        print(f"  ... and {len(missing_data) - 5} more")

    # Confirm
    proceed = input(f"\nProceed with re-run? (y/n): ").strip().lower()
    if proceed not in ['y', 'yes']:
        print("Cancelled")
        return

    # Get number of concurrent instances
    num_concurrent = input(f"\nNumber of concurrent instances (1-{MAX_CONCURRENT}): ").strip()

    try:
        num_concurrent = int(num_concurrent)
        if num_concurrent < 1 or num_concurrent > MAX_CONCURRENT:
            num_concurrent = min(MAX_CONCURRENT, len(missing_data))
            print(f"Using {num_concurrent} concurrent instances")
    except ValueError:
        num_concurrent = min(5, len(missing_data))
        print(f"Using default: {num_concurrent} concurrent instances")

    num_concurrent = min(num_concurrent, len(missing_data))

    # Split into batches
    print(f"\nSplitting {len(missing_data)} ISBNs into {num_concurrent} batches...")
    isbn_items = list(missing_data.items())
    batches = []

    chunk_size = len(isbn_items) // num_concurrent
    remainder = len(isbn_items) % num_concurrent
    start = 0

    for i in range(num_concurrent):
        extra = 1 if i < remainder else 0
        end = start + chunk_size + extra
        batch_dict = dict(isbn_items[start:end])
        batches.append(batch_dict)
        start = end

    for i, batch in enumerate(batches, 1):
        print(f"  Batch {i}: {len(batch)} ISBNs")

    # Create temporary files
    print("\nCreating temporary input files...")
    temp_files = []
    temp_files_map = {}  # Map batch_num -> (isbn_file, title_file, retailers_file) for retries
    for i, batch in enumerate(batches, 1):
        isbn_file, title_file, retailers_file = create_rerun_input_files(batch, i)
        temp_files.append((isbn_file, title_file, retailers_file))
        temp_files_map[i] = (isbn_file, title_file, retailers_file)
        print(f"  Batch {i}: Created temp files")

    # Create batch tracker
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_rerun")
    tracker = BatchTracker(num_concurrent, OUTPUT_FOLDER)
    manifest_file = tracker.create_manifest(run_id)
    print(f"Created batch tracking manifest: {manifest_file}")

    # Launch concurrent searches
    print(f"\nLaunching {num_concurrent} concurrent re-run instances...")

    results = {}
    threads = []

    def run_batch(batch_num, isbn_file, title_file, retailers_file, batch_isbn_count):
        success, stdout, stderr, output_file = run_rerun_instance(
            batch_num, isbn_file, title_file, retailers_file, OUTPUT_FOLDER, BOOK_SEARCH_SCRIPT, tracker, batch_isbn_count
        )
        results[batch_num] = (success, stdout, stderr, output_file)

    # Record start time to filter output files later
    start_time = time.time()

    for i, ((isbn_file, title_file, retailers_file), batch) in enumerate(zip(temp_files, batches), 1):
        batch_isbn_count = len(batch)
        thread = threading.Thread(target=run_batch, args=(i, isbn_file, title_file, retailers_file, batch_isbn_count))
        thread.start()
        threads.append(thread)
        time.sleep(1)

    for thread in threads:
        thread.join()

    end_time = time.time()
    total_time = end_time - start_time

    # Use tracker to print summary
    successful, failed, pending = tracker.print_summary()
    print(f"Total time: {total_time:.1f} seconds ({total_time/60:.1f} minutes)")

    # Log failed batches
    if failed > 0 or pending > 0:
        # Save error log
        error_log_path = os.path.join(OUTPUT_FOLDER, f"rerun_errors_{run_id}.txt")
        with open(error_log_path, 'w', encoding='utf-8') as f:
            for batch_num, (success, stdout, stderr, output_file) in results.items():
                if not success:
                    f.write(f"{'='*60}\n")
                    f.write(f"BATCH {batch_num} - FAILED\n")
                    f.write(f"{'='*60}\n\n")
                    f.write(f"STDOUT:\n{stdout}\n\n")
                    f.write(f"STDERR:\n{stderr}\n\n")
        print(f"\nError details saved to: {error_log_path}")

        # Offer to retry failed batches
        retry = input(f"\nRetry {failed + pending} failed/pending batches? (y/n): ").strip().lower()
        if retry in ['y', 'yes']:
            retry_success = retry_failed_rerun_batches(tracker, batches, temp_files_map, BOOK_SEARCH_SCRIPT, max_retries=2)
            if retry_success:
                print("\nAll batches completed successfully after retries!")
            else:
                print("\nSome batches still failed after retries. Check the error log for details.")

    # Clean up temp files
    print("\nCleaning up temporary files...")
    for isbn_file, title_file, retailers_file in temp_files:
        for f in [isbn_file, title_file, retailers_file]:
            try:
                os.remove(f)
            except:
                pass

    # Get output files - use both tracker and actual file scan for reliability
    print("\nFinding re-run output files...")

    # Method 1: Get files from tracker
    tracked_files = tracker.get_output_files()
    print(f"  Tracker found: {len(tracked_files)} files")

    # Method 2: Scan output folder for files created during this run
    actual_files = []
    output_path = Path(OUTPUT_FOLDER)
    search_patterns = [
        f"book_prices_*batch*_{run_id[:8]}_*.xlsx",  # Batch-numbered files
        f"book_prices_*_{run_id[:8]}_*.xlsx",  # Non-batch files (fallback)
    ]

    for pattern in search_patterns:
        for file_path in output_path.glob(pattern):
            # Skip MERGED files (keep RERUN files that aren't merged yet)
            if "MERGED" in file_path.name:
                continue
            # Check if file was created during our run (with buffer)
            if file_path.stat().st_mtime >= (start_time - 5):
                actual_files.append(str(file_path))

    # Remove duplicates and combine
    all_files = list(set(tracked_files + actual_files))

    print(f"  Actual scan found: {len(actual_files)} files")
    print(f"  Total unique files: {len(all_files)} (expected {num_concurrent})")

    # Use the larger set (actual files usually more accurate)
    rerun_files = all_files if len(all_files) >= len(tracked_files) else tracked_files

    if len(rerun_files) < num_concurrent:
        print(f"WARNING: Only {len(rerun_files)} files found, but {num_concurrent} batches were requested")
        print(f"This likely means {num_concurrent - len(rerun_files)} batch(es) failed or didn't produce output")
    elif len(rerun_files) > num_concurrent:
        print(f"NOTE: Found {len(rerun_files)} files (more than {num_concurrent} batches)")
        print(f"This can happen when batches finish at the same timestamp")

    # Merge with original
    if len(rerun_files) > 0:
        # Show sample of files to be merged
        print(f"\nRe-run files to be merged ({len(rerun_files)} total):")
        for i, f in enumerate(rerun_files[:5], 1):
            print(f"  {i}. {os.path.basename(f)}")
        if len(rerun_files) > 5:
            print(f"  ... and {len(rerun_files) - 5} more")

        merge = input("\nMerge re-run results with original file? (y/n): ").strip().lower()

        if merge in ['y', 'yes']:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            merged_path = os.path.join(OUTPUT_FOLDER, f"book_prices_RERUN_MERGED_{timestamp}.xlsx")
            result = merge_rerun_results(excel_file, rerun_files, merged_path)

            if result:
                # Add small delay for Windows file system to release locks
                print("\nWaiting for file handles to be released...")
                gc.collect()
                time.sleep(3)

                delete_rerun = input("\nDelete individual re-run batch files? (y/n): ").strip().lower()
                if delete_rerun in ['y', 'yes']:
                    print(f"Deleting {len(rerun_files)} batch files with retry logic...")
                    deleted_count = 0
                    failed_count = 0
                    failed_files = []

                    for file in rerun_files:
                        success, error = delete_file_with_retry(file, max_retries=5, delay=1.5)
                        if success:
                            deleted_count += 1
                            if deleted_count % 10 == 0:
                                print(f"  Progress: {deleted_count}/{len(rerun_files)} deleted...")
                        else:
                            failed_count += 1
                            failed_files.append((os.path.basename(file), error))

                    print(f"\nDeleted {deleted_count} file(s), {failed_count} failed")

                    if failed_files:
                        print("\nFailed to delete:")
                        for filename, error in failed_files[:10]:  # Show first 10
                            print(f"  - {filename}: {error}")
                        if len(failed_files) > 10:
                            print(f"  ... and {len(failed_files) - 10} more")
            else:
                print("\nWARNING: Merge failed! Re-run batch files were NOT deleted for safety.")

    print(f"\n{'='*60}")
    print("RE-RUN MODE COMPLETED")
    print(f"{'='*60}")

def merge_excel_results(output_files, merged_output_path):
    """Merge multiple Excel result files into one"""
    print("\nMerging results...")
    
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
    
    for file_path in output_files:
        if not os.path.exists(file_path):
            print(f"  Warning: {file_path} not found")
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
            print(f"  Error reading {file_path}: {str(e)}")
        finally:
            # Explicitly close the file handle
            if xls is not None:
                xls.close()
    
    # Force garbage collection to release file handles
    gc.collect()

    # Check if we have any data to merge
    if not all_summaries:
        print("ERROR: No valid data found in any of the output files. Cannot create merge.")
        return None

    # Combine all dataframes
    merged_summary = pd.concat(all_summaries, ignore_index=True) if all_summaries else pd.DataFrame()
    merged_walmart = pd.concat(all_walmart, ignore_index=True) if all_walmart else pd.DataFrame()
    merged_amazon = pd.concat(all_amazon, ignore_index=True) if all_amazon else pd.DataFrame()
    merged_google = pd.concat(all_google, ignore_index=True) if all_google else pd.DataFrame()
    merged_walmart_titles = pd.concat(all_walmart_titles, ignore_index=True) if all_walmart_titles else pd.DataFrame()
    merged_amazon_titles = pd.concat(all_amazon_titles, ignore_index=True) if all_amazon_titles else pd.DataFrame()
    
    # Remove duplicates
    if not merged_summary.empty:
        merged_summary = merged_summary.drop_duplicates(subset=['ISBN'], keep='first')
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
        'Total ISBNs': total_stats['Total ISBNs'],
        'API Calls': total_stats['API Calls'],
        'Duration (seconds)': round(total_stats['Duration (seconds)'], 2),
        'Walmart Results': total_stats['Walmart Results'],
        'Amazon Results': total_stats['Amazon Results'],
        'Google Results': total_stats['Google Results'],
        'Total Results': total_stats['Walmart Results'] + total_stats['Amazon Results'] + total_stats['Google Results'],
        'Note': f'Merged from {len(output_files)} concurrent batches'
    }])
    
    # Write merged file
    try:
        with pd.ExcelWriter(merged_output_path, engine='openpyxl') as writer:
            if not merged_summary.empty:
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

        print(f"Merged results saved to: {merged_output_path}")
        return merged_output_path
    except Exception as e:
        print(f"ERROR: Failed to write merged file: {str(e)}")
        return None

def main():
    print("="*60)
    print("CONCURRENT BATCH LAUNCHER")
    print("="*60)

    # Select program to run
    script_name, program_type = select_program()

    if not script_name:
        print("Exiting...")
        return

    print(f"\nSelected: {script_name}")

    # Check if book search was selected and offer re-run mode
    if program_type == "book_search":
        print("\n" + "="*60)
        print("SELECT MODE")
        print("="*60)
        print("1. Normal mode - Search new ISBNs")
        print("2. Re-run mode - Fill missing prices from existing file")

        mode = input("\nSelect mode (1/2): ").strip()

        if mode == "2":
            run_rerun_mode()
            return
    
    # Load ISBNs
    print(f"\nLoading ISBNs from: {CKB_CSV_PATH}")
    
    custom_path = input(f"Use default path? (y/n): ").strip().lower()
    if custom_path in ['n', 'no']:
        csv_path = input("Enter path to CKB CSV: ").strip()
    else:
        csv_path = CKB_CSV_PATH
    
    full_isbn_list = load_isbn_list(csv_path)
    
    if not full_isbn_list:
        print("Failed to load ISBNs")
        return
    
    print(f"Loaded {len(full_isbn_list)} ISBNs")
    
    # Get range selection
    use_all = input(f"\nProcess all {len(full_isbn_list)} ISBNs? (y/n): ").strip().lower()
    
    if use_all not in ['y', 'yes']:
        try:
            start_idx = int(input(f"Start index [0]: ").strip() or "0")
            end_idx = int(input(f"End index [{len(full_isbn_list)}]: ").strip() or str(len(full_isbn_list)))
            full_isbn_list = full_isbn_list[start_idx:end_idx]
            print(f"Selected {len(full_isbn_list)} ISBNs (index {start_idx} to {end_idx-1})")
        except ValueError:
            print("Invalid input, using all ISBNs")
    
    # Get number of concurrent instances
    num_concurrent = input(f"\nNumber of concurrent instances (1-{MAX_CONCURRENT}): ").strip()
    
    try:
        num_concurrent = int(num_concurrent)
        if num_concurrent < 1 or num_concurrent > MAX_CONCURRENT:
            num_concurrent = min(MAX_CONCURRENT, len(full_isbn_list))
            print(f"Using {num_concurrent} concurrent instances")
    except ValueError:
        num_concurrent = min(5, len(full_isbn_list))
        print(f"Using default: {num_concurrent} concurrent instances")
    
    # Limit to number of ISBNs
    num_concurrent = min(num_concurrent, len(full_isbn_list))

    # Get retailer selection (only for book search)
    retailers = "R"  # Default for review scraper
    if program_type == "book_search":
        print("\nRetailer selection for all batches:")
        print("R = Recommended (Walmart + Amazon + Target)")
        print("A = All retailers")
        print("C = Custom selection (you'll need to modify the script)")
        retailers = input("Select (R/A): ").strip().upper() or "R"
    
    # Split ISBNs into batches
    print(f"\nSplitting {len(full_isbn_list)} ISBNs into {num_concurrent} batches...")
    isbn_batches = split_list(full_isbn_list, num_concurrent)
    
    for i, batch in enumerate(isbn_batches, 1):
        print(f"  Batch {i}: {len(batch)} ISBNs")
    
    confirm = input(f"\nReady to launch {num_concurrent} concurrent searches? (y/n): ").strip().lower()
    if confirm not in ['y', 'yes']:
        print("Cancelled")
        return
    
    # Create temporary ISBN files
    print("\nCreating temporary ISBN files...")
    temp_files = []
    temp_files_map = {}  # Map batch_num -> temp_file for retries
    for i, batch in enumerate(isbn_batches, 1):
        temp_file = create_temp_isbn_file(batch, i)
        temp_files.append(temp_file)
        temp_files_map[i] = temp_file
        print(f"  Batch {i}: {temp_file}")
    
    # Create batch tracker
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    tracker = BatchTracker(num_concurrent, OUTPUT_FOLDER)
    manifest_file = tracker.create_manifest(run_id)
    print(f"Created batch tracking manifest: {manifest_file}")

    # Launch all instances concurrently using threading
    print(f"\nLaunching {num_concurrent} concurrent search instances...")
    print("This may take a while depending on the number of ISBNs per batch...")

    results = {}
    threads = []

    def run_batch(batch_num, isbn_file, batch_isbn_count):
        success, stdout, stderr, output_file = run_search_instance(
            batch_num, isbn_file, retailers, OUTPUT_FOLDER, script_name, tracker, batch_isbn_count
        )
        results[batch_num] = (success, stdout, stderr, output_file)

    # Record start time
    start_time = time.time()

    # Start all threads
    for i, (temp_file, batch) in enumerate(zip(temp_files, isbn_batches), 1):
        batch_isbn_count = len(batch)
        thread = threading.Thread(target=run_batch, args=(i, temp_file, batch_isbn_count))
        thread.start()
        threads.append(thread)
        time.sleep(1)  # Small delay between launches

    # Wait for all to complete
    for thread in threads:
        thread.join()

    end_time = time.time()
    total_time = end_time - start_time
    
    # Use tracker to print summary
    successful, failed, pending = tracker.print_summary()
    print(f"Total time: {total_time:.1f} seconds ({total_time/60:.1f} minutes)")
    print(f"Average time per batch: {total_time/len(results):.1f} seconds")

    # Log failed batches
    if failed > 0 or pending > 0:
        # Save error log
        error_log_path = os.path.join(OUTPUT_FOLDER, f"batch_errors_{run_id}.txt")
        with open(error_log_path, 'w', encoding='utf-8') as f:
            for batch_num, (success, stdout, stderr, output_file) in results.items():
                if not success:
                    f.write(f"{'='*60}\n")
                    f.write(f"BATCH {batch_num} - FAILED\n")
                    f.write(f"{'='*60}\n\n")
                    f.write(f"STDOUT:\n{stdout}\n\n")
                    f.write(f"STDERR:\n{stderr}\n\n")
        print(f"\nError details saved to: {error_log_path}")

        # Offer to retry failed batches
        retry = input(f"\nRetry {failed + pending} failed/pending batches? (y/n): ").strip().lower()
        if retry in ['y', 'yes']:
            retry_success = retry_failed_batches(tracker, isbn_batches, temp_files_map, retailers, script_name, max_retries=2)
            if retry_success:
                print("\nAll batches completed successfully after retries!")
            else:
                print("\nSome batches still failed after retries. Check the error log for details.")

    # Clean up temp files
    print("\nCleaning up temporary files...")
    for temp_file in temp_files:
        try:
            os.remove(temp_file)
        except:
            pass

    # Get output files - use both tracker and actual file scan for reliability
    print("\nFinding output files...")

    # Method 1: Get files from tracker
    tracked_files = tracker.get_output_files()
    print(f"  Tracker found: {len(tracked_files)} files")

    # Method 2: Scan output folder for files created during this run
    # Look for files created after start_time (with 5 second buffer before)
    actual_files = []
    output_path = Path(OUTPUT_FOLDER)

    # Determine file pattern based on program type
    # Include patterns for batch-numbered files
    if program_type == "book_search":
        search_patterns = [
            f"book_prices_*batch*_{run_id[:8]}_*.xlsx",  # Batch-numbered files
            f"book_prices_*_{run_id[:8]}_*.xlsx"  # Non-batch files (fallback)
        ]
    else:  # review_scraper
        search_patterns = [
            f"target_reviews_*batch*{run_id[:8]}*.csv",  # Batch-numbered files
            f"target_reviews_*{run_id[:8]}*.csv",  # Non-batch files (fallback)
            f"target_reviews_{run_id[:8]}*.csv"
        ]

    for pattern in search_patterns:
        for file_path in output_path.glob(pattern):
            # Skip MERGED and RERUN files
            if "MERGED" in file_path.name or "RERUN" in file_path.name:
                continue
            # Check if file was created during our run (with buffer)
            if file_path.stat().st_mtime >= (start_time - 5):
                actual_files.append(str(file_path))

    # Remove duplicates and combine
    all_files = list(set(tracked_files + actual_files))

    print(f"  Actual scan found: {len(actual_files)} files")
    print(f"  Total unique files: {len(all_files)} (expected {num_concurrent})")

    # Use the larger set (actual files usually more accurate)
    output_files = all_files if len(all_files) >= len(tracked_files) else tracked_files

    if len(output_files) < num_concurrent:
        print(f"WARNING: Only {len(output_files)} files found, but {num_concurrent} batches were requested")
        print(f"This likely means {num_concurrent - len(output_files)} batch(es) failed or didn't produce output")
    elif len(output_files) > num_concurrent:
        print(f"NOTE: Found {len(output_files)} files (more than {num_concurrent} batches)")
        print(f"This can happen when batches finish at the same timestamp")
    
    # Offer to merge results
    if len(output_files) == 0:
        print("\nWARNING: No output files found! Cannot merge.")
        print("Check the error log and batch manifest for details.")
    elif len(output_files) == 1:
        print(f"\nOnly 1 output file found: {os.path.basename(output_files[0])}")
        print("Nothing to merge. This file is your result.")
    elif len(output_files) > 1:
        # Show sample of files to be merged
        print(f"\nFiles to be merged ({len(output_files)} total):")
        for i, f in enumerate(output_files[:5], 1):
            print(f"  {i}. {os.path.basename(f)}")
        if len(output_files) > 5:
            print(f"  ... and {len(output_files) - 5} more")

        merge = input("\nMerge all results into single file? (y/n): ").strip().lower()

        if merge in ['y', 'yes']:
            # Verify files exist before merging
            missing_files = [f for f in output_files if not os.path.exists(f)]
            if missing_files:
                print(f"\nWARNING: {len(missing_files)} file(s) no longer exist:")
                for f in missing_files[:5]:
                    print(f"  - {os.path.basename(f)}")
                if len(missing_files) > 5:
                    print(f"  ... and {len(missing_files) - 5} more")

                # Filter out missing files
                output_files = [f for f in output_files if os.path.exists(f)]
                print(f"\nProceeding with {len(output_files)} existing files...")

            if len(output_files) == 0:
                print("ERROR: No files available to merge!")
            else:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

                # Choose merge function and output filename based on program type
                if program_type == "book_search":
                    merged_path = os.path.join(OUTPUT_FOLDER, f"book_prices_MERGED_{num_concurrent}batches_{timestamp}.xlsx")
                    result = merge_excel_results(output_files, merged_path)
                else:  # review_scraper
                    merged_path = os.path.join(OUTPUT_FOLDER, f"target_reviews_MERGED_{num_concurrent}batches_{timestamp}.csv")
                    result = merge_csv_results(output_files, merged_path)

                # Only offer to delete if merge was successful
                if result:
                    # Add small delay for Windows file system to release locks
                    print("\nWaiting for file handles to be released...")
                    gc.collect()
                    time.sleep(3)

                    delete_individuals = input("\nDelete individual batch files? (y/n): ").strip().lower()
                    if delete_individuals in ['y', 'yes']:
                        print(f"Deleting {len(output_files)} batch files with retry logic...")
                        deleted_count = 0
                        failed_count = 0
                        failed_files = []

                        for file in output_files:
                            success, error = delete_file_with_retry(file, max_retries=5, delay=1.5)
                            if success:
                                deleted_count += 1
                                if deleted_count % 10 == 0:
                                    print(f"  Progress: {deleted_count}/{len(output_files)} deleted...")
                            else:
                                failed_count += 1
                                failed_files.append((os.path.basename(file), error))

                        print(f"\nDeleted {deleted_count} file(s), {failed_count} failed")

                        if failed_files:
                            print("\nFailed to delete:")
                            for filename, error in failed_files[:10]:  # Show first 10
                                print(f"  - {filename}: {error}")
                            if len(failed_files) > 10:
                                print(f"  ... and {len(failed_files) - 10} more")
                else:
                    print("\nWARNING: Merge failed! Batch files were NOT deleted for safety.")
    
    print(f"\n{'='*60}")
    print("CONCURRENT SEARCH COMPLETED")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()