# -*- coding: utf-8 -*-
"""
Target Review Scraper - Pull all Target product reviews by ISBN/UPC
Uses SerpAPI to find Target products and retrieve ALL reviews for analysis
Product information is loaded from CSV file (DESCR column for product names)

@author: bthomas
"""

import serpapi
from serpapi import GoogleSearch
import pandas as pd
import requests
from bs4 import BeautifulSoup
import os
import re
from datetime import datetime
from difflib import SequenceMatcher
import json
import time

# ===== CONFIGURATION =====
CKB_CSV_PATH = r"D:\Transfer Box\AI DOC\AI PROJECTS\SERPAPI\serpapi-ckb-file.csv"
API_KEY = "ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a"

# Keywords to search for in reviews (case-insensitive, partial match)
# Set to empty list to get ALL reviews without filtering
SEARCH_KEYWORDS = []  # Changed to pull ALL reviews

api_call_counter = {"count": 0}

# ===== UTILITY FUNCTIONS =====

def similarity(a, b):
    """Calculate similarity between two strings"""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()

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

def get_title_from_ckb(isbn, csv_path):
    """Get book title from CKB CSV for a given ISBN"""
    try:
        df = pd.read_csv(csv_path)

        if 'upc' not in df.columns or 'DESCR' not in df.columns:
            return None

        match = df[df['upc'].astype(str).str.strip() == str(isbn).strip()]

        if not match.empty:
            title = match['DESCR'].iloc[0]
            # Add format if available
            if 'U_FORMAT' in df.columns and pd.notna(match['U_FORMAT'].iloc[0]):
                format_type = match['U_FORMAT'].iloc[0]
                return f"{str(title).strip()} ({format_type})"
            return str(title).strip() if pd.notna(title) else None

        return None

    except Exception as e:
        print(f"  Error loading title from CKB: {str(e)}")
        return None

# ===== INPUT FUNCTIONS =====

def get_isbn_input():
    """Get ISBN list from user"""
    print("\n" + "="*60)
    print("ISBN INPUT OPTIONS")
    print("="*60)
    if SEARCH_KEYWORDS:
        keyword_list = ', '.join([f'"{kw}"' for kw in SEARCH_KEYWORDS])
        print(f"Search Terms: {keyword_list}")
        print("(Case-insensitive, partial word matching)")
    else:
        print("Mode: Pulling ALL reviews (no keyword filtering)")
    print("="*60)
    print("1. Enter ISBNs manually")
    print("2. Load from text file")
    print("3. Load all from CKB CSV")
    print("4. Load from CKB CSV with range")

    while True:
        choice = input("\nSelect option (1-4): ").strip()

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
            file_path = input("\nEnter path to text file: ").strip().strip('"')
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

        elif choice == "4":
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

# ===== SEARCH FUNCTIONS =====

def find_target_product(isbn, book_title, api_key):
    """Find Target product page using SerpAPI Google search"""
    print(f"Searching for Target product: {isbn}")

    # Build search query
    if book_title:
        clean_title = re.sub(r'[^\w\s-]', '', book_title).strip()
        query = f'{isbn} "{clean_title}" Target'
    else:
        query = f"{isbn} Target"

    try:
        search = GoogleSearch({
            "engine": "google_ai_mode",
            "q": query,
            "api_key": api_key
        })
        api_call_counter["count"] += 1
        results = search.get_dict()

        # Look for Target product URL in results
        target_url = None
        product_title = None

        # Check organic results
        if "organic_results" in results:
            for result in results["organic_results"]:
                link = result.get("link", "")
                if "target.com/p/" in link.lower():
                    target_url = link
                    product_title = result.get("title", book_title)
                    print(f"  Found Target product: {target_url}")
                    break

        # Also check text blocks for Target URLs
        if not target_url and "text_blocks" in results:
            for block in results["text_blocks"]:
                if isinstance(block, dict):
                    snippet = block.get("snippet", "")
                    if "target.com/p/" in snippet.lower():
                        # Extract URL from snippet
                        url_match = re.search(r'(https?://[^\s]+target\.com/p/[^\s]+)', snippet)
                        if url_match:
                            target_url = url_match.group(1)
                            product_title = book_title
                            print(f"  Found Target product in text: {target_url}")
                            break

        return target_url, product_title

    except Exception as e:
        print(f"  Error searching for product: {str(e)}")
        return None, None

