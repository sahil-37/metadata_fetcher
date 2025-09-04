import time
import os
from dotenv import load_dotenv

# Use absolute imports from the article_fetcher package
from article_fetcher.fetchers.scopus_fetcher import ScopusAPI
from article_fetcher.fetchers.semantic_scholar_fetcher import SemanticScholarAPI
from article_fetcher.core.utils import parse_arguments, save_data

# Load environment variables from .env file
load_dotenv()

def main():
    # Use argument parser to get storage mode and filenames
    args = parse_arguments()

    # Get API keys from environment variables
    scopus_api_key = os.getenv('SCOPUS_API_KEY')

    # Ensure API keys are present
    if not scopus_api_key:
        print("⚠️ Missing API keys. Please check your .env file.")
        return

    # Initialize API clients
    scopus_api = ScopusAPI(api_key=scopus_api_key)
    semantic_scholar_api = SemanticScholarAPI()

    
    # Fetch Scopus articles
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

    # Save Scopus articles
    if scopus_articles:
        save_data(scopus_articles, storage_mode=args.storage_mode, filename=args.scopus_filename)
    else:
        print("⚠️ No Scopus articles retrieved.")

  
    print("🚀 Fetching Semantic Scholar articles...")
    start_time = time.time()

    try:
        for category, query in semantic_scholar_api.queries.items():
            print(f"🔎 Fetching articles for {category}...")

            # Fetch raw articles
            raw_articles = semantic_scholar_api.fetch_all_papers(query)

            # Extract relevant data
            extracted_articles = semantic_scholar_api.extract_paper_details(raw_articles)

            # Append extracted articles to the final list
            #semantic_scholar_articles.extend(extracted_articles)

        print(f"✅ Semantic Scholar articles fetched in {time.time() - start_time:.2f} seconds")

    except Exception as e:
        print(f"❌ Error fetching Semantic Scholar articles: {e}")

    # Save to CSV
    if not extracted_articles.empty:
        save_data(extracted_articles, storage_mode=args.storage_mode, filename=args.semantic_filename)
    else:
        print("⚠️ No Semantic Scholar articles retrieved.")

    print("🎉 Data fetching and saving process completed!")

if __name__ == "__main__":
    main()
