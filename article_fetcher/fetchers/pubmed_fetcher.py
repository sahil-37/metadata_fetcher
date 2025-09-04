# /src/fetchers/pubmed_fetcher.py
import requests
import xml.etree.ElementTree as ET
import time
import os
from typing import List, Dict, Optional
from urllib.parse import quote
from utils import get_logger, rate_limit

logger = get_logger(__name__)

class PubMedFetcher:
    """PubMed fetcher using NCBI E-utilities API"""
    
    def __init__(self, email: str, api_key: Optional[str] = None):
        """
        Initialize PubMed fetcher
        
        Args:
            email: Your email address (required by NCBI)
            api_key: NCBI API key (optional, increases rate limits)
        """
        self.email = email
        self.api_key = api_key
        self.base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        
        # Standard protein expression queries
        self.queries = {
            "recombinant_proteins": '(recombinant OR heterologous OR "protein engineering") AND ("Escherichia coli" OR "e. coli" OR "e coli" OR "e.coli" OR fermentation) AND (express* OR produc* OR yield OR solub* OR activ* OR cloning OR purif* OR stab* OR protein OR synth* OR vector OR construct OR plasmid OR codon)',
            "protein_expression": 'protein expression AND "Escherichia coli" AND (recombinant OR heterologous)',
            "fermentation": 'fermentation AND "protein production" AND "E. coli"'
        }
        
        # Rate limiting based on API key availability
        self.rate_limit_delay = 0.1 if api_key else 0.34  # 10/sec with key, 3/sec without
    
    def _build_params(self, **kwargs) -> Dict[str, str]:
        """Build common parameters for NCBI requests"""
        params = {
            'email': self.email,
            'tool': 'protein_fetcher'
        }
        if self.api_key:
            params['api_key'] = self.api_key
        params.update(kwargs)
        return params
    
    @rate_limit(calls=1, period=0.1)
    def _make_request(self, endpoint: str, params: Dict) -> requests.Response:
        """Make rate-limited request to NCBI"""
        url = f"{self.base_url}/{endpoint}"
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response
    
    def search_articles(self, query: str, max_results: int = 1000, 
                       date_range: Optional[str] = None) -> List[str]:
        """
        Search PubMed for articles matching query
        
        Args:
            query: Search query string
            max_results: Maximum number of results to return
            date_range: Date range in format "2020:2023" (optional)
            
        Returns:
            List of PubMed IDs (PMIDs)
        """
        logger.info(f"Searching PubMed for: {query[:100]}...")
        
        params = self._build_params(
            db='pubmed',
            term=query,
            retmax=max_results,
            retmode='xml'
        )
        
        if date_range:
            params['datetype'] = 'pdat'  # Publication date
            params['mindate'] = date_range.split(':')[0]
            params['maxdate'] = date_range.split(':')[1] if ':' in date_range else date_range.split(':')[0]
        
        try:
            response = self._make_request('esearch.fcgi', params)
            root = ET.fromstring(response.text)
            
            # Extract PMIDs
            pmids = []
            for id_elem in root.findall('.//Id'):
                pmids.append(id_elem.text)
            
            count = root.find('.//Count')
            total_count = int(count.text) if count is not None else 0
            
            logger.info(f"Found {len(pmids)} PMIDs (total available: {total_count})")
            return pmids
            
        except Exception as e:
            logger.error(f"Error searching PubMed: {e}")
            return []
    
    def fetch_article_details(self, pmids: List[str]) -> List[Dict]:
        """
        Fetch detailed article information for list of PMIDs
        
        Args:
            pmids: List of PubMed IDs
            
        Returns:
            List of article dictionaries
        """
        if not pmids:
            return []
        
        logger.info(f"Fetching details for {len(pmids)} articles...")
        
        # Process in batches of 200 (NCBI limit)
        batch_size = 200
        all_articles = []
        
        for i in range(0, len(pmids), batch_size):
            batch = pmids[i:i + batch_size]
            batch_articles = self._fetch_batch_details(batch)
            all_articles.extend(batch_articles)
            
            if i + batch_size < len(pmids):
                time.sleep(self.rate_limit_delay)
        
        logger.info(f"Successfully fetched details for {len(all_articles)} articles")
        return all_articles
    
    def _fetch_batch_details(self, pmids: List[str]) -> List[Dict]:
        """Fetch details for a batch of PMIDs"""
        params = self._build_params(
            db='pubmed',
            id=','.join(pmids),
            retmode='xml',
            rettype='abstract'
        )
        
        try:
            response = self._make_request('efetch.fcgi', params)
            root = ET.fromstring(response.text)
            
            articles = []
            for article_elem in root.findall('.//PubmedArticle'):
                article_data = self._parse_article_xml(article_elem)
                if article_data:
                    articles.append(article_data)
            
            return articles
            
        except Exception as e:
            logger.error(f"Error fetching batch details: {e}")
            return []
    
    def _parse_article_xml(self, article_elem) -> Optional[Dict]:
        """Parse individual article XML element"""
        try:
            # Basic article info
            article = article_elem.find('.//Article')
            if article is None:
                return None
            
            # Title
            title_elem = article.find('.//ArticleTitle')
            title = title_elem.text if title_elem is not None else ""
            
            # Abstract
            abstract_parts = []
            for abs_elem in article.findall('.//AbstractText'):
                if abs_elem.text:
                    # Handle labeled abstracts
                    label = abs_elem.get('Label', '')
                    text = abs_elem.text
                    if label:
                        abstract_parts.append(f"{label}: {text}")
                    else:
                        abstract_parts.append(text)
            abstract = " ".join(abstract_parts) if abstract_parts else ""
            
            # Authors
            authors = []
            for author_elem in article.findall('.//Author'):
                last_name = author_elem.find('.//LastName')
                first_name = author_elem.find('.//ForeName')
                if last_name is not None:
                    author = last_name.text
                    if first_name is not None:
                        author = f"{first_name.text} {author}"
                    authors.append(author)
            
            # Journal info
            journal_elem = article.find('.//Journal/Title')
            journal = journal_elem.text if journal_elem is not None else ""
            
            # Publication date
            pub_date_elem = article.find('.//PubDate')
            year = ""
            if pub_date_elem is not None:
                year_elem = pub_date_elem.find('.//Year')
                if year_elem is not None:
                    year = year_elem.text
            
            # PMID
            pmid_elem = article_elem.find('.//PMID')
            pmid = pmid_elem.text if pmid_elem is not None else ""
            
            # DOI
            doi = ""
            for id_elem in article_elem.findall('.//ArticleId'):
                if id_elem.get('IdType') == 'doi':
                    doi = id_elem.text
                    break
            
            # PubMed link
            pubmed_link = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""
            
            return {
                'title': title,
                'abstract': abstract,
                'authors': '; '.join(authors),
                'journal': journal,
                'publication_year': year,
                'pmid': pmid,
                'doi': doi,
                'source': 'pubmed',
                'pubmed_link': pubmed_link,
                'citations': 0,  # PubMed doesn't provide citation counts directly
                'open_access': None  # Would need additional API calls to determine
            }
            
        except Exception as e:
            logger.error(f"Error parsing article XML: {e}")
            return None
    
    def fetch_articles(self, query: str, max_results: int = 1000,
                      date_range: Optional[str] = None) -> List[Dict]:
        """
        Complete workflow: search and fetch article details
        
        Args:
            query: Search query string
            max_results: Maximum number of results
            date_range: Date range filter (e.g., "2020:2023")
            
        Returns:
            List of complete article dictionaries
        """
        # Search for PMIDs
        pmids = self.search_articles(query, max_results, date_range)
        
        if not pmids:
            logger.warning("No PMIDs found for query")
            return []
        
        # Fetch detailed information
        articles = self.fetch_article_details(pmids)
        
        return articles
    
    def fetch_single_article(self, pmid: str) -> Optional[Dict]:
        """Fetch details for a single PMID"""
        articles = self.fetch_article_details([pmid])
        return articles[0] if articles else None


# Example usage and testing
if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    # Get credentials from environment
    email = os.getenv('NCBI_EMAIL')
    api_key = os.getenv('NCBI_API_KEY')
    
    if not email:
        print("  Please set NCBI_EMAIL in your .env file")
        exit(1)
    
    # Initialize fetcher
    fetcher = PubMedFetcher(email=email, api_key=api_key)
    
    # Test with a simple query
    test_query = 'recombinant protein AND "E. coli"'
    print(f"Testing PubMed fetcher with query: {test_query}")
    
    articles = fetcher.fetch_articles(test_query, max_results=5)
    
    print(f"Fetched {len(articles)} articles")
    for i, article in enumerate(articles[:3], 1):
        print(f"\n{i}. {article['title'][:100]}...")
        print(f"   Authors: {article['authors'][:100]}...")
        print(f"   Journal: {article['journal']}")
        print(f"   Year: {article['publication_year']}")
        print(f"   PMID: {article['pmid']}")