def get_target_reviews_via_api(target_url, api_key, max_reviews=50):
    """Get reviews from Target using SerpAPI's Target Product API"""
    print(f"  Fetching reviews via SerpAPI Target Product API...")

    try:
        # Extract product ID from Target URL
        # Target URLs look like: https://www.target.com/p/product-name/-/A-12345678
        product_id_match = re.search(r'/A-(\d+)', target_url)
        if not product_id_match:
            print(f"  Could not extract product ID from URL: {target_url}")
            return []

        product_id = product_id_match.group(1)
        print(f"  Product ID: {product_id}")

        # Use SerpAPI's Target Product API
        search = GoogleSearch({
            "engine": "target_product",
            "product_id": product_id,
            "api_key": api_key
        })
        api_call_counter["count"] += 1
        results = search.get_dict()

        reviews = []

        # Debug: Print available keys in API response
        print(f"  API response keys: {list(results.keys())}")

        # Extract reviews from the API response
        if "reviews" in results and results["reviews"]:
            print(f"  Processing {len(results['reviews'])} reviews from API...")
            for review_data in results["reviews"][:max_reviews]:
                # Handle author field - could be string, dict, or missing
                author = review_data.get('author', 'Anonymous')
                if isinstance(author, dict):
                    reviewer_name = author.get('name', 'Anonymous')
                elif isinstance(author, str):
                    reviewer_name = author
                else:
                    reviewer_name = 'Anonymous'

                review = {
                    'rating': review_data.get('rating'),
                    'title': review_data.get('title', ''),
                    'text': review_data.get('text', ''),
                    'reviewer': reviewer_name,
                    'date': review_data.get('date', ''),
                    'helpful_count': review_data.get('helpful_count', '')
                }
                reviews.append(review)

        print(f"  Found {len(reviews)} reviews via API")
        return reviews

    except Exception as e:
        print(f"  Error fetching reviews via API: {str(e)}")
        print(f"  Falling back to direct page scraping...")
        # Fallback to basic scraping if API fails
        return scrape_target_reviews_fallback(target_url)

def scrape_target_reviews_fallback(target_url, max_reviews=50):
    """Fallback: Try basic scraping (less reliable for Target's dynamic content)"""
    print(f"  Attempting fallback scraping...")

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        }

        response = requests.get(target_url, headers=headers, timeout=15)
        response.raise_for_status()

        # Try to find JSON data embedded in the page
        soup = BeautifulSoup(response.content, 'html.parser')

        # Look for script tags containing review data
        scripts = soup.find_all('script', type='application/ld+json')
        for script in scripts:
            try:
                data = json.loads(script.string)
                if 'review' in data or 'Review' in str(data):
                    # Found potential review data
                    print(f"  Found JSON-LD data with reviews")
                    # Process the structured data...
                    pass
            except:
                continue

        print(f"  Fallback scraping found 0 reviews (Target uses dynamic loading)")
        return []

    except Exception as e:
        print(f"  Fallback scraping failed: {str(e)}")
        return []

def search_keywords_in_reviews(reviews, keywords):
    """Search for keywords in review text and return matching reviews"""
    matching_reviews = []

    for review in reviews:
        text_to_search = f"{review['title']} {review['text']}".lower()
        matched_keywords = []

        for keyword in keywords:
            # Case-insensitive partial match
            if keyword.lower() in text_to_search:
                matched_keywords.append(keyword)

        if matched_keywords:
            review['matched_keywords'] = ', '.join(matched_keywords)
            matching_reviews.append(review)

    return matching_reviews

# ===== MAIN SEARCH FUNCTION =====

