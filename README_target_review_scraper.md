# Target Review Scraper - User Guide

## Overview

A new standalone program that searches Target product reviews for specific keywords related to stickering issues. Fully integrated with your existing batch launcher system.

---

## Programs Created

### 1. **target_review_scraper.py**
Main review scraping program that:
- Searches Target products by ISBN using SerpAPI (same method as book_price_search.py)
- Scrapes up to 10 top-rated reviews per product from Target.com
- Filters reviews for keywords: **"stickering issue"**, **"stickers"**, **"issues"**
- Outputs results to CSV with one row per matching review
- Supports batch processing via launcher

### 2. **Modified SerpAPI_streamlined_LAUNCHER.py**
Enhanced launcher now supports:
- **Program selection menu** at startup (choose Book Price Search OR Target Review Scraper)
- **CSV merging** for review scraper results
- **Excel merging** for book price search (existing functionality)
- All existing features preserved (batch tracking, retries, error logging)

---

## Quick Start

### Running Standalone (Single Run)

```bash
python target_review_scraper.py
```

**Menu Options:**
1. Enter ISBNs manually
2. Load from text file
3. Load all from CKB CSV
4. Load from CKB CSV with range

### Running with Batch Launcher (Recommended for Large Batches)

```bash
python SerpAPI_streamlined_LAUNCHER.py
```

**You'll see:**
```
=== SELECT PROGRAM TO RUN ===
1. Book Price Search (book_price_search.py)
2. Target Review Scraper (target_review_scraper.py)
3. Exit
```

**Select option 2** for review scraping.

Then configure:
- Load ISBNs from CKB CSV or text file
- Choose number of concurrent batches (1-100)
- Launch concurrent scraping
- Auto-merge results into single CSV

---

## Input Requirements

**Same as existing book price search:**
- **CKB CSV** with ISBN column (`upc`)
- Text file with one ISBN per line
- Manual ISBN entry

**Search Keywords (case-insensitive, partial match):**
- "stickering issue"
- "stickers" (matches "sticker" or "stickers")
- "issues" (matches "issue" or "issues")

---

## Output Format

### CSV Columns

| Column | Description |
|--------|-------------|
| **isbn** | Product ISBN-13 |
| **product_title** | Book title from CKB or Target |
| **target_url** | Direct link to Target product page |
| **rating** | Review rating (1-5 stars) |
| **review_date** | When review was posted |
| **review_title** | Review headline |
| **review_text** | Full review text |
| **matched_keywords** | Which keywords were found (comma-separated) |
| **reviewer_name** | Reviewer display name |
| **helpful_count** | Number of helpful votes |

### Output Files

**Standalone:**
- `target_reviews_YYYYMMDD_HHMMSS.csv`

**Batch Mode:**
- Individual batches: `target_reviews_batch1_YYYYMMDD_HHMMSS.csv`
- Merged file: `target_reviews_MERGED_Nbatches_YYYYMMDD_HHMMSS.csv`

**Location:** `D:\Transfer Box\AI DOC\SERPAPI\` (default)

---

## How It Works

### 1. Product Discovery
Uses SerpAPI Google AI mode (same as your book search):
```
Query: "{ISBN} {title} Target"
```
Extracts Target product URL from search results.

### 2. Review Scraping
- Fetches Target product page HTML
- Parses review structure using BeautifulSoup
- Extracts rating, date, title, text, reviewer, helpful count
- Sorts by rating (highest first)
- Limits to top 10 reviews

### 3. Keyword Filtering
Searches review title + text for:
- "stickering issue" (exact phrase, case-insensitive)
- "stickers" or "sticker" (partial word match)
- "issues" or "issue" (partial word match)

**Only reviews with matches are included in output.**

### 4. CSV Export
- One row per matching review
- Product with 3 matching reviews = 3 rows in CSV
- No matches = no output for that ISBN
- Product not found on Target = single row with "Not Found" status

---

## Example Output

```csv
ISBN,Product_Title,Target_URL,Rating,Review_Date,Review_Title,Review_Text,Matched_Keywords,Reviewer_Name,Helpful_Count
9781234567890,Example Book,https://target.com/p/...,5,2025-11-20,Great book but...,Love the book but had issues with stickers on cover,"issues, stickers",JohnDoe,12
9781234567890,Example Book,https://target.com/p/...,4,2025-11-15,Sticker residue,The stickering issue made it hard to gift,"stickering issue, stickers",JaneSmith,8
```

---

## Batch Processing Flow

```
1. Launch: python SerpAPI_streamlined_LAUNCHER.py
2. Select: Target Review Scraper (option 2)
3. Load: ISBNs from CKB CSV
4. Configure: 10 concurrent batches (example)
5. Process:
   - Splits 100 ISBNs into 10 batches of 10 each
   - Runs 10 instances of target_review_scraper.py simultaneously
   - Each outputs: target_reviews_batchN_YYYYMMDD_HHMMSS.csv
