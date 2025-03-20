import time
from fetchers.scopus_fetcher import ScopusAPI
from fetchers.semantic_scholar_fetcher import SemanticScholarAPI
from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()

def main():
    scopus_api_key = os.getenv('SCOPUS_API_KEY')
    semantic_scholar_api_key = os.getenv('SEMANTIC_SCHOLAR_API_KEY')

    scopus_api = ScopusAPI(scopus_api_key)
    semantic_scholar_api = SemanticScholarAPI(api_key=semantic_scholar_api_key)

    # Fetch Scopus articles
    print("Fetching Scopus articles...")
    start_time = time.time()
    scopus_articles = []
    for protein, query in scopus_api.queries.items():
        print(f"Fetching articles for {protein}...")
        scopus_articles.extend(scopus_api.fetch_articles(query, protein))
    print(f"✅ Scopus articles fetched in {time.time() - start_time:.2f} seconds")

    # Save Scopus articles
    if scopus_articles:
        scopus_api.save_to_csv(scopus_articles, filename="scopus_articles.csv")
    else:
        print("⚠️ No Scopus articles retrieved.")

    # Fetch Semantic Scholar articles
    print("Fetching Semantic Scholar articles...")
    start_time = time.time()
    semantic_scholar_articles = []
    for protein, query in semantic_scholar_api.queries.items():
        print(f"Fetching articles for {protein}...")
        semantic_scholar_articles.extend(semantic_scholar_api.fetch_articles(query))
    print(f"✅ Semantic Scholar articles fetched in {time.time() - start_time:.2f} seconds")

    # Save Semantic Scholar articles
    if semantic_scholar_articles:
        semantic_scholar_api.save_to_csv(semantic_scholar_articles, filename="semantic_scholar_articles.csv")
    else:
        print("⚠️ No Semantic Scholar articles retrieved.")

if __name__ == "__main__":
    main()
