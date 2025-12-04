# -*- coding: utf-8 -*-
"""
Streamlined Master Book Price Search Script
Searches Walmart, Amazon, and Google Shopping for book prices by ISBN

@author: bthomas
"""

import serpapi
from serpapi import GoogleSearch
import pandas as pd
import numpy as np
import os
from datetime import datetime
from difflib import SequenceMatcher
import re
import json
import shutil

# ===== CONFIGURATION =====
TITLE_SIMILARITY_THRESHOLD = 0.350
INCLUDE_AMAZON_UNFILTERED = False
CKB_CSV_PATH = r"D:\Transfer Box\AI DOC\AI PROJECTS\SERPAPI\serpapi-ckb-file.csv"
API_KEY = "ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a"
API_DELAY = 0.5  # Delay in seconds between API calls to avoid rate limiting

api_call_counter = {"count": 0}

# ===== UTILITY FUNCTIONS =====

def convert_isbn13_to_isbn10(isbn13):
    """Convert ISBN-13 to ISBN-10"""
    if not isbn13 or len(isbn13) != 13 or not isbn13.startswith('978'):
        return None

    # Take the middle 9 digits (after 978 prefix, before check digit)
    isbn_10_base = isbn13[3:12]

    # Calculate ISBN-10 check digit
    check_sum = sum((10-i) * int(isbn_10_base[i]) for i in range(9)) % 11
    check_digit = 'X' if check_sum == 10 else str((11 - check_sum) % 11)

    return isbn_10_base + check_digit

def similarity(a, b):
    """Calculate similarity between two strings"""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()

def safe_api_call(search_params, max_retries=3, delay=API_DELAY):
    """
    Safely execute an API call with retry logic and rate limiting
    Returns: (success: bool, results: dict or None, error_message: str or None)
    """
    import time

    for attempt in range(max_retries):
        try:
            # Add delay before API call to avoid rate limiting
            if attempt > 0:
                wait_time = delay * (2 ** attempt)  # Exponential backoff
                print(f"    Retrying in {wait_time:.1f}s (attempt {attempt + 1}/{max_retries})...")
                time.sleep(wait_time)
            else:
                time.sleep(delay)

            search = GoogleSearch(search_params)
            api_call_counter["count"] += 1
            results = search.get_dict()

            return True, results, None

        except KeyboardInterrupt:
            return False, None, "Interrupted by user"
        except Exception as e:
            error_msg = str(e)
            if attempt < max_retries - 1:
                print(f"    API error: {error_msg}")
            else:
                return False, None, f"API call failed after {max_retries} attempts: {error_msg}"

    return False, None, "Max retries exceeded"

def find_best_match_from_df(title, titles_df, isbn, similarity_threshold=None):
    """Find the best matching title from a DataFrame"""
    if similarity_threshold is None:
        similarity_threshold = TITLE_SIMILARITY_THRESHOLD

    isbn_titles = titles_df[titles_df['isbn'] == isbn]
    if isbn_titles.empty:
        return None, 0

    best_match = None
    best_similarity = 0

    for _, row in isbn_titles.iterrows():
        sim = similarity(title, row['title'])
        if sim > best_similarity and sim >= similarity_threshold:
            best_similarity = sim
            best_match = row

    return best_match, best_similarity

def select_best_price_match(results_df, isbn):
    """Select the best price match from multiple results"""
    if results_df.empty:
        return None
    
    isbn_results = results_df[results_df['isbn'] == isbn].copy()
    if isbn_results.empty:
        return None
    
    isbn_results['price_numeric'] = pd.to_numeric(
        isbn_results['price'].astype(str).str.replace(r'[$,]', '', regex=True),
        errors='coerce'
    )
    
    valid_price_results = isbn_results[
        (isbn_results['price_numeric'].notna()) & 
        (isbn_results['price_numeric'] > 0)
    ].copy()
    
    if valid_price_results.empty:
        return None
    
    # Prefer prices <= $30 with similarity boost
    valid_price_results['adjusted_similarity'] = valid_price_results.apply(
        lambda row: row['title_similarity'] + (0.1 if row['price_numeric'] <= 30 else -0.2), 
        axis=1
    )
    
    best_match_idx = valid_price_results['adjusted_similarity'].idxmax()
    return valid_price_results.loc[best_match_idx]

def load_trusted_list(csv_path, title_column):
    """Load the trusted list CSV file for retry searches"""
    try:
        df = pd.read_csv(csv_path)
        
        if 'upc' not in df.columns or title_column not in df.columns:
            print(f"Warning: CSV file missing required columns")
            return None
            
        isbn_to_title = {}
        for _, row in df.iterrows():
            upc = str(row['upc']).strip()
            descr = str(row[title_column]).strip()
            
            if upc and upc != 'nan' and descr and descr != 'nan':
                isbn_to_title[upc] = descr
        
        print(f"Loaded {len(isbn_to_title)} ISBN->title mappings from trusted list")
        return isbn_to_title
        
    except Exception as e:
        print(f"Error loading trusted list: {str(e)}")
        return None

def extract_all_text(text_blocks):
    """Extract all text from Google AI text_blocks structure"""
    all_text = []
    
    for block in text_blocks:
        if isinstance(block, dict):
            if block.get('type') == 'paragraph' and 'snippet' in block:
                all_text.append(block['snippet'])
            elif block.get('type') == 'list' and 'list' in block:
                for list_item in block['list']:
                    if isinstance(list_item, dict) and 'snippet' in list_item:
                        all_text.append(list_item['snippet'])
            elif 'snippet' in block:
                all_text.append(block['snippet'])
    
    return all_text

def find_prices_in_text(text_list, filter_ebook=False):
    """Find all prices in a list of text strings, optionally filtering out ebook prices"""
    all_prices = []
    combined_text = " ".join(text_list)

    # Keywords that indicate ebook/digital formats
    ebook_keywords = [
        'ebook', 'e-book', 'kindle', 'nook', 'digital', 'audiobook',
        'audio book', 'epub', 'pdf download', 'digital edition',
        'kindle edition', 'digital format', 'electronic book'
    ]

    patterns = [
        r'(?:available\s+at\s+\w+\s+for|Target\s+listing:|Price:|List\s+Price:|MSRP:|Cost:)\s*(?:It\s+is\s+available\s+at\s+\w+\s+for\s+)?\$?([\d,]+\.?\d*)',
        r'for\s+\$?([\d,]+\.?\d*)',
        r'\$([\d,]+\.?\d*)',
        r'USD\s+([\d,]+\.?\d*)',
        r'(?:^|\s)([\d,]+\.\d{2})(?=\s|$)'
    ]

    for pattern in patterns:
        for match in re.finditer(pattern, combined_text, re.IGNORECASE):
            price_num = match.group(1) if match.lastindex else match.group(0)

            if price_num:
                try:
                    price_float = float(price_num.replace('$', '').replace(',', ''))
                    if 0.01 <= price_float <= 999.99:
                        # If filtering ebooks, check context around the price
                        if filter_ebook:
                            # Get 200 characters before and after the match
                            start_pos = max(0, match.start() - 200)
                            end_pos = min(len(combined_text), match.end() + 200)
                            context = combined_text[start_pos:end_pos].lower()

                            # Check if any ebook keywords appear near this price
                            is_ebook = any(keyword in context for keyword in ebook_keywords)

                            if is_ebook:
                                continue  # Skip this price

                        all_prices.append(price_float)
                except ValueError:
                    continue

    return all_prices

# ===== INPUT FUNCTIONS =====

