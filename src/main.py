import time
import os
from fetchers.scopus_fetcher import ScopusAPI
from fetchers.semantic_scholar_fetcher import SemanticScholarAPI
from fetchers.pubmed_fetcher import PubMedFetcher
from dotenv import load_dotenv
from utils import parse_arguments, save_data  # Utility functions

# Load environment variables from .env file
load_dotenv()

def main():
    # Parse command-line arguments
    args = parse_arguments()

    # Get API keys from environment
    scopus_api_key = os.getenv('SCOPUS_API_KEY')
    pubmed_email = os.getenv('NCBI_EMAIL')
    pubmed_api_key = os.getenv('NCBI_API_KEY')

    # Check for required keys
    if not scopus_api_key or not pubmed_email:
        print("⚠️ Missing required API credentials. Check your .env file.")
        return

    # Initialize APIs
    scopus_api = ScopusAPI(api_key=scopus_api_key)
    semantic_scholar_api = SemanticScholarAPI()
    pubmed_api = PubMedFetcher(email=pubmed_email, api_key=pubmed_api_key)

    # --- SCOPUS ---
    print("🚀 Fetching Scopus articles...")
    start_time = time.time()
    scopus_articles = []
    try:
        for protein, query in scopus_api.queries.items():
            print(f"🔎 Fetching articles for {protein}...")
            scopus_articles.extend(scopus_api.fetch_articles(query, protein))
        print(f"✅ Scopus articles fetched in {time.time() - start_time:.2f} seconds")
    except Exception as e:
        print(f"❌ Error fetching Scopus articles: {e}")

    if scopus_articles:
        save_data(scopus_articles, storage_mode=args.storage_mode, filename=args.scopus_filename)
    else:
        print("⚠️ No Scopus articles retrieved.")

    # --- SEMANTIC SCHOLAR ---
    print("🚀 Fetching Semantic Scholar articles...")
    start_time = time.time()
    extracted_articles = None
    try:
        for category, query in semantic_scholar_api.queries.items():
            print(f"🔎 Fetching articles for {category}...")
            raw_articles = semantic_scholar_api.fetch_all_papers(query)
            extracted_articles = semantic_scholar_api.extract_paper_details(raw_articles)
        print(f"✅ Semantic Scholar articles fetched in {time.time() - start_time:.2f} seconds")
    except Exception as e:
        print(f"❌ Error fetching Semantic Scholar articles: {e}")

    if extracted_articles is not None and not extracted_articles.empty:
        save_data(extracted_articles, storage_mode=args.storage_mode, filename=args.semantic_filename)
    else:
        print("⚠️ No Semantic Scholar articles retrieved.")

    # --- PUBMED ---
    print("🚀 Fetching PubMed articles...")
    start_time = time.time()
    try:
        pubmed_df = pubmed_api.fetch_articles_by_year(start_year=2000, end_year=2024)
        print(f"✅ PubMed articles fetched in {time.time() - start_time:.2f} seconds")
    except Exception as e:
        print(f"❌ Error fetching PubMed articles: {e}")
        pubmed_df = None

    if pubmed_df is not None and not pubmed_df.empty:
        save_data(pubmed_df, storage_mode=args.storage_mode, filename=args.pubmed_filename)
    else:
        print("⚠️ No PubMed articles retrieved.")

    print("🎉 Data fetching and saving process completed!")

if __name__ == "__main__":
    main()
