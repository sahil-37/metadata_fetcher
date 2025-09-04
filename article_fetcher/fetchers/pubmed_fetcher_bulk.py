"""Enhanced PubMed fetcher with count estimation and yearly chunking support"""

import requests
import xml.etree.ElementTree as ET
import time
import asyncio
import aiohttp
from typing import List, Dict, Optional, Tuple, Callable
from datetime import datetime
import logging
import math
import os
from urllib.parse import quote

from ..utils.timestamp import get_fetch_timestamp, generate_yearly_chunks, generate_monthly_chunks, estimate_time_to_complete
from ..utils.field_mapper import standardize_article_fields, batch_standardize_articles

logger = logging.getLogger(__name__)

class PubMedBulkFetcher:
    """Enhanced PubMed fetcher with automatic chunking for large result sets"""
    
    def __init__(self, email: str, api_key: Optional[str] = None):
        """
        Initialize PubMed bulk fetcher
        
        Args:
            email: Your email address (required by NCBI)
            api_key: NCBI API key (optional, increases rate limits)
        """
        self.email = email
        self.api_key = api_key
        self.base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        self.esearch_url = f"{self.base_url}/esearch.fcgi"
        
        # Rate limiting based on API key availability
        self.rate_limit_delay = 0.34 if not api_key else 0.1  # 3/sec without key, 10/sec with key
        self.max_results_per_query = 10000  # PubMed limit
        self.batch_size = 200  # Batch size for efetch
        
        logger.info(f"Initialized PubMed fetcher with {'API key' if api_key else 'no API key'}")
        
    def _build_params(self, **kwargs) -> Dict[str, str]:
        """Build common parameters for NCBI requests"""
        params = {
            'email': self.email,
            'tool': 'scientific_literature_fetcher'
        }
        if self.api_key:
            params['api_key'] = self.api_key
        params.update(kwargs)
        return params
    
    async def _make_request_async(self, session: aiohttp.ClientSession, endpoint: str, params: Dict) -> str:
        """Make async rate-limited request to NCBI"""
        url = f"{self.base_url}/{endpoint}"
        
        await asyncio.sleep(self.rate_limit_delay)  # Rate limiting
        
        try:
            async with session.get(url, params=params, timeout=30) as response:
                response.raise_for_status()
                return await response.text()
        except Exception as e:
            logger.error(f"Request failed for {endpoint}: {e}")
            raise
    
    def _make_request_sync(self, endpoint: str, params: Dict) -> str:
        """Make synchronous rate-limited request to NCBI"""
        url = f"{self.base_url}/{endpoint}"
        
        time.sleep(self.rate_limit_delay)  # Rate limiting
        
        try:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            return response.text
        except Exception as e:
            logger.error(f"Request failed for {endpoint}: {e}")
            raise
    
    def estimate_result_count(self, query: str, start_date: Optional[str] = None, 
                            end_date: Optional[str] = None) -> int:
        """
        Estimate total result count for a query without fetching results
        
        Args:
            query: Search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            
        Returns:
            Estimated total result count
        """
        logger.info(f"Estimating result count for query: {query[:100]}...")
        
        params = self._build_params(
            db='pubmed',
            term=query,
            retmax=0,  # Don't return actual results, just count
            retmode='xml'
        )
        
        # Add date range if specified
        if start_date and end_date:
            params['datetype'] = 'pdat'  # Publication date
            params['mindate'] = start_date.replace('-', '/')
            params['maxdate'] = end_date.replace('-', '/')
        
        try:
            response_text = self._make_request_sync('esearch.fcgi', params)
            root = ET.fromstring(response_text)
            
            count_elem = root.find('.//Count')
            count = int(count_elem.text) if count_elem is not None else 0
            
            logger.info(f"Estimated count: {count:,} articles")
            return count
            
        except Exception as e:
            logger.error(f"Error estimating result count: {e}")
            return 0
    
    def should_split_query(self, estimated_count: int) -> Tuple[bool, str]:
        """
        Determine if query should be split based on estimated count
        
        Args:
            estimated_count: Estimated result count
            
        Returns:
            Tuple of (should_split, strategy) where strategy is 'yearly' or 'monthly'
        """
        if estimated_count <= self.max_results_per_query:
            return False, 'none'
        else:
            # Always try yearly first - most protein research fits within yearly limits
            # Monthly chunking only happens as automatic fallback during execution
            return True, 'yearly'
    
    async def fetch_articles_chunked(
        self, 
        query: str, 
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """
        Fetch articles with automatic chunking for large result sets
        
        Args:
            query: Search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            progress_callback: Optional callback for progress updates
            
        Returns:
            List of standardized article dictionaries
        """
        if progress_callback:
            progress_callback(f"Starting fetch for query: {query[:100]}...")
        
        # Estimate total count first
        total_count = self.estimate_result_count(query, start_date, end_date)
        
        if total_count == 0:
            logger.warning("No articles found for query")
            return []
        
        # Determine if we need to split the query
        should_split, strategy = self.should_split_query(total_count)
        
        if not should_split:
            # Fetch normally without chunking
            if progress_callback:
                progress_callback(f"Fetching {total_count:,} articles directly...")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        # Split query into chunks
        if start_date and end_date:
            if strategy == 'yearly':
                chunks = generate_yearly_chunks(start_date, end_date)
            else:  # monthly
                chunks = generate_monthly_chunks(start_date, end_date)
        else:
            # Can't split without date range
            logger.warning("Large result set but no date range provided - fetching first 10,000 results")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        if progress_callback:
            time_estimate = estimate_time_to_complete(len(chunks), 2.0)  # Rough estimate
            progress_callback(
                f"Query has {total_count:,} results → Splitting into {len(chunks)} {strategy} chunks "
                f"(estimated time: {time_estimate})"
            )
        
        # Process chunks
        all_articles = []
        
        async with aiohttp.ClientSession() as session:
            for i, (chunk_start, chunk_end) in enumerate(chunks, 1):
                if progress_callback:
                    progress_callback(f"Processing chunk {i}/{len(chunks)}: {chunk_start} to {chunk_end}")
                
                # Try fetching the chunk - if it's too large, split into monthly
                chunk_articles = await self._fetch_chunk_with_fallback(
                    session, query, chunk_start, chunk_end, progress_callback
                )
                all_articles.extend(chunk_articles)
                
                if progress_callback:
                    progress_callback(f"✅ Chunk {i}/{len(chunks)} complete: {len(chunk_articles)} articles")
        
        logger.info(f"Completed chunked fetch: {len(all_articles)} total articles")
        return all_articles
    
    async def _fetch_chunk_with_fallback(
        self,
        session: aiohttp.ClientSession,
        query: str,
        start_date: str,
        end_date: str,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """
        Fetch a chunk with automatic fallback to monthly if yearly chunk is too large
        """
        # First, check if this chunk (likely yearly) has too many results
        count = await self._estimate_chunk_count(session, query, start_date, end_date)
        
        if count <= self.max_results_per_query:
            # Chunk is fine, fetch normally
            return await self._fetch_chunk_async(session, query, start_date, end_date, progress_callback)
        
        # Chunk is too large, split into monthly chunks
        if progress_callback:
            progress_callback(f"⚠️ Yearly chunk {start_date}-{end_date} has {count:,} results (>{self.max_results_per_query:,}) - splitting to monthly")
        
        from ..utils.timestamp import generate_monthly_chunks_for_year
        monthly_chunks = generate_monthly_chunks_for_year(start_date, end_date)
        
        all_chunk_articles = []
        for month_start, month_end in monthly_chunks:
            if progress_callback:
                progress_callback(f"   📅 Processing monthly sub-chunk: {month_start} to {month_end}")
            
            month_articles = await self._fetch_chunk_async(session, query, month_start, month_end, progress_callback)
            all_chunk_articles.extend(month_articles)
        
        return all_chunk_articles
    
    async def _estimate_chunk_count(
        self,
        session: aiohttp.ClientSession,
        query: str,
        start_date: str,
        end_date: str
    ) -> int:
        """
        Estimate the number of results for a specific date chunk
        """
        # Build search parameters for count estimation
        search_params = self._build_params(
            db='pubmed',
            term=query,
            retmax=0,  # We only want the count
            retmode='json'
        )
        
        # Add date range
        if start_date and end_date:
            date_query = f'("{start_date}"[Date - Publication] : "{end_date}"[Date - Publication])'
            search_params['term'] = f'{query} AND {date_query}'
        
        try:
            async with session.get(self.esearch_url, params=search_params) as response:
                if response.status == 200:
                    result = await response.json()
                    return int(result.get('esearchresult', {}).get('count', 0))
                else:
                    logger.warning(f"Failed to estimate count for chunk {start_date}-{end_date}, assuming large")
                    return self.max_results_per_query + 1
        except Exception as e:
            logger.warning(f"Error estimating count for chunk {start_date}-{end_date}: {e}, assuming large")
            return self.max_results_per_query + 1
    
    async def _fetch_single_chunk(
        self, 
        query: str, 
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """Fetch a single chunk of articles (no date splitting)"""
        
        async with aiohttp.ClientSession() as session:
            return await self._fetch_chunk_async(session, query, start_date, end_date, progress_callback)
    
    async def _fetch_chunk_async(
        self,
        session: aiohttp.ClientSession,
        query: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """Fetch articles for a specific date chunk using async requests"""
        
        # Step 1: Search for PMIDs
        search_params = self._build_params(
            db='pubmed',
            term=query,
            retmax=self.max_results_per_query,
            retmode='xml',
            usehistory='y'  # Use history for large result sets
        )
        
        # Add date range if specified
        if start_date and end_date:
            search_params['datetype'] = 'pdat'
            search_params['mindate'] = start_date.replace('-', '/')
            search_params['maxdate'] = end_date.replace('-', '/')
        
        # Log the exact final query being sent to PubMed
        if progress_callback:
            query_parts = [f"term={query}"]
            if 'datetype' in search_params:
                query_parts.append(f"dates={search_params['mindate']} to {search_params['maxdate']}")
            final_query_desc = ", ".join(query_parts)
            progress_callback(f"🔎 Final PUBMED query: {final_query_desc}")
        
        try:
            # Get search results with history
            search_response = await self._make_request_async(session, 'esearch.fcgi', search_params)
            search_root = ET.fromstring(search_response)
            
            count_elem = search_root.find('.//Count')
            count = int(count_elem.text) if count_elem is not None else 0
            
            if count == 0:
                return []
            
            webenv_elem = search_root.find('.//WebEnv')
            query_key_elem = search_root.find('.//QueryKey')
            
            if webenv_elem is None or query_key_elem is None:
                # Fallback to direct PMID extraction
                pmids = [id_elem.text for id_elem in search_root.findall('.//Id')]
                return await self._fetch_articles_by_pmids(session, pmids, progress_callback)
            
            webenv = webenv_elem.text
            query_key = query_key_elem.text
            
            # Step 2: Fetch article details using history
            return await self._fetch_articles_by_history(
                session, webenv, query_key, count, progress_callback
            )
            
        except Exception as e:
            logger.error(f"Error fetching chunk: {e}")
            return []
    
    async def _fetch_articles_by_history(
        self,
        session: aiohttp.ClientSession,
        webenv: str,
        query_key: str,
        count: int,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """Fetch articles using NCBI history (WebEnv/QueryKey)"""
        
        all_articles = []
        fetched_at = get_fetch_timestamp()
        
        # Process in batches
        for start in range(0, count, self.batch_size):
            if progress_callback:
                progress_callback(f"Fetching records {start + 1} to {min(start + self.batch_size, count)}")
            
            fetch_params = self._build_params(
                db='pubmed',
                WebEnv=webenv,
                query_key=query_key,
                retstart=start,
                retmax=self.batch_size,
                retmode='xml',
                rettype='abstract'
            )
            
            try:
                fetch_response = await self._make_request_async(session, 'efetch.fcgi', fetch_params)
                batch_articles = self._parse_pubmed_xml(fetch_response)
                
                # Standardize fields
                standardized_articles = batch_standardize_articles(batch_articles, 'pubmed', fetched_at)
                all_articles.extend(standardized_articles)
                
            except Exception as e:
                logger.error(f"Error fetching batch {start}-{start+self.batch_size}: {e}")
                continue
        
        return all_articles
    
    async def _fetch_articles_by_pmids(
        self,
        session: aiohttp.ClientSession,
        pmids: List[str],
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """Fetch articles by list of PMIDs"""
        
        all_articles = []
        fetched_at = get_fetch_timestamp()
        
        # Process PMIDs in batches
        for i in range(0, len(pmids), self.batch_size):
            batch_pmids = pmids[i:i + self.batch_size]
            
            if progress_callback:
                progress_callback(f"Fetching details for PMIDs {i + 1} to {min(i + self.batch_size, len(pmids))}")
            
            fetch_params = self._build_params(
                db='pubmed',
                id=','.join(batch_pmids),
                retmode='xml',
                rettype='abstract'
            )
            
            try:
                fetch_response = await self._make_request_async(session, 'efetch.fcgi', fetch_params)
                batch_articles = self._parse_pubmed_xml(fetch_response)
                
                # Standardize fields
                standardized_articles = batch_standardize_articles(batch_articles, 'pubmed', fetched_at)
                all_articles.extend(standardized_articles)
                
            except Exception as e:
                logger.error(f"Error fetching batch PMIDs: {e}")
                continue
        
        return all_articles
    
    def _parse_pubmed_xml(self, xml_response: str) -> List[Dict]:
        """Parse PubMed XML response into article dictionaries"""
        
        try:
            root = ET.fromstring(xml_response)
            articles = []
            
            for article_elem in root.findall('.//PubmedArticle'):
                article_data = self._parse_single_article(article_elem)
                if article_data:
                    articles.append(article_data)
            
            return articles
            
        except Exception as e:
            logger.error(f"Error parsing XML response: {e}")
            return []
    
    def _parse_single_article(self, article_elem) -> Optional[Dict]:
        """Parse a single PubmedArticle XML element"""
        
        try:
            # Basic article info
            article = article_elem.find('.//Article')
            if article is None:
                return None
            
            # Title
            title_elem = article.find('.//ArticleTitle')
            title = ET.tostring(title_elem, encoding="unicode", method="text").strip() if title_elem is not None else ""
            
            # Abstract
            abstract_parts = []
            for abs_elem in article.findall('.//AbstractText'):
                if abs_elem.text:
                    # Handle labeled abstracts
                    label = abs_elem.get('Label', '')
                    text = ET.tostring(abs_elem, encoding="unicode", method="text").strip()
                    if label:
                        abstract_parts.append(f"{label}: {text}")
                    else:
                        abstract_parts.append(text)
            abstract = " ".join(abstract_parts) if abstract_parts else ""
            
            # Authors
            authors = []
            for author_elem in article.findall('.//Author'):
                last_name = author_elem.findtext('.//LastName', '').strip()
                first_name = author_elem.findtext('.//ForeName', '').strip()
                if last_name:
                    full_name = f"{first_name} {last_name}".strip()
                    authors.append(full_name)
            
            # Journal
            journal = article.findtext('.//Journal/Title', '').strip()
            
            # Publication year
            pub_date_elem = article.find('.//PubDate')
            year = ""
            if pub_date_elem is not None:
                year = pub_date_elem.findtext('.//Year', '').strip()
            
            # PMID
            pmid = article_elem.findtext('.//PMID', '').strip()
            
            # DOI
            doi = ""
            for id_elem in article_elem.findall('.//ArticleId'):
                if id_elem.get('IdType') == 'doi':
                    doi = id_elem.text.strip() if id_elem.text else ""
                    break
            
            # PMC (full text availability)
            pmc_id = ""
            for id_elem in article_elem.findall('.//ArticleId'):
                if id_elem.get('IdType') == 'pmc':
                    pmc_id = id_elem.text.strip() if id_elem.text else ""
                    break
            
            # Build article dictionary
            return {
                'title': title,
                'abstract': abstract,
                'authors': '; '.join(authors),
                'journal': journal,
                'publication_year': year,
                'pmid': pmid,
                'doi': doi,
                'source': 'pubmed',
                'pubmed_link': f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
                'open_access': bool(pmc_id),  # PMC availability indicates open access
                'citations': 0  # PubMed doesn't provide citation counts
            }
            
        except Exception as e:
            logger.error(f"Error parsing individual article: {e}")
            return None


# Convenience function for backward compatibility
async def fetch_pubmed_articles(
    query: str,
    email: str,
    api_key: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    progress_callback: Optional[Callable[[str], None]] = None
) -> List[Dict]:
    """
    Convenience function to fetch PubMed articles with automatic chunking
    
    Args:
        query: Search query string
        email: NCBI email (required)
        api_key: NCBI API key (optional)
        start_date: Start date in YYYY or YYYY-MM format
        end_date: End date in YYYY or YYYY-MM format
        progress_callback: Optional progress callback function
        
    Returns:
        List of standardized article dictionaries
    """
    fetcher = PubMedBulkFetcher(email=email, api_key=api_key)
    return await fetcher.fetch_articles_chunked(query, start_date, end_date, progress_callback)


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    import asyncio
    
    load_dotenv()
    
    # Get credentials from environment
    email = os.getenv('NCBI_EMAIL')
    api_key = os.getenv('NCBI_API_KEY')
    
    async def test_fetcher():
        def progress_callback(message):
            print(f"📥 {message}")
        
        # Test with a query that should trigger chunking
        test_query = '(recombinant OR heterologous) AND ("E. coli" OR "Escherichia coli") AND (protein)'
        
        articles = await fetch_pubmed_articles(
            query=test_query,
            email=email,
            api_key=api_key,
            start_date="2020",
            end_date="2024",
            progress_callback=progress_callback
        )
        
        print(f"Fetched {len(articles)} articles total")
        
        # Show first few articles
        for i, article in enumerate(articles[:3], 1):
            print(f"\n{i}. {article['title'][:100]}...")
            print(f"   Authors: {article['authors'][:100]}...")
            print(f"   Journal: {article['journal']}")
            print(f"   Year: {article['publication_year']}")
            print(f"   Source: {article['source']}")
    
    asyncio.run(test_fetcher())