def load_ckb_isbn_list(csv_path):
    """Load ISBN list from the CKB CSV file"""
    try:
        df = pd.read_csv(csv_path)
        
        if 'upc' not in df.columns:
            print(f"Error: CSV file missing required column 'upc'")
            return None
            
        isbn_list = []
        for upc in df['upc'].dropna().unique():
            upc_str = str(upc).strip()
            if upc_str and upc_str != 'nan' and len(upc_str) >= 10:
                isbn_list.append(upc_str)
        
        print(f"Loaded {len(isbn_list)} unique ISBNs from CKB file")
        
        if isbn_list:
            sample_size = min(5, len(isbn_list))
            print(f"Sample ISBNs: {isbn_list[:sample_size]}")
        
        return isbn_list
        
    except FileNotFoundError:
        print(f"Error: CKB file not found at {csv_path}")
        return None
    except Exception as e:
        print(f"Error loading CKB file: {str(e)}")
        return None

def get_isbn_input():
    """Get ISBN list from user"""
    print("\n" + "="*60)
    print("ISBN INPUT OPTIONS")
    print("="*60)
    print("1. Enter ISBNs manually")
    print("2. Load from text file")
    print("3. Use sample ISBNs")
    print("4. Load all from CKB CSV")
    print("5. Load from CKB CSV with range")
    print("6. Re-run mode (load ISBNs + title mappings + per-ISBN retailers)")

    while True:
        choice = input("\nSelect option (1-6): ").strip()
        
        if choice == "1":
            print("\nEnter ISBNs (one per line, press Enter twice when done):")
            isbn_list = []
            while True:
                isbn = input().strip()
                if not isbn:
                    break
                isbn_list.append(isbn)
            
            if isbn_list:
                return isbn_list
            print("No ISBNs entered. Please try again.")
            
        elif choice == "2":
            file_path = input("\nEnter path to text file: ").strip()
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    isbn_list = [isbn.strip() for isbn in f.read().split('\n') if isbn.strip()]
                
                if isbn_list:
                    print(f"Loaded {len(isbn_list)} ISBNs from file")
                    return isbn_list
                print("No ISBNs found in file.")
            except FileNotFoundError:
                print("File not found.")
                
        elif choice == "3":
            return [
                "9780316669467", "9780345483447", "9780345519467",
                "9780345530820", "9780345533456", "9780349132877"
            ]
            
        elif choice == "4":
            use_default = input(f"Use default path? (y/n): ").strip().lower()
            ckb_path = CKB_CSV_PATH if use_default in ['y', 'yes', ''] else input("Enter path: ").strip()
            
            isbn_list = load_ckb_isbn_list(ckb_path)
            if not isbn_list:
                continue
            
            if len(isbn_list) > 50:
                print(f"\nFound {len(isbn_list)} ISBNs.")
                limit = input("Limit number of ISBNs? (y/n): ").strip().lower()
                
                if limit in ['y', 'yes']:
                    while True:
                        try:
                            max_isbns = int(input(f"Enter max ISBNs (1-{len(isbn_list)}): "))
                            if 1 <= max_isbns <= len(isbn_list):
                                return isbn_list[:max_isbns]
                        except ValueError:
                            print("Please enter a valid number")
            
            return isbn_list
        
        elif choice == "5":
            use_default = input(f"Use default path? (y/n): ").strip().lower()
            ckb_path = CKB_CSV_PATH if use_default in ['y', 'yes', ''] else input("Enter path: ").strip()

            isbn_list = load_ckb_isbn_list(ckb_path)
            if not isbn_list:
                continue

            print(f"Total ISBNs: {len(isbn_list)}")
            print("\nSample ISBNs:")
            for i in range(0, min(20, len(isbn_list)), 5):
                print(f"  Index {i}: {isbn_list[i]}")

            start_idx = input(f"\nStart index [0]: ").strip()
            start_idx = int(start_idx) if start_idx else 0

            end_idx = input(f"End index [{len(isbn_list)}]: ").strip()
            end_idx = int(end_idx) if end_idx else len(isbn_list)

            return isbn_list[start_idx:end_idx]

        elif choice == "6":
            # Re-run mode
            isbn_file = input("\nEnter path to ISBN file: ").strip().strip('"')
            title_file = input("Enter path to title mappings JSON: ").strip().strip('"')
            retailers_file = input("Enter path to retailers per ISBN JSON: ").strip().strip('"')

            try:
                # Load ISBN list
                with open(isbn_file, 'r', encoding='utf-8') as f:
                    isbn_list = [line.strip() for line in f if line.strip()]

                # Load title mappings
                with open(title_file, 'r', encoding='utf-8') as f:
                    title_mappings = json.load(f)

                # Load retailers per ISBN
                with open(retailers_file, 'r', encoding='utf-8') as f:
                    retailers_per_isbn = json.load(f)

                print(f"\nLoaded {len(isbn_list)} ISBNs")
                print(f"Loaded {len(title_mappings)} title mappings")
                print(f"Loaded {len(retailers_per_isbn)} retailer configs")

                return isbn_list, title_mappings, retailers_per_isbn

            except FileNotFoundError as e:
                print(f"Error: File not found - {e}")
            except json.JSONDecodeError as e:
                print(f"Error: Invalid JSON file - {e}")
            except Exception as e:
                print(f"Error: {e}")

def get_retailer_selection():
    """Select which retailers to search"""
    print("\n" + "="*60)
    print("RETAILER SELECTION")
    print("="*60)
    print("1. Walmart (API)")
    print("2. Amazon (API)")
    print("3. Target (Google Shopping)")
    print("4. Barnes & Noble (Google Shopping)")
    
    retailers = {
        '1': {'name': 'Walmart', 'enabled': False},
        '2': {'name': 'Amazon', 'enabled': False}, 
        '3': {'name': 'Target', 'enabled': False},
        '4': {'name': 'Barnes & Noble', 'enabled': False}
    }
    
    choice = input("\nA=All, R=Recommended (1+2+3), C=Custom: ").strip().upper()
    
    if choice == "A":
        for key in retailers:
            retailers[key]['enabled'] = True
    elif choice == "R":
        retailers['1']['enabled'] = True
        retailers['2']['enabled'] = True
        retailers['3']['enabled'] = True
    elif choice == "C":
        selections = input("Enter numbers (e.g., 1,2): ").strip().split(',')
        for sel in selections:
            if sel.strip() in retailers:
                retailers[sel.strip()]['enabled'] = True
    
    enabled = [r['name'] for r in retailers.values() if r['enabled']]
    print(f"\nSelected: {', '.join(enabled)}")
    
    return retailers

def get_search_configuration():
    """Get search configuration"""
    print("\n" + "="*60)
    print("SEARCH CONFIGURATION")
    print("="*60)
    
    print(f"Title similarity threshold [{TITLE_SIMILARITY_THRESHOLD}]: ", end='')
    threshold_input = input().strip()
    threshold = float(threshold_input) if threshold_input and 0.1 <= float(threshold_input) <= 1.0 else TITLE_SIMILARITY_THRESHOLD
    
    print(f"Include Amazon unfiltered results? (y/n) [{'y' if INCLUDE_AMAZON_UNFILTERED else 'n'}]: ", end='')
    unfiltered_input = input().strip().lower()
    unfiltered = unfiltered_input in ['y', 'yes'] if unfiltered_input else INCLUDE_AMAZON_UNFILTERED
    
    return threshold, unfiltered

# ===== SEARCH FUNCTIONS =====

