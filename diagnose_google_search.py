"""
Diagnostic script to test Google search modes for Target and Barnes & Noble
"""
import json
from serpapi import GoogleSearch

# Your API key
API_KEY = "ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a"

# Test ISBN
isbn = "9781665971430"
book_title = "The Elf Who Didn't Believe"  # We'll try to find this

def test_google_ai_mode(isbn, retailer):
    """Test current Google AI mode approach"""
    print(f"\n{'='*60}")
    print(f"Testing Google AI Mode for {retailer}")
    print(f"{'='*60}")

    query = f'{isbn} "{book_title}" {retailer} online-price release date street date price'
    if retailer == "Barnes & Noble":
        query += " -ebook"

    print(f"Query: {query}\n")

    try:
        search = GoogleSearch({
            "engine": "google_ai_mode",
            "q": query,
            "api_key": API_KEY
        })
        results = search.get_dict()

        print("Text blocks found:")
        text_blocks = results.get("text_blocks", [])
        print(f"  Count: {len(text_blocks)}")

        if text_blocks:
            for i, block in enumerate(text_blocks[:3], 1):  # Show first 3
                print(f"\n  Block {i}:")
                print(f"    Type: {block.get('type', 'unknown')}")
                if 'snippet' in block:
                    snippet = block['snippet'][:200]
                    print(f"    Snippet: {snippet}...")

        # Save full results
        with open(f'google_ai_{retailer.replace(" ", "_").lower()}_results.json', 'w') as f:
            json.dump(results, f, indent=2)

        return results

    except Exception as e:
        print(f"  Error: {str(e)}")
        return None

def test_regular_google(isbn, retailer):
    """Test regular Google search to see actual product links"""
    print(f"\n{'='*60}")
    print(f"Testing Regular Google Search for {retailer}")
    print(f"{'='*60}")

    query = f'{isbn} {retailer} price'
    print(f"Query: {query}\n")

    try:
        search = GoogleSearch({
            "engine": "google",
            "q": query,
            "api_key": API_KEY
        })
        results = search.get_dict()

        print("Organic results found:")
        organic = results.get("organic_results", [])
        print(f"  Count: {len(organic)}")

        if organic:
            for i, result in enumerate(organic[:5], 1):  # Show first 5
                print(f"\n  Result {i}:")
                print(f"    Title: {result.get('title', 'N/A')[:80]}")
                print(f"    Link: {result.get('link', 'N/A')}")
                if 'snippet' in result:
                    print(f"    Snippet: {result['snippet'][:150]}...")
                if 'price' in result:
                    print(f"    Price: {result.get('price', 'N/A')}")

        # Check shopping results
        shopping = results.get("shopping_results", [])
        if shopping:
            print(f"\n  Shopping results: {len(shopping)}")
            for i, item in enumerate(shopping[:3], 1):
                print(f"\n  Shopping {i}:")
                print(f"    Title: {item.get('title', 'N/A')[:80]}")
                print(f"    Price: {item.get('price', 'N/A')}")
                print(f"    Source: {item.get('source', 'N/A')}")
                print(f"    Link: {item.get('link', 'N/A')}")

        # Save full results
        with open(f'google_regular_{retailer.replace(" ", "_").lower()}_results.json', 'w') as f:
            json.dump(results, f, indent=2)

        return results

    except Exception as e:
        print(f"  Error: {str(e)}")
        return None

def test_google_shopping(isbn, retailer):
    """Test Google Shopping API"""
    print(f"\n{'='*60}")
    print(f"Testing Google Shopping API for {retailer}")
    print(f"{'='*60}")

    query = f'{isbn} {book_title}'
    print(f"Query: {query}\n")

    try:
        search = GoogleSearch({
            "engine": "google_shopping",
            "q": query,
            "api_key": API_KEY
        })
        results = search.get_dict()

        print("Shopping results found:")
        shopping = results.get("shopping_results", [])
        print(f"  Count: {len(shopping)}")

        if shopping:
            for i, item in enumerate(shopping[:5], 1):
                print(f"\n  Product {i}:")
                print(f"    Title: {item.get('title', 'N/A')[:80]}")
                print(f"    Price: {item.get('price', 'N/A')}")
                print(f"    Source: {item.get('source', 'N/A')}")
                print(f"    Link: {item.get('link', 'N/A')}")

                # Check if it's from our retailer
                source = item.get('source', '').lower()
                if retailer.lower() in source:
                    print(f"    *** MATCH: This is from {retailer}! ***")

        # Save full results
        with open(f'google_shopping_{retailer.replace(" ", "_").lower()}_results.json', 'w') as f:
            json.dump(results, f, indent=2)

        return results

    except Exception as e:
        print(f"  Error: {str(e)}")
        return None

if __name__ == "__main__":
    print(f"\nDIAGNOSTIC TEST FOR ISBN: {isbn}")
    print(f"Book: {book_title}")
    print(f"\nThis will test 3 different Google search approaches for Target and B&N")
    print(f"Results will be saved to JSON files for detailed analysis.\n")

    retailers = ["Target", "Barnes & Noble"]

    for retailer in retailers:
        # Test all three approaches
        test_google_ai_mode(isbn, retailer)
        test_regular_google(isbn, retailer)
        test_google_shopping(isbn, retailer)

        print(f"\n{'='*60}\n")

    print("\nDiagnostic complete! Check the JSON files for full details.")
