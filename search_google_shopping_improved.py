"""
IMPROVED Google Shopping Search Function for Target and Barnes & Noble
This replaces the google_ai_mode approach with actual product search engines
"""

import re
from serpapi import GoogleSearch
from difflib import SequenceMatcher

def search_google_shopping_improved(isbn_list, api_key, retailers_config, walmart_titles_df=None,
                                    amazon_titles_df=None, similarity_threshold=0.350, title_mappings=None):
    """
    Improved search that uses Google Shopping and regular Google search with better price extraction

    Changes from original:
    1. Uses "google_shopping" engine which has structured product data
    2. Falls back to regular "google" search with organic_results
    3. Properly filters by retailer (Target/Barnes & Noble)
    4. Extracts prices from shopping_results structure
    5. Better title matching and validation
    """

    google_results = []
    google_raw_results = []
    temp_results = {}
    api_call_counter = {"count": 0}  # Track API calls

    retailers_to_search = []
    if retailers_config.get('3', {}).get('enabled'):
        retailers_to_search.append("Target")
    if retailers_config.get('4', {}).get('enabled'):
        retailers_to_search.append("Barnes & Noble")

    if not retailers_to_search:
        return google_results, google_raw_results

    def get_book_title(isbn):
        """Get book title from various sources"""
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

        # Remove currency symbols and extract number
        price_match = re.search(r'\$?(\d+\.?\d*)', str(price_str))
        if price_match:
            try:
                price = float(price_match.group(1))
                if 0.01 <= price <= 999.99:
                    return price
            except ValueError:
                pass
        return None

    def is_correct_retailer(result, retailer):
        """Check if a result is from the correct retailer"""
        text_to_check = ' '.join([
            result.get('source', ''),
            result.get('link', ''),
            result.get('title', ''),
            result.get('snippet', '')
        ]).lower()

        if retailer == "Target":
            return 'target.com' in text_to_check
        elif retailer == "Barnes & Noble":
            return any(x in text_to_check for x in ['barnesandnoble.com', 'bn.com', 'barnes & noble', 'barnes and noble'])

        return False

    def is_ebook(result):
        """Check if result is for an ebook/digital edition"""
        text_to_check = ' '.join([
            result.get('title', ''),
            result.get('snippet', ''),
            str(result.get('extensions', []))
        ]).lower()

        ebook_keywords = [
            'ebook', 'e-book', 'kindle', 'nook', 'digital edition',
            'audiobook', 'audio book', 'digital download'
        ]

        return any(keyword in text_to_check for keyword in ebook_keywords)

    def search_google_shopping_api(isbn, book_title, retailer):
        """Try Google Shopping API first (best for product searches)"""
        results = []

        # Build query - simpler is better for shopping API
        if book_title:
            query = f'{isbn} {book_title}'
        else:
            query = isbn

        print(f"  Trying Google Shopping API: {query}")

        try:
            search = GoogleSearch({
                "engine": "google_shopping",
                "q": query,
                "api_key": api_key
            })
            api_call_counter["count"] += 1
            response = search.get_dict()

            shopping_results = response.get("shopping_results", [])
            print(f"  Found {len(shopping_results)} shopping results")

            for idx, item in enumerate(shopping_results, 1):
                # Check if this is from our target retailer
                if not is_correct_retailer(item, retailer):
                    continue

                # Skip ebooks for Barnes & Noble
                if retailer == "Barnes & Noble" and is_ebook(item):
                    print(f"    Skipping ebook result")
                    continue

                # Extract price
                price_float = extract_price_from_string(item.get('price'))
                if not price_float:
                    continue

                # Calculate title similarity
                similarity_score = 0.5
                if book_title:
                    item_title = item.get('title', '')
                    similarity_score = SequenceMatcher(None, book_title.lower(), item_title.lower()).ratio()

                results.append({
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "Google Shopping",
                    "title": item.get('title', f"ISBN {isbn}"),
                    "position": idx,
                    "price": f"${price_float:.2f}",
                    "price_float": price_float,
                    "link": item.get('link', ''),
                    "snippet": item.get('snippet', '')[:500],
                    "search_query": query,
                    "book_title_used": book_title,
                    "price_source": "google_shopping_api",
                    "retailer_mentioned": True,
                    "title_similarity": round(similarity_score, 3),
                    "product_id": item.get('product_id', ''),
                    "source_name": item.get('source', '')
                })
                print(f"    Found price: ${price_float:.2f} (similarity: {similarity_score:.3f})")

            return results

        except Exception as e:
            print(f"  Google Shopping API error: {str(e)}")
            return []

    def search_regular_google(isbn, book_title, retailer):
        """Fallback to regular Google search"""
        results = []

        # Build targeted query for the specific retailer
        if book_title:
            query = f'{isbn} {book_title} site:{get_retailer_domain(retailer)} price'
        else:
            query = f'{isbn} site:{get_retailer_domain(retailer)} price'

        print(f"  Trying regular Google search: {query}")

        try:
            search = GoogleSearch({
                "engine": "google",
                "q": query,
                "api_key": api_key
            })
            api_call_counter["count"] += 1
            response = search.get_dict()

            # Check organic results
            organic_results = response.get("organic_results", [])
            print(f"  Found {len(organic_results)} organic results")

            for idx, item in enumerate(organic_results[:5], 1):  # Check top 5
                # Verify it's from the right retailer
                if not is_correct_retailer(item, retailer):
                    continue

                # Skip ebooks
                if retailer == "Barnes & Noble" and is_ebook(item):
                    continue

                # Try to extract price from snippet or title
                text_to_search = item.get('snippet', '') + ' ' + item.get('title', '')
                price_patterns = [
                    r'\$(\d+\.\d{2})',
                    r'USD\s*(\d+\.\d{2})',
                    r'Price:\s*\$?(\d+\.\d{2})',
                    r'\$(\d+)',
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

                # Calculate similarity
                similarity_score = 0.5
                if book_title:
                    item_title = item.get('title', '')
                    similarity_score = SequenceMatcher(None, book_title.lower(), item_title.lower()).ratio()

                results.append({
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "Google Organic",
                    "title": item.get('title', f"ISBN {isbn}"),
                    "position": idx,
                    "price": f"${price_float:.2f}",
                    "price_float": price_float,
                    "link": item.get('link', ''),
                    "snippet": item.get('snippet', '')[:500],
                    "search_query": query,
                    "book_title_used": book_title,
                    "price_source": "google_organic",
                    "retailer_mentioned": True,
                    "title_similarity": round(similarity_score, 3)
                })
                print(f"    Found price: ${price_float:.2f} (similarity: {similarity_score:.3f})")

            return results

        except Exception as e:
            print(f"  Regular Google search error: {str(e)}")
            return []

    def get_retailer_domain(retailer):
        """Get the domain for site: search"""
        if retailer == "Target":
            return "target.com"
        elif retailer == "Barnes & Noble":
            return "barnesandnoble.com"
        return ""

    # Main search loop
    for isbn in isbn_list:
        book_title = get_book_title(isbn)

        for retailer in retailers_to_search:
            print(f"Searching for {isbn} at {retailer}")

            current_results = []

            # Try Google Shopping first (best for products)
            current_results = search_google_shopping_api(isbn, book_title, retailer)

            # If no results, try regular Google
            if not current_results:
                print(f"  No shopping results, trying regular Google")
                current_results = search_regular_google(isbn, book_title, retailer)

            # If still no results, create "No Price Found" entry
            if not current_results:
                current_results = [{
                    "isbn": isbn,
                    "searched_store": retailer,
                    "source": "No Results Found",
                    "title": book_title or f"ISBN {isbn}",
                    "position": 0,
                    "price": "No Price Found",
                    "link": None,
                    "snippet": f"No results from Google Shopping or regular search",
                    "search_query": f"{isbn} {book_title or ''} {retailer}",
                    "book_title_used": book_title,
                    "title_similarity": 0
                }]

            key = (isbn, retailer)
            temp_results[key] = current_results

    def get_best_similarity_result(results_list):
        """Get the result with highest title similarity"""
        valid_results = []

        for result in results_list:
            # Only consider results with actual prices
            if result.get('price') and result['price'] not in ['No Price Found', 'No Results', 'Error']:
                similarity = result.get('title_similarity', 0)
                # Prioritize results that meet the similarity threshold
                if similarity >= similarity_threshold:
                    valid_results.append((similarity, result))

        if valid_results:
            # Get the result with highest similarity
            max_similarity, best_result = max(valid_results, key=lambda x: x[0])
            best_result['selection_note'] = f"Best match of {len(valid_results)} results (similarity: {max_similarity:.3f})"
            return best_result
        else:
            # If no results meet threshold, check if we have any results at all
            any_results = [r for r in results_list if r.get('price') not in ['No Price Found', 'No Results', 'Error']]
            if any_results:
                # Take the one with highest similarity even if below threshold
                best = max(any_results, key=lambda x: x.get('title_similarity', 0))
                best['selection_note'] = f"Best available (similarity: {best.get('title_similarity', 0):.3f}, below threshold)"
                return best

            # No valid prices found, return first result (likely "No Price Found")
            return results_list[0] if results_list else None

    # Process results
    for (isbn, retailer), results_list in temp_results.items():
        # Store all results for outlier detection
        for result in results_list:
            google_raw_results.append(result.copy())

        best_result = get_best_similarity_result(results_list)
        if best_result:
            # Remove price_float before adding to final results (if present)
            if 'price_float' in best_result:
                del best_result['price_float']
            google_results.append(best_result)

    print(f"\nTotal API calls made: {api_call_counter['count']}")

    return google_results, google_raw_results


# Example usage / test
if __name__ == "__main__":
    API_KEY = "ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a"

    test_isbn = "9781665971430"

    retailers_config = {
        '3': {'enabled': True},  # Target
        '4': {'enabled': True}   # Barnes & Noble
    }

    print(f"Testing improved search for ISBN: {test_isbn}\n")

    results, raw_results = search_google_shopping_improved(
        [test_isbn],
        API_KEY,
        retailers_config,
        similarity_threshold=0.35
    )

    print(f"\n{'='*60}")
    print("FINAL RESULTS:")
    print(f"{'='*60}")

    for result in results:
        print(f"\nISBN: {result['isbn']}")
        print(f"Retailer: {result['searched_store']}")
        print(f"Title: {result['title']}")
        print(f"Price: {result['price']}")
        print(f"Source: {result['source']}")
        print(f"Link: {result['link']}")
        print(f"Similarity: {result.get('title_similarity', 0)}")