def search_walmart_api(isbn_list, api_key, title_mappings=None):
    """Search Walmart for ISBNs"""
    walmart_results = []

    # Use title_mappings if provided, otherwise load from CKB
    if title_mappings:
        trusted_list = title_mappings
    else:
        trusted_list = load_trusted_list(CKB_CSV_PATH, 'DescrWithFormat')

    base_params = {"engine": "walmart", "api_key": api_key}
    
    for isbn in isbn_list:
        print(f"Searching Walmart for ISBN: {isbn}")

        # Primary ISBN search
        isbn_found_price = False
        success, results, error = safe_api_call({**base_params, "query": isbn})

        if success and results:
            if "organic_results" in results:
                # First pass: Collect Walmart.com results (priority)
                walmart_com_results = []
                other_seller_results = []

                for idx, result in enumerate(results["organic_results"], 1):
                    title = result.get("title", "")

                    # Skip Pre-Owned items
                    if "Pre-Owned" in title or "pre-owned" in title.lower():
                        continue

                    # Extract offer_price - must check if primary_offer exists AND is truthy
                    offer_price = None
                    if "primary_offer" in result and result["primary_offer"]:
                        offer_price = result["primary_offer"].get("offer_price")

                    result_data = {
                        "isbn": isbn,
                        "source": "Walmart API",
                        "search_method": "ISBN",
                        "position": idx,
                        "title": title,
                        "offer_price": offer_price,
                        "regular_price": result.get("price", ""),
                        "product_id": result.get("product_id", ""),
                        "link": result.get("link", ""),
                        "rating": result.get("rating", ""),
                        "reviews": result.get("reviews", ""),
                        "seller_name": result.get("seller_name", "")
                    }

                    # Separate by seller
                    if result.get("seller_name") == "Walmart.com":
                        walmart_com_results.append(result_data)
                        if offer_price:
                            isbn_found_price = True
                    else:
                        other_seller_results.append(result_data)
                        if offer_price:
                            isbn_found_price = True

                # Add Walmart.com results first (priority), then other sellers
                walmart_results.extend(walmart_com_results)
                walmart_results.extend(other_seller_results)
        else:
            print(f"  Error: {error}")

        # CSV Retry if no price found
        if not isbn_found_price and trusted_list and isbn in trusted_list:
            print(f"  Retrying with trusted title...")
            success, results, error = safe_api_call({**base_params, "query": trusted_list[isbn]})

            if success and results:

                if "organic_results" in results:
                    # First pass: Collect Walmart.com results (priority)
                    walmart_com_retry = []
                    other_seller_retry = []

                    for idx, result in enumerate(results["organic_results"], 1):
                        title = result.get("title", "")

                        # Skip Pre-Owned items
                        if "Pre-Owned" in title or "pre-owned" in title.lower():
                            continue

                        offer_price = None
                        if "primary_offer" in result and result["primary_offer"]:
                            offer_price = result["primary_offer"].get("offer_price")

                        result_data = {
                            "isbn": isbn,
                            "source": "Walmart API",
                            "search_method": "CSV Retry",
                            "position": idx,
                            "title": title,
                            "offer_price": offer_price,
                            "regular_price": result.get("price", ""),
                            "product_id": result.get("product_id", ""),
                            "link": result.get("link", ""),
                            "rating": result.get("rating", ""),
                            "reviews": result.get("reviews", ""),
                            "retry_search_title": trusted_list[isbn],
                            "seller_name": result.get("seller_name", "")
                        }

                        # Separate by seller
                        if result.get("seller_name") == "Walmart.com":
                            walmart_com_retry.append(result_data)
                            if offer_price:
                                print(f"  Retry successful! Price: {offer_price} (Walmart.com)")
                        else:
                            other_seller_retry.append(result_data)
                            if offer_price:
                                print(f"  Retry successful! Price: {offer_price} (Other seller: {result.get('seller_name')})")

                    # Add Walmart.com results first (priority), then other sellers
                    walmart_results.extend(walmart_com_retry)
                    walmart_results.extend(other_seller_retry)
            else:
                print(f"  Retry error: {error}")
    
    return walmart_results

def search_amazon_api(isbn_list, api_key, walmart_titles_df, include_unfiltered=False, similarity_threshold=None):
    """Search Amazon for ISBNs - Amazon.com direct seller only"""
    if similarity_threshold is None:
        similarity_threshold = TITLE_SIMILARITY_THRESHOLD
    
    amazon_results = []
    trusted_list = load_trusted_list(CKB_CSV_PATH, 'DESCR')
    
    base_params = {"engine": "amazon", "api_key": api_key}
    
    for isbn in isbn_list:
        print(f"Searching Amazon for ISBN: {isbn}")

        # Try both ISBN-13 and ISBN-10 searches
        search_attempts = [isbn]
        isbn_10 = convert_isbn13_to_isbn10(isbn)
        if isbn_10:
            search_attempts.append(isbn_10)

        best_match_overall = None
        best_similarity_overall = 0
        isbn_found_price = False

        for search_isbn in search_attempts:
            if search_isbn != isbn:
                print(f"  Retrying with ISBN-10: {search_isbn}")

            success, results, error = safe_api_call({**base_params, "k": search_isbn})

            if success and results:
                best_match = None
                best_similarity = 0

                if "organic_results" in results:
                    for idx, result in enumerate(results["organic_results"], 1):
                        result_title = result.get("title", "")
                        result_asin = result.get("asin", "")

                        # Check if ASIN matches either ISBN-13 or ISBN-10
                        asin_matches_isbn = (result_asin == isbn or result_asin == isbn_10)

                        # ===== FILTER FOR AMAZON.COM DIRECT SELLER ONLY =====
                        seller = result.get("seller", "")

                        if seller and "Amazon.com" not in seller:
                            if not asin_matches_isbn:  # Only skip if ASIN doesn't match
                                continue

                        sold_by = result.get("sold_by", "")
                        if sold_by and "Amazon.com" not in sold_by:
                            if not asin_matches_isbn:  # Only skip if ASIN doesn't match
                                continue
                        # ===================================================

                        # Calculate similarity for this result
                        walmart_match = None
                        sim_score = 0.8
                        matched_title = f"ISBN Match: {isbn}"

                        # Boost similarity if ASIN matches ISBN
                        if asin_matches_isbn:
                            sim_score = 0.95
                            matched_title = f"ASIN/ISBN Exact Match: {search_isbn}"
                        elif not walmart_titles_df.empty:
                            walmart_match, sim_score = find_best_match_from_df(result_title, walmart_titles_df, isbn, similarity_threshold)
                            if walmart_match is not None:
                                matched_title = walmart_match['title']
                            else:
                                sim_score = 0.7
                                matched_title = f"ISBN Direct Match: {isbn}"

                        # Keep track of the best match
                        if sim_score > best_similarity:
                            best_similarity = sim_score
                            best_match = {
                                "isbn": isbn,
                                "source": "Amazon API",
                                "position": idx,
                                "title": result_title,
                                "search_type": f"ISBN-10: {search_isbn}" if search_isbn != isbn else "ISBN-13",
                                "walmart_matched_title": matched_title,
                                "title_similarity": round(sim_score, 3),
                                "filtered": True,
                                "price": result.get("price"),
                                "link": result.get("link", ""),
                                "rating": result.get("rating", ""),
                                "asin": result_asin,
                                "seller": seller,
                                "sold_by": sold_by
                            }

                            if result.get("price") and result.get("price") != "$0.00":
                                isbn_found_price = True

                        # Add unfiltered if requested
                        if include_unfiltered:
                            amazon_results.append({
                                "isbn": isbn,
                                "source": "Amazon API",
                                "position": idx,
                                "title": result_title,
                                "search_type": f"ISBN-10: {search_isbn}" if search_isbn != isbn else "ISBN-13",
                                "walmart_matched_title": "N/A (Unfiltered)",
                                "title_similarity": 0,
                                "filtered": False,
                                "price": result.get("price"),
                                "link": result.get("link", ""),
                                "rating": result.get("rating", ""),
                                "asin": result_asin,
                                "seller": seller,
                                "sold_by": sold_by
                            })

                    # Track the best match across all search attempts
                    if best_match and best_similarity > best_similarity_overall:
                        best_similarity_overall = best_similarity
                        best_match_overall = best_match

                    # If we found a price with ASIN match, stop searching
                    if isbn_found_price and best_match and best_match.get("asin") in [isbn, isbn_10]:
                        break
            else:
                print(f"  Error: {error}")

        # Add the best match from all attempts
        if best_match_overall is not None:
            amazon_results.append(best_match_overall)
        
        # Apply same seller filter to CSV Retry section...
    
    return amazon_results

