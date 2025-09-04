import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

class SemanticScholarAPI:
    def __init__(self):
        self.base_url = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
        self.queries = {
                'all': '(recombinant|heterologous|"protein engineering") + ("e. coli"|"Escherichia coli"|bacteria*|fermentation) + (protein|synth*|expres*|produc*|yiel*|solub*|activ*|clon*|purif*|vector|construc*|plasmid|stab*|codon)'
        }
        self.fields = "paperId,title,year,abstract,authors,publicationTypes,s2FieldsOfStudy,citationCount,fieldsOfStudy,influentialCitationCount,isOpenAccess,openAccessPdf,externalIds,journal"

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

    def fetch_all_papers(self,query):
        """Fetch all papers using continuation token pagination."""
        base_url = self.base_url
        params = {'query': query, 'fields': self.fields}
        all_papers = []
        token = None
        http = self.create_session()

        while True:
            if token:
                params['token'] = token
            response = http.get(base_url, params=params)
            response.raise_for_status()
            data = response.json()
            token = data.get('token')
            all_papers.extend(data.get('data', []))
            print(f"Fetched {len(all_papers)} papers so far for query: {query[:30]}...")
            print(params)

            
            if not token:
                break
            time.sleep(1)

        return all_papers


    def extract_paper_details(self,papers):
        """Extract relevant details from fetched papers and return as DataFrame."""
        paper_details = []
        for paper in papers:
            external_ids = paper.get('externalIds', {}) or {}
            journal_info = paper.get('journal') or {}
            authors_info = paper.get('authors', []) or []

            doi = external_ids.get("DOI", "N/A")

            paper_info = {
                'pmid': paper.get('externalIds', {}).get('PubMed', 'N/A'),
                'title': paper.get('title', 'N/A'),
                'year': paper.get('year', 'N/A'),
                'abstract': paper.get('abstract', 'N/A'),
                'authors': ", ".join([author.get('name', 'N/A') for author in authors_info]) if authors_info else 'N/A',
                'journal': journal_info.get('name', 'N/A'),
                'publication_type ': ", ".join(paper.get('publicationTypes', [])) if paper.get('publicationTypes') else 'N/A',
                's2FieldsOfStudy': ", ".join([field.get('category', 'Unknown') for field in paper.get('s2FieldsOfStudy', [])]) if paper.get('s2FieldsOfStudy') else 'N/A',
                'citations': paper.get('citationCount', 0),
                'infCitations': paper.get('influentialCitationCount', 0),
                'open_access': 'Yes' if paper.get('isOpenAccess') else 'No',
                'link': paper.get('openAccessPdf') and paper['openAccessPdf'].get('url', 'No URL available') or 'No Open Access PDF available',
                'doi': doi
            }

            paper_details.append(paper_info)

        return pd.DataFrame(paper_details)