def search_reviews_for_isbns(isbn_list, api_key, keywords):
    """Search Target reviews for all ISBNs and filter by keywords"""
    all_results = []

    for isbn in isbn_list:
        # Get book title from CKB
        book_title = get_title_from_ckb(isbn, CKB_CSV_PATH)

        # Find Target product
        target_url, product_title = find_target_product(isbn, book_title, api_key)

        if not target_url:
            print(f"  No Target product found for {isbn}")
            all_results.append({
                'isbn': isbn,
                'product_title': book_title or f"ISBN {isbn}",
                'target_url': "Not Found",
                'rating': "",
                'review_date': "",
                'review_title': "",
                'review_text': "No Target product found",
                'matched_keywords': "",
                'reviewer_name': "",
                'helpful_count': ""
            })
            continue

        # Get reviews using SerpAPI
        reviews = get_target_reviews_via_api(target_url, api_key)

        if not reviews:
            print(f"  No reviews found for {isbn}")
            all_results.append({
                'isbn': isbn,
                'product_title': product_title or book_title or f"ISBN {isbn}",
                'target_url': target_url,
                'rating': "",
                'review_date': "",
                'review_title': "",
                'review_text': "No reviews available",
                'matched_keywords': "",
                'reviewer_name': "",
                'helpful_count': ""
            })
            continue

        # Filter reviews by keywords (if keywords list is not empty)
        if keywords:
            matching_reviews = search_keywords_in_reviews(reviews, keywords)
            if not matching_reviews:
                print(f"  No reviews matched keywords for {isbn}")
                continue
        else:
            # No keyword filtering - return ALL reviews
            matching_reviews = reviews

        # Add each review as a separate row
        for review in matching_reviews:
            # Add keyword matching info if keywords were used
            matched_kw = review.get('matched_keywords', '') if keywords else 'All reviews (no filter)'

            all_results.append({
                'isbn': isbn,
                'product_title': product_title or book_title or f"ISBN {isbn}",
                'target_url': target_url,
                'rating': review.get('rating', ''),
                'review_date': review.get('date', ''),
                'review_title': review.get('title', ''),
                'review_text': review.get('text', ''),
                'matched_keywords': matched_kw,
                'reviewer_name': review.get('reviewer', ''),
                'helpful_count': review.get('helpful_count', '')
            })

        print(f"  Found {len(matching_reviews)} reviews")

        # Add a small delay to avoid rate limiting
        time.sleep(1)

    return all_results

# ===== OUTPUT FUNCTIONS =====

def export_to_csv(results, output_path):
    """Export results to CSV file"""
    df = pd.DataFrame(results)

    # Reorder columns for better readability
    columns_order = [
        'isbn',
        'product_title',
        'target_url',
        'rating',
        'review_date',
        'review_title',
        'review_text',
        'matched_keywords',
        'reviewer_name',
        'helpful_count'
    ]

    # Only include columns that exist
    columns_order = [col for col in columns_order if col in df.columns]
    df = df[columns_order]

    df.to_csv(output_path, index=False, encoding='utf-8-sig')
    print(f"\nResults exported to: {output_path}")
    print(f"Total matching reviews: {len(results)}")

# ===== MAIN =====

if __name__ == "__main__":
    print("="*60)
    print("Target Review Scraper")
    print("="*60)

    # Get ISBN input
    isbn_list = get_isbn_input()

    if not isbn_list:
        print("No ISBNs to process. Exiting.")
        exit()

    # Output setup
    output_folder = r"D:\Transfer Box\AI DOC\SERPAPI"
    custom = input(f"\nUse default output folder? (y/n): ").strip().lower()
    if custom in ['n', 'no']:
        output_folder = input("Enter folder path: ").strip()

    os.makedirs(output_folder, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = os.path.join(output_folder, f"target_reviews_{timestamp}.csv")

    print(f"\n{'='*60}")
    print(f"ISBNs to search: {len(isbn_list)}")
    if SEARCH_KEYWORDS:
        print(f"Keywords: {', '.join(SEARCH_KEYWORDS)}")
    else:
        print(f"Mode: Pulling ALL reviews (no filtering)")
    print(f"Output: {output_path}")
    print(f"{'='*60}\n")

    start_time = datetime.now()

    # Search reviews
    results = search_reviews_for_isbns(isbn_list, API_KEY, SEARCH_KEYWORDS)

    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()

    # Export results
    if results:
        export_to_csv(results, output_path)
    else:
        if SEARCH_KEYWORDS:
            print("\nNo reviews matching keywords found for any ISBN.")
        else:
            print("\nNo reviews found for any ISBN.")

    print(f"\n{'='*60}")
    print(f"COMPLETE")
    print(f"ISBNs searched: {len(isbn_list)}")
    print(f"API Calls: {api_call_counter['count']}")
    print(f"Time: {duration:.1f}s")
    if SEARCH_KEYWORDS:
        print(f"Matching reviews found: {len(results)}")
    else:
        print(f"Total reviews found: {len(results)}")
    print(f"{'='*60}")
