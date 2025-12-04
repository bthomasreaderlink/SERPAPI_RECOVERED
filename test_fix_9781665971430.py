"""
Test script to verify the fallback fixes for Target and Barnes & Noble
Tests ISBN: 9781665971430
"""

# Add the current directory to path so we can import from book_price_search
import sys
sys.path.insert(0, r"D:\Transfer Box\Python Projects")

from book_price_search import search_google_shopping, api_call_counter

# Configuration
API_KEY = "ff11470bf031031015f609bb53c5d49c03138b8228a08f3c5420e9c12cf9ab9a"
TEST_ISBN = "9781665971430"

# Enable both Target and Barnes & Noble
retailers_config = {
    '3': {'enabled': True},  # Target
    '4': {'enabled': True}   # Barnes & Noble
}

print("="*70)
print("TESTING FALLBACK FIX FOR TARGET AND BARNES & NOBLE")
print("="*70)
print(f"\nTest ISBN: {TEST_ISBN}")
print(f"\nThis will test if the fallback methods successfully find prices")
print(f"when google_ai_mode fails.\n")

# Reset API counter
api_call_counter["count"] = 0

# Run the search
print("Starting search...")
print("-"*70)

results, raw_results = search_google_shopping(
    [TEST_ISBN],
    API_KEY,
    retailers_config,
    similarity_threshold=0.35
)

print("-"*70)
print("\nRESULTS:")
print("="*70)

if not results:
    print("ERROR: No results returned!")
else:
    for result in results:
        print(f"\nRetailer: {result['searched_store']}")
        print(f"  Price: {result['price']}")
        print(f"  Source: {result['source']}")
        print(f"  Title: {result.get('title', 'N/A')}")
        print(f"  Similarity: {result.get('title_similarity', 0):.3f}")
        print(f"  Link: {result.get('link', 'N/A')[:80]}...")

        # Check if we got an actual price
        if result['price'] not in ['No Price Found', 'No Results', 'Error']:
            print(f"  ✓ SUCCESS: Price found!")
        else:
            print(f"  ✗ FAILED: No price found")

print(f"\nTotal API calls: {api_call_counter['count']}")
print("\n" + "="*70)

# Summary
success_count = sum(1 for r in results
                   if r['price'] not in ['No Price Found', 'No Results', 'Error'])
total_count = len(results)

print(f"\nSUMMARY: {success_count}/{total_count} retailers returned prices")

if success_count == total_count:
    print("✓ ALL TESTS PASSED! Fallback is working correctly.")
elif success_count > 0:
    print("⚠ PARTIAL SUCCESS: Some prices found, but not all.")
else:
    print("✗ ALL TESTS FAILED: No prices found for any retailer.")

print("\nIf you see 'Google Shopping Fallback' or 'Google Organic Fallback'")
print("in the Source field, it means the fallback successfully found prices")
print("when google_ai_mode failed!")
