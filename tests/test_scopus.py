#!/usr/bin/env python3
"""Test Scopus integration specifically"""

import os
from src.utils.query_builder import build_comprehensive_protein_query, DatabaseType
from src.fetchers.scopus_fetcher_bulk import ScopusBulkFetcher

def test_scopus_query_builder():
    """Test Scopus query generation"""
    print("🧪 TESTING SCOPUS QUERY BUILDER")
    print("="*50)
    
    # Test query generation
    protein = "insulin"
    query = build_comprehensive_protein_query(protein, DatabaseType.SCOPUS)
    
    print(f"Input: {protein}")
    print(f"Generated Scopus Query:")
    print(f"  {query}")
    print()

def test_scopus_api():
    """Test Scopus API connection"""
    print("🧪 TESTING SCOPUS API CONNECTION")
    print("="*50)
    
    api_key = os.getenv('SCOPUS_API_KEY')
    
    if not api_key:
        print("❌ No SCOPUS_API_KEY found in environment")
        print("Please set SCOPUS_API_KEY in your .env file")
        return
    
    print(f"✅ API Key found: {api_key[:10]}...{api_key[-4:]}")
    
    try:
        # Test with the fetcher
        fetcher = ScopusBulkFetcher(api_key)
        
        # Test query generation
        protein = "insulin"
        query = build_comprehensive_protein_query(protein, DatabaseType.SCOPUS)
        print(f"Testing query: {query[:100]}...")
        
        # Test count estimation
        count = fetcher.estimate_result_count(query)
        print(f"✅ Estimated result count: {count}")
        
        if count > 0:
            print("✅ Scopus API connection working!")
        else:
            print("⚠️ No results found, but API connection successful")
            
    except Exception as e:
        print(f"❌ Scopus API Error: {e}")
        print(f"Error type: {type(e).__name__}")
        
        # More detailed error analysis
        if "401" in str(e):
            print("🔍 This looks like an authentication error - check your API key")
        elif "403" in str(e):
            print("🔍 This looks like a permissions error - check API key permissions")
        elif "429" in str(e):
            print("🔍 This looks like a rate limit error - wait and try again")
        elif "404" in str(e):
            print("🔍 This looks like a URL/endpoint error")
        else:
            print(f"🔍 Unexpected error: {str(e)}")

if __name__ == "__main__":
    test_scopus_query_builder()
    print()
    test_scopus_api()