def search_google_shopping(isbn_list, api_key, retailers_config, walmart_titles_df=None, amazon_titles_df=None, similarity_threshold=None, title_mappings=None):
    """Search Google Shopping for ISBNs with fallback methods when AI mode fails"""
    if similarity_threshold is None:
        similarity_threshold = TITLE_SIMILARITY_THRESHOLD

    google_results = []
    google_raw_results = []  # Store all raw results for outlier detection
    temp_results = {}

    retailers_to_search = []
    if retailers_config.get('3', {}).get('enabled'):
        retailers_to_search.append("Target")
    if retailers_config.get('4', {}).get('enabled'):
        retailers_to_search.append("Barnes & Noble")

    if not retailers_to_search:
        return google_results

    def get_book_title(isbn):
        # Check title_mappings first (for re-run mode)
        if title_mappings and isbn in title_mappings:
            return title_mappings[isbn]

        if walmart_titles_df is not None and not walmart_titles_df.empty:
            match = walmart_titles_df[walmart_titles_df['isbn'] == isbn]
            if not match.empty:
                return match['title'].iloc[0]

        if amazon_titles_df is not None and not amazon_titles_df.empty:
            match = amazon_titles_df[amazon_titles_df['isbn'] == isbn]
            if not match.empty:
                return match['title'].iloc[0]

        return None

    def extract_price_from_string(price_str):
        """Extract numeric price from various string formats"""
        if not price_str:
            return None
        price_match = re.search(r'\$?(\d+\.?\d*)', str(price_str))
        if price_match:
            try:
                price = float(price_match.group(1))
                if 0.01 <= price <= 999.99:
                    return price
            except ValueError:
                pass
        return None

    def is_correct_retailer(result_dict, retailer):
        """Check if a result is from the correct retailer"""
        text_to_check = ' '.join([
            result_dict.get('source', ''),
            result_dict.get('link', ''),
            result_dict.get('title', ''),
            result_dict.get('snippet', '')
        ]).lower()

        if retailer == "Target":
            return 'target.com' in text_to_check
        elif retailer == "Barnes & Noble":
            return any(x in text_to_check for x in ['barnesandnoble.com', 'bn.com'])
        return False

    def is_ebook_result(result_dict):
        """Check if result is for an ebook"""
        text = ' '.join([
            result_dict.get('title', ''),
            result_dict.get('snippet', '')
        ]).lower()
        ebook_keywords = ['ebook', 'e-book', 'kindle', 'nook', 'digital edition', 'audiobook']
        return any(kw in text for kw in ebook_keywords)

    def try_google_shopping_fallback(isbn, book_title, retailer):
        """Fallback #1: Try Google Shopping API (only when AI mode fails)"""
        print(f"  Trying Google Shopping fallback...")
        if book_title:
            query = f'{isbn} {book_title}'
        else:
            query = isbn

        success, response, error = safe_api_call({"engine": "google_shopping", "q": query, "api_key": api_key})

        if success and response:
            shopping_results = response.get("shopping_results", [])
            found_results = []

            for idx, item in enumerate(shopping_results[:10], 1):
                if not is_correct_retailer(item, retailer):
                    continue
                if retailer == "Barnes & Noble" and is_ebook_result(item):
                    continue

                price_float = extract_price_from_string(item.get('price'))
                if not price_float:
                    continue

                similarity_score = 0.5
                if book_title:
                    item_title = item.get('title', '')
                    similarity_score = SequenceMatcher(None, book_title.lower(), item_title.lower()).ratio()

                found_results.append({
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "Google Shopping Fallback",
                    "title": item.get('title', book_title or f"ISBN {isbn}"),
                    "position": idx,
                    "price": f"${price_float:.2f}",
                    "price_float": price_float,
                    "link": item.get('link', ''),
                    "snippet": item.get('snippet', '')[:500],
                    "search_query": query,
                    "book_title_used": book_title,
                    "price_source": "google_shopping_fallback",
                    "retailer_mentioned": True,
                    "title_similarity": round(similarity_score, 3)
                })
                print(f"    Found via Google Shopping: ${price_float:.2f}")

            return found_results
        else:
            print(f"    Google Shopping fallback error: {error}")
            return []

    def try_regular_google_fallback(isbn, book_title, retailer):
        """Fallback #2: Try regular Google with site: filter (only when other methods fail)"""
        print(f"  Trying regular Google fallback...")
        try:
            domain = "target.com" if retailer == "Target" else "barnesandnoble.com"
            if book_title:
                query = f'{isbn} {book_title} site:{domain}'
            else:
                query = f'{isbn} site:{domain}'

            search = GoogleSearch({"engine": "google", "q": query, "api_key": api_key})
            api_call_counter["count"] += 1
            response = search.get_dict()

            organic_results = response.get("organic_results", [])
            found_results = []

            for idx, item in enumerate(organic_results[:5], 1):
                if not is_correct_retailer(item, retailer):
                    continue
                if retailer == "Barnes & Noble" and is_ebook_result(item):
                    continue

                # Try to extract price from snippet or title
                text_to_search = item.get('snippet', '') + ' ' + item.get('title', '')
                price_patterns = [
                    r'\$(\d+\.\d{2})', r'USD\s*(\d+\.\d{2})',
                    r'Price:\s*\$?(\d+\.\d{2})', r'\$(\d+)'
                ]

                price_float = None
                for pattern in price_patterns:
                    match = re.search(pattern, text_to_search)
                    if match:
                        price_float = extract_price_from_string(match.group(1))
                        if price_float:
                            break

                if not price_float:
                    continue

                similarity_score = 0.5
                if book_title:
                    item_title = item.get('title', '')
                    similarity_score = SequenceMatcher(None, book_title.lower(), item_title.lower()).ratio()

                found_results.append({
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "Google Organic Fallback",
                    "title": item.get('title', book_title or f"ISBN {isbn}"),
                    "position": idx,
                    "price": f"${price_float:.2f}",
                    "price_float": price_float,
                    "link": item.get('link', ''),
                    "snippet": item.get('snippet', '')[:500],
                    "search_query": query,
                    "book_title_used": book_title,
                    "price_source": "google_organic_fallback",
                    "retailer_mentioned": True,
                    "title_similarity": round(similarity_score, 3)
                })
                print(f"    Found via regular Google: ${price_float:.2f}")

            return found_results
        except Exception as e:
            print(f"    Regular Google fallback error: {str(e)}")
            return []
    
    for isbn in isbn_list:
        book_title = get_book_title(isbn)
        
        for retailer in retailers_to_search:
            if book_title:
                clean_title = re.sub(r'[^\w\s-]', '', book_title).strip()
                #"{clean_title}" was pulled out of query line as it isn't helping target
                query = f'{isbn} "{clean_title}" {retailer} online-price release date street date price'
            else:
                query = f"{isbn} {retailer} price"
            
            if retailer == "Barnes & Noble":
                query += " -ebook"
                
            #if retailer == "Target":
                #query += " -street date 2023"
            
            print(f"Searching Google: {isbn} at {retailer}")
            
            try:
                search = GoogleSearch({"engine": "google_ai_mode", "q": query, "api_key": api_key})
                api_call_counter["count"] += 1
                results = search.get_dict()
                
                current_results = []
                text_blocks = results.get("text_blocks", [])
                
                if text_blocks:
                    all_text = extract_all_text(text_blocks)

                    if all_text:
                        # Filter ebook prices for Barnes & Noble
                        filter_ebooks = (retailer == "Barnes & Noble")
                        found_prices = find_prices_in_text(all_text, filter_ebook=filter_ebooks)
                        combined_text = " ".join(all_text)
                        retailer_mentioned = retailer.lower() in combined_text.lower()
                        
                        if found_prices:
                            for idx, price_float in enumerate(found_prices, 1):
                                # Calculate similarity if we have a reference title
                                similarity_score = 0.5  # Default score
                                if book_title and combined_text:
                                    # Simple similarity check - you can replace with your actual similarity function
                                    from difflib import SequenceMatcher
                                    similarity_score = SequenceMatcher(None, book_title.lower(), combined_text.lower()).ratio()
                                
                                current_results.append({
                                    "isbn": isbn,
                                    "searched_store": retailer,
                                    "source": "Google AI Text Block",
                                    "title": book_title or f"ISBN {isbn}",
                                    "position": idx,
                                    "price": f"${price_float:.2f}",
                                    "price_float": price_float,
                                    "link": results.get("link", ""),
                                    "snippet": combined_text[:500] + "..." if len(combined_text) > 500 else combined_text,
                                    "search_query": query,
                                    "book_title_used": book_title,
                                    "price_source": "google_ai_text_blocks",
                                    "retailer_mentioned": retailer_mentioned,
                                    "text_blocks_count": len(text_blocks),
                                    "title_similarity": round(similarity_score, 3)
                                })
                            print(f"  Found {len(found_prices)} prices: {found_prices}")
                        else:
                            # No prices found in AI mode - will try fallbacks below
                            current_results.append({
                                "isbn": isbn,
                                "searched_store": retailer,
                                "source": "Google AI Text Blocks",
                                "title": book_title or f"ISBN {isbn}",
                                "position": 1,
                                "price": "No Price Found",
                                "link": results.get("link", ""),
                                "snippet": combined_text[:500] + "..." if len(combined_text) > 500 else combined_text,
                                "search_query": query,
                                "book_title_used": book_title,
                                "price_source": "google_ai_text_blocks",
                                "retailer_mentioned": retailer_mentioned,
                                "text_blocks_count": len(text_blocks),
                                "title_similarity": 0
                            })

                if not current_results:
                    current_results.append({
                        "isbn": isbn,
                        "searched_store": retailer,
                        "source": "No Results Found",
                        "title": f"No Google results for {isbn} at {retailer}",
                        "position": 0,
                        "price": "No Results",
                        "link": None,
                        "snippet": f"Google search '{query}' returned no text blocks",
                        "search_query": query,
                        "book_title_used": book_title,
                        "title_similarity": 0
                    })

                # ===== FALLBACK LOGIC: Try alternatives if no price found =====
                has_price = any(r.get('price') not in ['No Price Found', 'No Results', 'Error']
                               for r in current_results)

                if not has_price:
                    print(f"  No price found via Google AI mode, trying fallbacks...")

                    # Try Google Shopping fallback first
                    fallback_results = try_google_shopping_fallback(isbn, book_title, retailer)

                    # If still no results, try regular Google
                    if not fallback_results:
                        fallback_results = try_regular_google_fallback(isbn, book_title, retailer)

                    # If fallback found prices, use those instead
                    if fallback_results:
                        print(f"  SUCCESS: Found {len(fallback_results)} prices via fallback!")
                        current_results = fallback_results

                key = (isbn, retailer)
                temp_results[key] = current_results
                    
            except Exception as e:
                print(f"  Error: {str(e)}")
                key = (isbn, retailer)
                temp_results[key] = [{
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "Search Error",
                    "title": f"Error searching for {isbn}",
                    "position": 0,
                    "price": "Error",
                    "link": None,
                    "snippet": f"Error: {str(e)}",
                    "search_query": query,
                    "book_title_used": book_title,
                    "title_similarity": 0
                }]
    
    def get_best_similarity_result(results_list):
        """Get the result with highest title similarity"""
        valid_results = []
        
        for result in results_list:
            # Only consider results with actual prices
            if result.get('price') and result['price'] not in ['No Price Found', 'No Results', 'Error']:
                similarity = result.get('title_similarity', 0)
                valid_results.append((similarity, result))
        
        if valid_results:
            # Get the result with highest similarity
            max_similarity, best_result = max(valid_results, key=lambda x: x[0])
            best_result['selection_note'] = f"Best match of {len(valid_results)} results (similarity: {max_similarity:.3f})"
            return best_result
        else:
            # No valid prices found, return first result (likely "No Price Found")
            return results_list[0] if results_list else None
    
    for (isbn, retailer), results_list in temp_results.items():
        # Store all results for outlier detection
        for result in results_list:
            google_raw_results.append(result.copy())

        best_result = get_best_similarity_result(results_list)
        if best_result:
            if 'price_float' in best_result:
                del best_result['price_float']
            google_results.append(best_result)

    return google_results, google_raw_results

