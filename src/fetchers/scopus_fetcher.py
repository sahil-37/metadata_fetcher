# /src/fetchers/scopus_fetcher.py
import requests
import os
import time
import pandas as pd
from processors.metapub_fetcher import MetaPubFetcher  # Importing MetaPubFetcher for abstract fetching

class ScopusAPI:
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://api.elsevier.com/content/search/scopus"
        self.headers = {
            "Accept": "application/json",
            "X-ELS-APIKey": self.api_key,
            
        }

        self.queries = {
            "all": '(TITLE-ABS-KEY(recombinant OR heterologous OR "protein engineering") AND TITLE-ABS-KEY("Escherichia coli" OR "e. coli" OR "e coli" OR "e.coli" OR fermentation) AND TITLE-ABS-KEY(express* OR produc* OR yield OR solub* OR activ* OR cloning OR purif* OR stab* OR protein OR synth* OR vector OR construct OR plasmid OR codon))'
        }

        # Initialize MetaPubFetcher to fetch abstracts
        self.metapub_fetcher = MetaPubFetcher()
        self.limit = 1000


    def fetch_articles(self, query, protein_name):
        """Fetch articles from Scopus API."""
        articles = []
        start = 0
        count = 25  # API returns up to 25 results per request

        while True:
            params = {
                "query": query,
                "count": count,
                "start": start,
                "sort": "citedby-count",
                "date": "2000-2023",
                "view": "STANDARD",
                "limit": self.limit
            }
            response = requests.get(self.base_url, headers=self.headers, params=params)

            if response.status_code == 200:
                data = response.json()
                results = data.get("search-results", {}).get("entry", [])

                if not results:
                    break

                for paper in results:
                    # Fetch metadata from Scopus
                    pmid = self.safe_extract(paper, "pubmed-id")
                    abstract = None
                    if pmid:
                        # If PubMed ID (PMID) exists, use MetaPub to fetch abstract
                        abstract = self.metapub_fetcher.fetch_abstract(pmid)

                    articles.append({
                        "title": paper.get("dc:title"),
                        "year": self.safe_extract(paper, "prism:coverDate")[:4],
                        "doi": self.safe_extract(paper, "prism:doi"),
                        "pmid": pmid,
                        "Author": self.extract_authors(paper),
                        "publication": self.safe_extract(paper, "prism:publicationName"),
                        "link": self.extract_relevant_link(paper),
                        "open_access": self.safe_extract(paper, "openaccess"),
                        "citations": self.safe_extract(paper, "citedby-count"),
                        "abstract": abstract  # Add the abstract fetched from PubMed
                    })

                start += count
                time.sleep(0.1)  # Prevent hitting API limits
            else:
                print(f"Error {response.status_code}: {response.text}")
                break

        return articles

    def extract_authors(self, paper):
        """Extract author names from the article metadata."""
        authors_list = paper.get("author", [])
        return ", ".join([author.get("authname") for author in authors_list if author.get("authname")])

    def extract_relevant_link(self, paper):
        """Extract the direct Scopus link from the article metadata."""
        links = paper.get("link", [])
        for link in links:
            if link.get("@ref") == "scopus":
                return link.get("@href")
        return None

    def safe_extract(self, paper, key):
        """Safely extract a field from the paper metadata."""
        value = paper.get(key)
        return value if value and value.strip() else None

    import os

    def save_to_csv(self, articles, filename="scopus_articles.csv"):
        """Save the articles data to a CSV file in the 'data/raw' directory."""
        # Create the 'data/raw' directory if it doesn't exist
        os.makedirs("data/raw", exist_ok=True)
        
        # Define the full file path
        file_path = os.path.join("data/raw", filename)
        
        # Convert articles to DataFrame and save to CSV
        df = pd.DataFrame(articles)
        df.to_csv(file_path, index=False, na_rep="")
        print(f"✅ Data saved to {file_path}")



if __name__ == "__main__":
    API_KEY = "your_scopus_api_key_here"  # Set your API key here
    scopus_api = ScopusAPI(api_key=API_KEY)
    all_articles = []

    start_time = time.time()
    for protein, query in scopus_api.queries.items():
        print(f"Fetching articles for {protein}...")
        articles = scopus_api.fetch_articles(query, protein)
        all_articles.extend(articles)

    end_time = time.time()
    print(f"⏳ Total execution time: {end_time - start_time:.2f} seconds")

    if all_articles:
        scopus_api.save_to_csv(all_articles)
    else:
        print("No articles retrieved.")