6. Merge: Combines all CSVs into single file
7. Cleanup: Optionally delete individual batch files
```

**Benefits:**
- 10x faster processing for large ISBN lists
- Automatic retry for failed batches
- Progress tracking with manifest files
- Error logging

---

## Advanced Features

### Batch Tracking
Creates manifest file: `batch_manifest_YYYYMMDD_HHMMSS.json`
- Tracks status of each batch (pending/running/completed)
- Records output files and errors
- Enables retry of failed batches

### Error Handling
- Products not found on Target → Logged in CSV
- Products with no reviews → Logged in CSV
- Network errors → Automatic retry with backoff
- Failed batches → Option to retry (max 2 attempts)

### CSV Merging
- Combines all batch CSVs into single file
- Removes duplicates (same ISBN + same review text)
- Preserves all columns
- UTF-8 encoding with BOM for Excel compatibility

---

## Dependencies

**Already installed (from your book search):**
- `serpapi` - API for Google search
- `pandas` - Data manipulation and CSV export
- `requests` - HTTP requests

**New requirements:**
```bash
pip install beautifulsoup4>=4.12.0
pip install lxml>=4.9.0
```

---

## Troubleshooting

### No Target product found
- Product may not be sold on Target.com
- ISBN may be incorrect
- Try running book search first to verify ISBN

### No reviews found
- Product is too new (no reviews yet)
- Product page exists but has 0 reviews
- Check Target.com manually to confirm

### No keyword matches
- Reviews exist but don't mention search terms
- Logged in output but not counted as matches

### Scraping errors
- Target may have changed HTML structure
- Add delay between requests (built-in: 1 second)
- Check internet connection

### File not found in batch mode
- Batch may have failed silently
- Check batch_manifest_{run_id}.json for status
- Review error log: batch_errors_{run_id}.txt

---

## Tips for Best Results

### Standalone Mode
- Use for small batches (< 20 ISBNs)
- Faster to set up and run
- Good for testing specific ISBNs

### Batch Launcher Mode
- Use for large batches (> 50 ISBNs)
- Recommended: 10-20 concurrent batches for balance
- Max 100 concurrent (may overwhelm system)
- Each batch creates separate process

### Search Strategy
1. Run book price search first to verify ISBNs exist
2. Use same ISBNs for review scraping
3. Check CSV for "Not Found" entries
4. Re-run those ISBNs with different titles if needed

---

## Comparison with Book Price Search

| Feature | Book Price Search | Target Review Scraper |
|---------|-------------------|----------------------|
| **Purpose** | Find product prices | Find review keywords |
| **Retailers** | Walmart, Amazon, Target, B&N | Target only |
| **Output** | Excel (.xlsx) | CSV (.csv) |
| **Data per Product** | 1 row (best price) | Multiple rows (each matching review) |
| **SerpAPI Usage** | Product search | Product search only |
| **Additional Scraping** | No | Yes (Target reviews) |
| **Re-run Mode** | Yes (fill missing prices) | No |

---

## File Structure

```
Python Projects/
├── book_price_search.py              # Existing - Book price search
├── target_review_scraper.py          # NEW - Review scraper
├── SerpAPI_streamlined_LAUNCHER.py   # MODIFIED - Unified launcher
└── README_target_review_scraper.md   # NEW - This file

Output Folder (D:\Transfer Box\AI DOC\SERPAPI\):
├── book_prices_*.xlsx                # Book search results
├── target_reviews_*.csv              # Review scraper results
├── batch_manifest_*.json             # Batch tracking
└── batch_errors_*.txt                # Error logs
```

---

## API Usage

**Same SerpAPI key as book search:**
```
ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a
```

**API Calls per ISBN:**
- 1 call for product discovery (Google AI mode)
- No additional API calls for review scraping (direct HTML fetch)

**Cost:** Same as book search product lookup

---

## Support & Maintenance

### Updating Keywords
Edit line 27 in `target_review_scraper.py`:
```python
SEARCH_KEYWORDS = ["stickering issue", "stickers", "issues"]
```

### Changing Review Count
Edit `scrape_target_reviews()` function call (default: max_reviews=10)

### Output Location
Edit line 26 in `target_review_scraper.py` or launcher line 26:
```python
OUTPUT_FOLDER = r"D:\Your\Custom\Path"
```

---

## Next Steps

1. **Install new dependencies:**
   ```bash
   pip install beautifulsoup4 lxml
   ```

2. **Test standalone mode:**
   ```bash
   python target_review_scraper.py
   ```
   - Try with 1-2 ISBNs from your CKB CSV
   - Verify output CSV format

3. **Test batch mode:**
   ```bash
   python SerpAPI_streamlined_LAUNCHER.py
   ```
   - Select Target Review Scraper (option 2)
   - Test with 10 ISBNs, 2 batches
   - Verify merge works correctly

4. **Production run:**
   - Use launcher for full ISBN list
   - 10-20 concurrent batches recommended
   - Save merged CSV for analysis

---

## Questions?

The programs use the same architecture as your existing book search system, so the workflow should feel familiar. All your existing book search functionality remains unchanged and accessible through the same launcher.