def detect_and_correct_outliers(summary_data, all_raw_results, retailers_config):
    """
    Detect outlier prices using 50% deviation from average (excluding the outlier).
    Only runs when all 4 retailers are selected.
    Returns updated summary_data and exceptions list.
    """
    # Check if all retailers are enabled
    all_retailers_enabled = all(
        retailers_config.get(str(i), {}).get('enabled', False)
        for i in range(1, 5)
    )

    if not all_retailers_enabled:
        return summary_data, []

    exceptions = []
    retailer_columns = ['Walmart', 'Amazon', 'Target', 'Barnes & Noble']
    OUTLIER_THRESHOLD = 0.50  # 50% deviation

    for row in summary_data:
        isbn = row['ISBN']

        # Extract valid prices
        prices = []
        price_map = {}
        for retailer in retailer_columns:
            if retailer in row and row[retailer] not in ['-', 'No Results', 'Error', None]:
                try:
                    price_str = str(row[retailer]).replace('$', '').replace(',', '').strip()
                    price_float = float(price_str)
                    if price_float > 0:
                        prices.append(price_float)
                        price_map[retailer] = price_float
                except (ValueError, AttributeError):
                    continue

        # Need at least 3 prices to detect outliers
        if len(prices) < 3:
            continue

        # Check each retailer for outliers
        for retailer, price in price_map.items():
            # Calculate average excluding this retailer's price
            other_prices = [p for r, p in price_map.items() if r != retailer]

            if len(other_prices) < 2:
                continue

            avg_other_prices = np.mean(other_prices)

            # Calculate percent deviation from average
            percent_deviation = abs(price - avg_other_prices) / avg_other_prices

            if percent_deviation > OUTLIER_THRESHOLD:  # Outlier detected (>35% off)
                # Try to find alternative price
                alternative = find_alternative_price(
                    isbn, retailer, avg_other_prices, all_raw_results
                )

                if alternative:
                    # Log the exception
                    exceptions.append({
                        'ISBN': isbn,
                        'Book Title': row.get('Book Title', f'ISBN {isbn}'),
                        'Retailer': retailer,
                        'Original Price': f"${price:.2f}",
                        'Corrected Price': alternative['price'],
                        'Average Price (Others)': f"${avg_other_prices:.2f}",
                        'Percent Deviation': f"{percent_deviation * 100:.1f}%",
                        'Reason': f"Price {percent_deviation * 100:.1f}% off from other retailers' average"
                    })

                    # Update the summary data
                    row[retailer] = alternative['price']

    return summary_data, exceptions

def format_price_for_summary(price_value):
    """
    Format price for summary sheet: ##.## format (no dollar signs)
    Returns formatted string or "-" if price is invalid
    """
    if price_value is None or price_value == "-":
        return "-"

    # Handle various input formats
    price_str = str(price_value).replace('$', '').replace(',', '').strip()

    # Check for invalid values
    if price_str in ['No Results', 'Error', 'No Price Found', '']:
        return "-"

    try:
        price_float = float(price_str)
        if price_float > 0:
            return f"{price_float:.2f}"
        else:
            return "-"
    except (ValueError, AttributeError):
        return "-"

