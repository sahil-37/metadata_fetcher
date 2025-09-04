#!/usr/bin/env python3
"""Test Scopus enrichment with MetaPub"""

import asyncio
import os
from dotenv import load_dotenv

load_dotenv()

from src.fetchers.scopus_fetcher_bulk import fetch_scopus_articles
from src.utils.query_builder import build_comprehensive_protein_query, DatabaseType

async def test_scopus_enrichment():
    """Test Scopus fetcher with PubMed enrichment"""
    
    print("🧪 TESTING SCOPUS ENRICHMENT WITH METAPUB")
    print("="*60)
    
    api_key = os.getenv('SCOPUS_API_KEY')
    if not api_key:
        print("❌ No SCOPUS_API_KEY found")
        return
    
    def progress_callback(message):
        print(f"📥 {message}")
    
    # Test with a small query to see enrichment in action
    user_input = "insulin"
    query = build_comprehensive_protein_query(user_input, DatabaseType.SCOPUS)
    
    print(f"Query: {query[:100]}...")
    print(f"Fetching with enrichment enabled...")
    
    try:
        # Fetch with enrichment enabled
        articles = await fetch_scopus_articles(
            query=query,
            api_key=api_key,
            start_date="2024",  # Small sample
            end_date="2024",
            progress_callback=progress_callback,
            enrich_with_pubmed=True  # Enable enrichment
        )
        
        print(f"\n✅ Fetched {len(articles)} articles")
        
        # Show samples of enriched vs non-enriched articles
        enriched_count = 0
        has_abstract_count = 0
        has_authors_count = 0
        
        for article in articles[:10]:  # Check first 10
            if article.get('pmid'):
                enriched_count += 1
            if article.get('abstract') and article.get('abstract').strip():
                has_abstract_count += 1
            if article.get('authors') and article.get('authors').strip():
                has_authors_count += 1
                
        print(f"\n📊 Enrichment Results (first 10 articles):")
        print(f"  • Articles with PMID: {enriched_count}/10")
        print(f"  • Articles with abstracts: {has_abstract_count}/10")
        print(f"  • Articles with authors: {has_authors_count}/10")
        
        # Show a sample enriched article
        for article in articles[:5]:
            if article.get('abstract') and len(article['abstract']) > 100:
                print(f"\n🔬 Sample Enriched Article:")
                print(f"  Title: {article['title'][:100]}...")
                print(f"  Authors: {article['authors'][:100]}...")
                print(f"  Abstract: {article['abstract'][:200]}...")
                print(f"  PMID: {article['pmid']}")
                break
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_scopus_enrichment())