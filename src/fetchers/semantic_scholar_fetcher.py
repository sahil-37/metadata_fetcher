import requests
import time
import os
import pandas as pd
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

class SemanticScholarAPI:
    def __init__(self, api_key=None):
        self.api_key = api_key
        self.base_url = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
        self.headers = {"x-api-key": self.api_key} if self.api_key else {}
        self.queries = {
            "all": "(recombinant|heterologous|'protein engineering') + ('e. coli'|'Escherichia coli'|bacteria*|fermentation) + (protein|synth*|expres*|produc*|yiel*|solub*|activ*|clon*|purif*|vector|construc*|plasmid|stab*|codon)"
        }
        self.fields = "paperId,title,year,abstract,authors,publicationTypes,s2FieldsOfStudy,citationCount,fieldsOfStudy,influentialCitationCount,isOpenAccess,openAccessPdf,externalIds,journal"
        self.limit = 1000

    def create_session(self):
        session = requests.Session()
        retries = Retry(
            total=5,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods={"HEAD", "GET", "OPTIONS"}
        )
        session.mount('https://', HTTPAdapter(max_retries=retries))
        return session

    def fetch_articles(self, query):
        session = self.create_session()
        params = {'query': query, 'fields': self.fields, 'limit': self.limit}
        all_articles = []
        token = None

        while True:
            if token:
                params['token'] = token

            response = session.get(self.base_url, headers=self.headers, params=params)
            if response.status_code == 200:
                data = response.json()
                all_articles.extend(data.get('data', []))
                print(f"Fetched {len(all_articles)} articles so far...")
                token = data.get('token')
                if not token:
                    break
                time.sleep(1)
            elif response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                print(f"Rate limited, retrying after {retry_after} seconds...")
                time.sleep(retry_after)
            else:
                print(f"Error {response.status_code}: {response.text}")
                break

        return all_articles

    def extract_paper_details(self, papers):
        extracted_data = []
        for paper in papers:
            external_ids = paper.get('externalIds', {}) or {}
            journal_info = paper.get('journal') or {}
            authors_info = paper.get('authors', []) or []
            doi = external_ids.get("DOI", "N/A")

            paper_info = {
                'pmid': external_ids.get('PubMed', 'N/A'),
                'title': paper.get('title', 'N/A'),
                'year': paper.get('year', 'N/A'),
                'abstract': paper.get('abstract', 'N/A'),
                'authors': ", ".join([author.get('name', 'N/A') for author in authors_info]) if authors_info else 'N/A',
                'journal': journal_info.get('name', 'N/A'),
                'publication_type': ", ".join(paper.get('publicationTypes', [])) if paper.get('publicationTypes') else 'N/A',
                's2FieldsOfStudy': ", ".join([field.get('category', 'Unknown') for field in paper.get('s2FieldsOfStudy', [])]) if paper.get('s2FieldsOfStudy') else 'N/A',
                'citations': paper.get('citationCount', 0),
                'infCitations': paper.get('influentialCitationCount', 0),
                'open_access': 'Yes' if paper.get('isOpenAccess') else 'No',
                'link': paper.get('openAccessPdf', {}).get('url', 'No Open Access PDF available'),
                'doi': doi
            }
            extracted_data.append(paper_info)
        
        return pd.DataFrame(extracted_data)

    def save_to_csv(self, articles, filename="semantic_articles.csv"):
        os.makedirs("data/raw", exist_ok=True)
        file_path = os.path.join("data/raw", filename)
        df = pd.DataFrame(articles)
        df.to_csv(file_path, index=False, na_rep="")
        print(f"✅ Data saved to {file_path}")

if __name__ == "__main__":
    API_KEY = None  # Set your API key here if needed
    semantic_scholar_api = SemanticScholarAPI(api_key=API_KEY)
    all_articles = []

    for name, query in semantic_scholar_api.queries.items():
        print(f"Fetching articles for {name}...")
        papers = semantic_scholar_api.fetch_articles(query)
        df_papers = semantic_scholar_api.extract_paper_details(papers)
        all_articles.append(df_papers)
    
    df_all = pd.concat(all_articles, ignore_index=True)
    semantic_scholar_api.save_to_csv(df_all)