def find_alternative_price(isbn, retailer, target_mean, all_raw_results):
    """
    Search through raw results to find an alternative price closer to the mean.
    Returns dict with 'price' and metadata, or None if no better alternative found.
    """
    retailer_map = {
        'Walmart': 'walmart',
        'Amazon': 'amazon',
        'Target': 'target',
        'Barnes & Noble': 'barnes_noble'
    }

    result_key = retailer_map.get(retailer)
    if not result_key or result_key not in all_raw_results:
        return None

    # Get all results for this ISBN from this retailer
    isbn_results = [
        r for r in all_raw_results[result_key]
        if r.get('isbn') == isbn
    ]

    if not isbn_results:
        return None

    # Find the price closest to the mean
    best_alternative = None
    best_distance = float('inf')

    for result in isbn_results:
        price = None

        # Extract price based on retailer format
        if retailer == 'Walmart':
            price = result.get('offer_price')
        elif retailer == 'Amazon':
            price = result.get('price')
        elif retailer in ['Target', 'Barnes & Noble']:
            price_str = result.get('price')
            if price_str and price_str not in ['No Price Found', 'No Results', 'Error']:
                price = price_str

        if not price:
            continue

        # Convert to float
        try:
            price_str = str(price).replace('$', '').replace(',', '').strip()
            price_float = float(price_str)

            if price_float <= 0:
                continue

            # Calculate distance from mean
            distance = abs(price_float - target_mean)

            if distance < best_distance:
                best_distance = distance
                best_alternative = {
                    'price': price,
                    'distance_from_mean': distance,
                    'result': result
                }
        except (ValueError, AttributeError):
            continue

    return best_alternative

def create_combined_excel(walmart_results, amazon_results, google_results,
                         walmart_titles_df, amazon_titles_df, output_path,
                         statistics_data, retailers_config, all_raw_results=None, title_mappings=None):
    """Create Excel file with all results"""

    walmart_df = pd.DataFrame(walmart_results)
    amazon_df = pd.DataFrame(amazon_results)
    google_df = pd.DataFrame(google_results)

    # Create summary
    summary_data = []
    all_isbns = set()

    if not walmart_df.empty:
        all_isbns.update(walmart_df['isbn'].unique())
    if not amazon_df.empty:
        all_isbns.update(amazon_df['isbn'].unique())
    if not google_df.empty:
        all_isbns.update(google_df['isbn'].unique())

    for isbn in sorted(all_isbns):
        row = {"ISBN": isbn}

        # Get book title
        walmart_match = walmart_titles_df[walmart_titles_df['isbn'] == isbn] if not walmart_titles_df.empty else pd.DataFrame()
        if not walmart_match.empty:
            row['Book Title'] = walmart_match['title'].iloc[0][:60]
        else:
            amazon_match = amazon_titles_df[amazon_titles_df['isbn'] == isbn] if not amazon_titles_df.empty else pd.DataFrame()
            if not amazon_match.empty:
                row['Book Title'] = amazon_match['title'].iloc[0][:60]
            elif title_mappings and isbn in title_mappings:
                row['Book Title'] = title_mappings[isbn][:60]
            else:
                row['Book Title'] = f"ISBN: {isbn}"

        # Get prices (formatted as ##.## without dollar signs)
        if retailers_config.get('1', {}).get('enabled'):
            if not walmart_df.empty:
                walmart_isbn = walmart_df[walmart_df['isbn'] == isbn]
                prices = walmart_isbn['offer_price'].dropna()
                row['Walmart'] = format_price_for_summary(prices.iloc[0]) if not prices.empty else "-"
            else:
                row['Walmart'] = "-"

        if retailers_config.get('2', {}).get('enabled'):
            if not amazon_df.empty:
                amazon_isbn = amazon_df[amazon_df['isbn'] == isbn]
                if not amazon_isbn.empty:
                    best = select_best_price_match(amazon_isbn, isbn)
                    row['Amazon'] = format_price_for_summary(best['price']) if best is not None else "-"
                else:
                    row['Amazon'] = "-"
            else:
                row['Amazon'] = "-"

        if retailers_config.get('3', {}).get('enabled'):
            if not google_df.empty:
                target = google_df[(google_df['isbn'] == isbn) & (google_df['searched_store'] == 'Target')]
                prices = target[target['price'].notna() & ~target['price'].isin(['No Results', 'Error'])]['price']
                row['Target'] = format_price_for_summary(prices.iloc[0]) if not prices.empty else "-"
            else:
                row['Target'] = "-"

        if retailers_config.get('4', {}).get('enabled'):
            if not google_df.empty:
                bn = google_df[(google_df['isbn'] == isbn) & (google_df['searched_store'] == 'Barnes & Noble')]
                prices = bn[bn['price'].notna() & ~bn['price'].isin(['No Results', 'Error'])]['price']
                row['Barnes & Noble'] = format_price_for_summary(prices.iloc[0]) if not prices.empty else "-"
            else:
                row['Barnes & Noble'] = "-"

        row['Date Recorded'] = datetime.now().strftime("%Y-%m-%d")
        summary_data.append(row)

    # Run outlier detection and correction if raw results are provided
    exceptions_data = []
    if all_raw_results:
        summary_data, exceptions_data = detect_and_correct_outliers(
            summary_data, all_raw_results, retailers_config
        )

    summary_df = pd.DataFrame(summary_data)
    
    # Write Excel
    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        summary_df.to_excel(writer, sheet_name='Price Summary', index=False)
        pd.DataFrame([statistics_data]).to_excel(writer, sheet_name='Run Statistics', index=False)

        if not walmart_titles_df.empty:
            walmart_titles_df.to_excel(writer, sheet_name='Walmart Titles', index=False)
        if not amazon_titles_df.empty:
            amazon_titles_df.to_excel(writer, sheet_name='Amazon Titles', index=False)
        if not walmart_df.empty:
            walmart_df.to_excel(writer, sheet_name='Walmart Results', index=False)
        if not amazon_df.empty:
            amazon_df.to_excel(writer, sheet_name='Amazon Results', index=False)
        if not google_df.empty:
            google_df.to_excel(writer, sheet_name='Google Results', index=False)

        # Add Exceptions sheet if outliers were corrected
        if exceptions_data and len(exceptions_data) > 0:
            exceptions_df = pd.DataFrame(exceptions_data)
            exceptions_df.to_excel(writer, sheet_name='Exceptions', index=False)

    print(f"\nResults exported to: {output_path}")

# ===== BATCH MANAGEMENT =====

