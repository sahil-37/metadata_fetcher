# /src/fetchers/metapub_fetcher.py
from metapub import PubMedFetcher

class MetaPubFetcher:
    def __init__(self):
        """Initialize MetaPubFetcher to interact with PubMed."""
        self.fetcher = PubMedFetcher()

    def fetch_abstract(self, pmid):
        """Fetch abstract from PubMed using MetaPub."""
        try:
            article = self.fetcher.article_by_pmid(pmid)
            if article:
                return article.abstract  # Return the abstract fetched from PubMed
        except Exception as e:
            print(f"Error fetching abstract for PMID {pmid}: {e}")
        return None