def save_batch_results(batch_num, batch_isbn_list, walmart_results, amazon_results, google_results,
                       walmart_titles_df, amazon_titles_df, output_folder, timestamp):
    """Save intermediate batch results to files"""
    batch_folder = os.path.join(output_folder, f"batch_results_{timestamp}")
    os.makedirs(batch_folder, exist_ok=True)

    batch_file = os.path.join(batch_folder, f"batch_{batch_num:03d}.json")

    batch_data = {
        "batch_num": batch_num,
        "isbn_list": batch_isbn_list,
        "walmart_results": walmart_results,
        "amazon_results": amazon_results,
        "google_results": google_results,
        "walmart_titles": walmart_titles_df.to_dict('records') if not walmart_titles_df.empty else [],
        "amazon_titles": amazon_titles_df.to_dict('records') if not amazon_titles_df.empty else [],
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    try:
        with open(batch_file, 'w', encoding='utf-8') as f:
            json.dump(batch_data, f, indent=2)
        print(f"  [OK] Batch {batch_num} saved to {batch_file}")
        return True
    except Exception as e:
        print(f"  [ERROR] Error saving batch {batch_num}: {str(e)}")
        return False

def load_batch_results(output_folder, timestamp):
    """Load all previously saved batch results"""
    batch_folder = os.path.join(output_folder, f"batch_results_{timestamp}")

    if not os.path.exists(batch_folder):
        return {}

    loaded_batches = {}
    batch_files = [f for f in os.listdir(batch_folder) if f.startswith("batch_") and f.endswith(".json")]

    for batch_file in batch_files:
        try:
            with open(os.path.join(batch_folder, batch_file), 'r', encoding='utf-8') as f:
                batch_data = json.load(f)
                loaded_batches[batch_data['batch_num']] = batch_data
                print(f"  [OK] Loaded batch {batch_data['batch_num']} with {len(batch_data['isbn_list'])} ISBNs")
        except Exception as e:
            print(f"  [ERROR] Error loading {batch_file}: {str(e)}")

    return loaded_batches

def merge_batch_results(loaded_batches):
    """Merge multiple batch results into single result sets"""
    all_walmart = []
    all_amazon = []
    all_google = []
    walmart_titles_data = []
    amazon_titles_data = []

    for batch_num in sorted(loaded_batches.keys()):
        batch = loaded_batches[batch_num]
        all_walmart.extend(batch.get('walmart_results', []))
        all_amazon.extend(batch.get('amazon_results', []))
        all_google.extend(batch.get('google_results', []))
        walmart_titles_data.extend(batch.get('walmart_titles', []))
        amazon_titles_data.extend(batch.get('amazon_titles', []))

    walmart_titles_df = pd.DataFrame(walmart_titles_data).drop_duplicates() if walmart_titles_data else pd.DataFrame()
    amazon_titles_df = pd.DataFrame(amazon_titles_data).drop_duplicates() if amazon_titles_data else pd.DataFrame()

    return all_walmart, all_amazon, all_google, walmart_titles_df, amazon_titles_df

# ===== MAIN =====

if __name__ == "__main__":
    print("="*60)
    print("Book Price Search Tool")
    print("="*60)

    # Get ISBN input (may return re-run mode data)
    isbn_input = get_isbn_input()

    # Check if re-run mode (returns tuple with 3 elements)
    is_rerun_mode = isinstance(isbn_input, tuple) and len(isbn_input) == 3

    if is_rerun_mode:
        isbn_list, title_mappings, retailers_per_isbn = isbn_input
        # Build retailers_config from per-ISBN data
        # Determine which retailers are needed across all ISBNs
        all_retailers_needed = set()
        for retailers_str in retailers_per_isbn.values():
            retailers = [int(r) for r in retailers_str.split(',')]
            all_retailers_needed.update(retailers)

        retailers_config = {
            '1': {'name': 'Walmart', 'enabled': 1 in all_retailers_needed},
            '2': {'name': 'Amazon', 'enabled': 2 in all_retailers_needed},
            '3': {'name': 'Target', 'enabled': 3 in all_retailers_needed},
            '4': {'name': 'Barnes & Noble', 'enabled': 4 in all_retailers_needed}
        }

        print(f"\nRe-run mode detected")
        print(f"Retailers needed: {', '.join([r['name'] for r in retailers_config.values() if r['enabled']])}")

        # Use default thresholds for re-run mode
        similarity_threshold = TITLE_SIMILARITY_THRESHOLD
        include_unfiltered = INCLUDE_AMAZON_UNFILTERED
    else:
        # Normal mode
        isbn_list = isbn_input
        title_mappings = None
        retailers_per_isbn = None
        retailers_config = get_retailer_selection()
        similarity_threshold, include_unfiltered = get_search_configuration()
    
    # Output setup
    output_folder = r"D:\Transfer Box\AI DOC\SERPAPI"
    custom = input(f"\nUse default folder? (y/n): ").strip().lower()
    if custom in ['n', 'no']:
        output_folder = input("Enter folder path: ").strip()
    
    os.makedirs(output_folder, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    enabled = [r['name'].replace(" ", "") for r in retailers_config.values() if r['enabled']]

    # Check for batch number from launcher (environment variable)
    batch_number = os.environ.get('BATCH_NUMBER', None)
    if batch_number:
        output_filename = f"book_prices_{'_'.join(enabled)}_batch{batch_number}_{timestamp}.xlsx"
    else:
        output_filename = f"book_prices_{'_'.join(enabled)}_{timestamp}.xlsx"

    output_path = os.path.join(output_folder, output_filename)
    
    print(f"\n{'='*60}")
    print(f"ISBNs: {len(isbn_list)}")
    print(f"Retailers: {', '.join([r['name'] for r in retailers_config.values() if r['enabled']])}")
    print(f"Output: {output_path}")
    print(f"{'='*60}\n")
    
    start_time = datetime.now()

    # Configure batch processing
    BATCH_SIZE = 10  # Process 10 ISBNs per batch
    print(f"Batch size: {BATCH_SIZE} ISBNs per batch")

    # Check for existing batch results
    print("\nChecking for existing batch results...")
    loaded_batches = load_batch_results(output_folder, timestamp)

    if loaded_batches:
        print(f"Found {len(loaded_batches)} existing batch(es)")
        use_existing = input("Use existing batch results? (y/n): ").strip().lower()
        if use_existing not in ['y', 'yes']:
            loaded_batches = {}
            print("Starting fresh batch processing")
    else:
        print("No existing batch results found. Starting fresh.")

    # Search
    walmart_results = []
    amazon_results = []
    google_results = []
    walmart_titles_df = pd.DataFrame()
    amazon_titles_df = pd.DataFrame()

    # Split ISBN list into batches
    total_batches = (len(isbn_list) + BATCH_SIZE - 1) // BATCH_SIZE
    print(f"\nProcessing {len(isbn_list)} ISBNs in {total_batches} batch(es)")

    failed_batches = []

    # Process batches
    for batch_idx in range(total_batches):
        batch_num = batch_idx + 1
        start_idx = batch_idx * BATCH_SIZE
        end_idx = min(start_idx + BATCH_SIZE, len(isbn_list))
        batch_isbn_list = isbn_list[start_idx:end_idx]

        print(f"\n{'='*60}")
        print(f"BATCH {batch_num}/{total_batches} (ISBNs {start_idx+1}-{end_idx})")
        print(f"{'='*60}")

        # Check if batch already loaded
        if batch_num in loaded_batches:
            print(f"Batch {batch_num} already completed. Skipping...")
            continue

        # Process this batch
        batch_walmart_results = []
        batch_amazon_results = []
        batch_google_results = []
        batch_walmart_titles_df = pd.DataFrame()
        batch_amazon_titles_df = pd.DataFrame()

        try:
            # In re-run mode, filter ISBNs per retailer for this batch
            if is_rerun_mode:
                walmart_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and '1' in retailers_per_isbn[isbn]]
                amazon_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and '2' in retailers_per_isbn[isbn]]
                google_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and ('3' in retailers_per_isbn[isbn] or '4' in retailers_per_isbn[isbn])]

                if retailers_config.get('1', {}).get('enabled') and walmart_batch_isbns:
                    batch_walmart_results = search_walmart_api(walmart_batch_isbns, API_KEY, title_mappings)
                    if batch_walmart_results:
                        batch_walmart_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_walmart_results])

                if retailers_config.get('2', {}).get('enabled') and amazon_batch_isbns:
                    batch_amazon_results = search_amazon_api(amazon_batch_isbns, API_KEY, batch_walmart_titles_df, include_unfiltered, similarity_threshold)
                    if batch_amazon_results:
                        batch_amazon_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_amazon_results if r.get('filtered', True)])

                batch_google_raw_results = []
                if (retailers_config.get('3', {}).get('enabled') or retailers_config.get('4', {}).get('enabled')) and google_batch_isbns:
                    batch_google_results, batch_google_raw_results = search_google_shopping(google_batch_isbns, API_KEY, retailers_config, batch_walmart_titles_df, batch_amazon_titles_df, similarity_threshold, title_mappings)
            else:
                # Normal mode - search all ISBNs in batch
                if retailers_config.get('1', {}).get('enabled'):
                    batch_walmart_results = search_walmart_api(batch_isbn_list, API_KEY, title_mappings)
                    if batch_walmart_results:
                        batch_walmart_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_walmart_results])

                if retailers_config.get('2', {}).get('enabled'):
                    batch_amazon_results = search_amazon_api(batch_isbn_list, API_KEY, batch_walmart_titles_df, include_unfiltered, similarity_threshold)
                    if batch_amazon_results:
                        batch_amazon_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_amazon_results if r.get('filtered', True)])

                batch_google_raw_results = []
                if retailers_config.get('3', {}).get('enabled') or retailers_config.get('4', {}).get('enabled'):
                    batch_google_results, batch_google_raw_results = search_google_shopping(batch_isbn_list, API_KEY, retailers_config, batch_walmart_titles_df, batch_amazon_titles_df, similarity_threshold, title_mappings)

            # Save batch results
            save_success = save_batch_results(
                batch_num, batch_isbn_list,
                batch_walmart_results, batch_amazon_results, batch_google_results,
                batch_walmart_titles_df, batch_amazon_titles_df,
                output_folder, timestamp
            )

            if save_success:
                # Add to loaded batches for merging
                loaded_batches[batch_num] = {
                    'batch_num': batch_num,
                    'isbn_list': batch_isbn_list,
                    'walmart_results': batch_walmart_results,
                    'amazon_results': batch_amazon_results,
                    'google_results': batch_google_results,
                    'walmart_titles': batch_walmart_titles_df.to_dict('records') if not batch_walmart_titles_df.empty else [],
                    'amazon_titles': batch_amazon_titles_df.to_dict('records') if not batch_amazon_titles_df.empty else []
                }
            else:
                failed_batches.append(batch_num)

        except Exception as e:
            print(f"  [ERROR] Error processing batch {batch_num}: {str(e)}")
            failed_batches.append(batch_num)

    # Retry failed batches
    if failed_batches:
        print(f"\n{'='*60}")
        print(f"RETRYING {len(failed_batches)} FAILED BATCH(ES)")
        print(f"{'='*60}")

        for batch_num in failed_batches[:]:  # Copy list to allow modification
            batch_idx = batch_num - 1
            start_idx = batch_idx * BATCH_SIZE
            end_idx = min(start_idx + BATCH_SIZE, len(isbn_list))
            batch_isbn_list = isbn_list[start_idx:end_idx]

            print(f"\nRetrying Batch {batch_num}...")

            try:
                batch_walmart_results = []
                batch_amazon_results = []
                batch_google_results = []
                batch_walmart_titles_df = pd.DataFrame()
                batch_amazon_titles_df = pd.DataFrame()

                # Same search logic as above
                if is_rerun_mode:
                    walmart_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and '1' in retailers_per_isbn[isbn]]
                    amazon_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and '2' in retailers_per_isbn[isbn]]
                    google_batch_isbns = [isbn for isbn in batch_isbn_list if isbn in retailers_per_isbn and ('3' in retailers_per_isbn[isbn] or '4' in retailers_per_isbn[isbn])]

                    if retailers_config.get('1', {}).get('enabled') and walmart_batch_isbns:
                        batch_walmart_results = search_walmart_api(walmart_batch_isbns, API_KEY, title_mappings)
                        if batch_walmart_results:
                            batch_walmart_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_walmart_results])

                    if retailers_config.get('2', {}).get('enabled') and amazon_batch_isbns:
                        batch_amazon_results = search_amazon_api(amazon_batch_isbns, API_KEY, batch_walmart_titles_df, include_unfiltered, similarity_threshold)
                        if batch_amazon_results:
                            batch_amazon_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_amazon_results if r.get('filtered', True)])

                    if (retailers_config.get('3', {}).get('enabled') or retailers_config.get('4', {}).get('enabled')) and google_batch_isbns:
                        batch_google_results, _ = search_google_shopping(google_batch_isbns, API_KEY, retailers_config, batch_walmart_titles_df, batch_amazon_titles_df, similarity_threshold, title_mappings)
                else:
                    if retailers_config.get('1', {}).get('enabled'):
                        batch_walmart_results = search_walmart_api(batch_isbn_list, API_KEY, title_mappings)
                        if batch_walmart_results:
                            batch_walmart_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_walmart_results])

                    if retailers_config.get('2', {}).get('enabled'):
                        batch_amazon_results = search_amazon_api(batch_isbn_list, API_KEY, batch_walmart_titles_df, include_unfiltered, similarity_threshold)
                        if batch_amazon_results:
                            batch_amazon_titles_df = pd.DataFrame([{'isbn': r['isbn'], 'title': r['title']} for r in batch_amazon_results if r.get('filtered', True)])

                    if retailers_config.get('3', {}).get('enabled') or retailers_config.get('4', {}).get('enabled'):
                        batch_google_results, _ = search_google_shopping(batch_isbn_list, API_KEY, retailers_config, batch_walmart_titles_df, batch_amazon_titles_df, similarity_threshold, title_mappings)

                save_success = save_batch_results(
                    batch_num, batch_isbn_list,
                    batch_walmart_results, batch_amazon_results, batch_google_results,
                    batch_walmart_titles_df, batch_amazon_titles_df,
                    output_folder, timestamp
                )

                if save_success:
                    loaded_batches[batch_num] = {
                        'batch_num': batch_num,
                        'isbn_list': batch_isbn_list,
                        'walmart_results': batch_walmart_results,
                        'amazon_results': batch_amazon_results,
                        'google_results': batch_google_results,
                        'walmart_titles': batch_walmart_titles_df.to_dict('records') if not batch_walmart_titles_df.empty else [],
                        'amazon_titles': batch_amazon_titles_df.to_dict('records') if not batch_amazon_titles_df.empty else []
                    }
                    failed_batches.remove(batch_num)
                    print(f"  [OK] Retry successful for batch {batch_num}")

            except Exception as e:
                print(f"  [ERROR] Retry failed for batch {batch_num}: {str(e)}")

    # Merge all batch results
    print(f"\n{'='*60}")
    print(f"MERGING BATCH RESULTS")
    print(f"{'='*60}")
    walmart_results, amazon_results, google_results, walmart_titles_df, amazon_titles_df = merge_batch_results(loaded_batches)

    # For google raw results, we need to reconstruct from google_results
    google_raw_results = google_results  # In batch mode, we use the merged results

    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()
    
    # Statistics
    stats = {
        "Timestamp": timestamp,
        "Total ISBNs": len(isbn_list),
        "API Calls": api_call_counter["count"],
        "Duration (seconds)": round(duration, 2),
        "Avg Time Per ISBN": round(duration / len(isbn_list), 2),
        "Walmart Results": len(walmart_results),
        "Amazon Results": len(amazon_results),
        "Google Results": len(google_results),
        "Total Results": len(walmart_results) + len(amazon_results) + len(google_results)
    }

    # Build raw results dictionary for outlier detection
    all_raw_results = {
        'walmart': walmart_results,
        'amazon': amazon_results,
        'target': [r for r in google_raw_results if r.get('searched_store') == 'Target'],
        'barnes_noble': [r for r in google_raw_results if r.get('searched_store') == 'Barnes & Noble']
    }

    # Create Excel (with outlier detection integrated)
    create_combined_excel(walmart_results, amazon_results, google_results,
                         walmart_titles_df, amazon_titles_df, output_path,
                         stats, retailers_config, all_raw_results, title_mappings)
    
    print(f"\n{'='*60}")
    print(f"COMPLETE")
    print(f"ISBNs: {len(isbn_list)} | API Calls: {api_call_counter['count']} | Time: {duration:.1f}s")
    print(f"Results: Walmart({len(walmart_results)}) Amazon({len(amazon_results)}) Google({len(google_results)})")
    print(f"{'='*60}")