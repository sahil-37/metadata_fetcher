"""Enhanced Semantic Scholar fetcher with count estimation and yearly chunking support"""

import requests
import time
import asyncio
import aiohttp
from typing import List, Dict, Optional, Tuple, Callable
from datetime import datetime
import logging
import math
import json
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from ..utils.timestamp import get_fetch_timestamp, generate_yearly_chunks, generate_monthly_chunks, estimate_time_to_complete
from ..utils.field_mapper import standardize_article_fields, batch_standardize_articles

logger = logging.getLogger(__name__)

class SemanticScholarBulkFetcher:
    """Enhanced Semantic Scholar fetcher with automatic chunking for large result sets"""
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize Semantic Scholar bulk fetcher
        
        Args:
            api_key: Semantic Scholar API key (optional, but recommended for higher rate limits)
        """
        self.api_key = api_key
        self.bulk_url = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
        
        # Headers
        self.headers = {}
        if api_key:
            self.headers["x-api-key"] = api_key
        
        # Semantic Scholar API limits
        self.rate_limit_delay = 3.0 if not api_key else 1.0  # 1/sec without key, 100/sec with key (but be conservative)
        self.max_results_per_query = 10000000  # Practical limit for Semantic Scholar
        self.max_results_per_request = 100  # Semantic Scholar limit per request
        
        # Fields to retrieve
        self.fields = "paperId,title,year,abstract,authors,publicationTypes,citationCount,influentialCitationCount,isOpenAccess,openAccessPdf,externalIds,journal,publicationDate"
        
        logger.info(f"Initialized Semantic Scholar fetcher with {'API key' if api_key else 'no API key'}")
        
    def _create_session(self) -> requests.Session:
        """Create a requests session with retry logic"""
        session = requests.Session()
        retries = Retry(
            total=5,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"]
        )
        session.mount('https://', HTTPAdapter(max_retries=retries))
        return session
        
    async def _make_request_async(self, session: aiohttp.ClientSession, url: str, params: Dict) -> Dict:
        """Make async rate-limited request to Semantic Scholar API"""
        
        await asyncio.sleep(self.rate_limit_delay)  # Rate limiting
        
        try:
            async with session.get(url, headers=self.headers, params=params, timeout=30) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 429:  # Rate limit exceeded
                    logger.warning("Semantic Scholar rate limit exceeded, waiting longer...")
                    await asyncio.sleep(10)
                    async with session.get(url, headers=self.headers, params=params, timeout=30) as retry_response:
                        retry_response.raise_for_status()
                        return await retry_response.json()
                else:
                    response.raise_for_status()
                    
        except Exception as e:
            logger.error(f"Semantic Scholar request failed: {e}")
            raise
    
    def _make_request_sync(self, url: str, params: Dict) -> Dict:
        """Make synchronous rate-limited request to Semantic Scholar API"""
        
        time.sleep(self.rate_limit_delay)  # Rate limiting
        
        session = self._create_session()
        
        try:
            response = session.get(url, headers=self.headers, params=params, timeout=30)
            
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:  # Rate limit exceeded
                logger.warning("Semantic Scholar rate limit exceeded, waiting longer...")
                time.sleep(10)
                retry_response = session.get(url, headers=self.headers, params=params, timeout=30)
                retry_response.raise_for_status()
                return retry_response.json()
            else:
                response.raise_for_status()
                
        except Exception as e:
            logger.error(f"Semantic Scholar request failed: {e}")
            raise
    
    def estimate_result_count(self, query: str, start_date: Optional[str] = None, 
                            end_date: Optional[str] = None) -> int:
        """
        Estimate total result count for a query without fetching results
        
        Args:
            query: Semantic Scholar search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            
        Returns:
            Estimated total result count
        """
        logger.info(f"Estimating Semantic Scholar result count for query: {query[:100]}...")
        
        # Use same parameter structure as main fetch method
        params = {
            "query": query,  # Clean query, no date modification
            "limit": 1,  # Just get count, minimal data
            "fields": "paperId"
        }
        
        # Add date range using publicationDateOrYear parameter (same as main method)
        if start_date and end_date:
            params["publicationDateOrYear"] = f"{start_date}:{end_date}"
        
        try:
            data = self._make_request_sync(self.bulk_url, params)
            
            total_results = data.get("total", 0)
            
            logger.info(f"Estimated Semantic Scholar count: {total_results:,} articles")
            return total_results
            
        except Exception as e:
            logger.error(f"Error estimating Semantic Scholar result count: {e}")
            return 0
    
    def _build_date_filter(self, start_date: str, end_date: str) -> str:
        """Build date filter for Semantic Scholar query"""
        
        # Convert to years
        start_year = start_date.split('-')[0]
        end_year = end_date.split('-')[0]
        
        return f"year:{start_year}-{end_year}"
    
    def should_split_query(self, estimated_count: int) -> Tuple[bool, str]:
        """
        Determine if query should be split based on estimated count
        
        Args:
            estimated_count: Estimated result count
            
        Returns:
            Tuple of (should_split, strategy) where strategy is 'yearly' or 'monthly'
        """
        # Semantic Scholar can handle up to 10M results - no need to chunk for typical queries
        if estimated_count <= 10_000_000:  # 10M limit per Semantic Scholar documentation
            return False, 'none'
        else:
            # Only chunk for truly massive result sets (rare)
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
            query: Semantic Scholar search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            progress_callback: Optional callback for progress updates
            
        Returns:
            List of standardized article dictionaries
        """
        if progress_callback:
            progress_callback(f"Starting Semantic Scholar fetch for query: {query[:100]}...")
        
        # Estimate total count first
        total_count = self.estimate_result_count(query, start_date, end_date)
        
        if total_count == 0:
            logger.warning("No Semantic Scholar articles found for query")
            return []
        
        # Determine if we need to split the query
        should_split, strategy = self.should_split_query(total_count)
        
        if not should_split:
            # Fetch normally without chunking
            if progress_callback:
                progress_callback(f"Fetching {total_count:,} Semantic Scholar articles directly...")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        # Split query into chunks
        if start_date and end_date:
            if strategy == 'yearly':
                chunks = generate_yearly_chunks(start_date, end_date)
            else:  # monthly  
                chunks = generate_monthly_chunks(start_date, end_date)
        else:
            # Can't split without date range
            logger.warning("Large Semantic Scholar result set but no date range provided - fetching first 10,000 results")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        if progress_callback:
            time_estimate = estimate_time_to_complete(len(chunks), 5.0)  # Rough estimate
            progress_callback(
                f"Semantic Scholar query has {total_count:,} results → Splitting into {len(chunks)} {strategy} chunks "
                f"(estimated time: {time_estimate})"
            )
        
        # Process chunks
        all_articles = []
        
        async with aiohttp.ClientSession() as session:
            for i, (chunk_start, chunk_end) in enumerate(chunks, 1):
                if progress_callback:
                    progress_callback(f"Processing Semantic Scholar chunk {i}/{len(chunks)}: {chunk_start} to {chunk_end}")
                
                # Try fetching the chunk - if it's too large, split into monthly
                chunk_articles = await self._fetch_chunk_with_fallback(
                    session, query, chunk_start, chunk_end, progress_callback
                )
                all_articles.extend(chunk_articles)
                
                if progress_callback:
                    progress_callback(f"✅ Semantic Scholar chunk {i}/{len(chunks)} complete: {len(chunk_articles)} articles")
        
        logger.info(f"Completed Semantic Scholar chunked fetch: {len(all_articles)} total articles")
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
            progress_callback(f"⚠️ Yearly Semantic Scholar chunk {start_date}-{end_date} has {count:,} results (>{self.max_results_per_query:,}) - splitting to monthly")
        
        from ..utils.timestamp import generate_monthly_chunks_for_year
        monthly_chunks = generate_monthly_chunks_for_year(start_date, end_date)
        
        all_chunk_articles = []
        for month_start, month_end in monthly_chunks:
            if progress_callback:
                progress_callback(f"   📅 Processing monthly Semantic Scholar sub-chunk: {month_start} to {month_end}")
            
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
        # Build Semantic Scholar search with limit=1 to get total count
        params = {
            'query': query,
            'limit': 1,
            'fields': 'title'  # Minimal fields for count estimation
        }
        
        # Add date range filter using publicationDateOrYear
        if start_date and end_date:
            params['publicationDateOrYear'] = f'{start_date}:{end_date}'
        
        headers = {}
        if self.api_key:
            headers['x-api-key'] = self.api_key
        
        try:
            async with session.get("https://api.semanticscholar.org/graph/v1/paper/search/bulk",
                                 params=params, headers=headers) as response:
                if response.status == 200:
                    result = await response.json()
                    return result.get('total', 0)
                else:
                    logger.warning(f"Failed to estimate Semantic Scholar count for chunk {start_date}-{end_date}, assuming large")
                    return self.max_results_per_query + 1
        except Exception as e:
            logger.warning(f"Error estimating Semantic Scholar count for chunk {start_date}-{end_date}: {e}, assuming large")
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
        
        # Don't modify query string - use separate year parameter instead
        full_query = query
        
        # Log the exact final query being sent to Semantic Scholar
        if progress_callback:
            progress_callback(f"🔎 Final SEMANTIC SCHOLAR query: {full_query}")
        
        all_articles = []
        fetched_at = get_fetch_timestamp()
        
        # Use bulk API with parameters matching working script format
        params = {
            "query": full_query,
            "fields": self.fields,
            "limit": self.max_results_per_request  # 100 results per request
        }
        
        # Add date range using publicationDateOrYear parameter (like working script)
        if start_date and end_date:
            params["publicationDateOrYear"] = f"{start_date}:{end_date}"
            if progress_callback:
                progress_callback(f"📅 Date filter: {start_date}:{end_date}")
        
        try:
            # For large datasets, use pagination with token
            token = None
            
            while True:
                if token:
                    params["token"] = token
                
                # Debug: Log the request
                if progress_callback:
                    progress_callback(f"🔎 Making Semantic Scholar API request...")
                
                data = await self._make_request_async(session, self.bulk_url, params)
                
                # Debug: Log response details
                if progress_callback:
                    total = data.get("total", 0)
                    progress_callback(f"📊 API Response: {total:,} total papers available")
                
                entries = data.get("data", [])
                if not entries:
                    if progress_callback:
                        progress_callback(f"⚠️ No entries in API response")
                    break
                
                # Debug: Log entries received
                if progress_callback:
                    progress_callback(f"📥 Received {len(entries)} entries from API")
                
                # Parse articles from this batch
                batch_articles = []
                for entry in entries:
                    article_data = self._parse_semantic_scholar_entry(entry)
                    if article_data:
                        batch_articles.append(article_data)
                
                # Debug: Log parsing results
                if progress_callback:
                    parsed_count = len(batch_articles)
                    progress_callback(f"📝 Parsed {parsed_count}/{len(entries)} entries successfully")
                
                # Standardize fields
                standardized_articles = batch_standardize_articles(batch_articles, 'semantic_scholar', fetched_at)
                all_articles.extend(standardized_articles)
                
                # Debug: Log running total
                if progress_callback:
                    progress_callback(f"📈 Running total: {len(all_articles)} articles")
                
                # Check for continuation token
                token = data.get("token")
                if not token:
                    break
                
                # Limit to prevent runaway fetching
                if len(all_articles) >= self.max_results_per_query:
                    if progress_callback:
                        progress_callback(f"Reached limit of {self.max_results_per_query} articles for this chunk")
                    break
                
                if progress_callback:
                    progress_callback(f"Fetched {len(all_articles)} Semantic Scholar articles so far...")
                
        except Exception as e:
            logger.error(f"Error fetching Semantic Scholar chunk: {e}")
            if progress_callback:
                progress_callback(f"❌ Semantic Scholar fetch error: {str(e)}")
        
        if progress_callback:
            progress_callback(f"🎯 Final Semantic Scholar result: {len(all_articles)} articles")
        
        return all_articles
    
    def _parse_semantic_scholar_entry(self, entry: Dict) -> Optional[Dict]:
        """Parse a single Semantic Scholar entry into article dictionary"""
        
        try:
            # Extract basic information
            title = (entry.get("title") or "").strip()
            if not title:
                logger.debug("Semantic Scholar entry missing title, skipping")
                return None
            
            # Authors
            authors = []
            author_data = entry.get("authors", [])
            if isinstance(author_data, list):
                for author in author_data:
                    if isinstance(author, dict):
                        name = (author.get("name") or "").strip()
                        if name:
                            authors.append(name)
            
            # Publication info
            journal_info = entry.get("journal", {}) or {}
            journal = (journal_info.get("name") or "").strip() if isinstance(journal_info, dict) else ""
            
            # Date/Year
            year_value = entry.get("year")
            year = str(year_value).strip() if year_value is not None else ""
            
            # Abstract
            abstract = (entry.get("abstract") or "").strip()
            
            # DOI and external IDs
            external_ids = entry.get("externalIds", {}) or {}
            doi = (external_ids.get("DOI") or "").strip() if isinstance(external_ids, dict) else ""
            pmid = (external_ids.get("PubMed") or "").strip() if isinstance(external_ids, dict) else ""
            
            # Citations
            citations = entry.get("citationCount", 0)
            influential_citations = entry.get("influentialCitationCount", 0)
            
            # Open access
            open_access = entry.get("isOpenAccess", False)
            
            # PDF URL
            pdf_info = entry.get("openAccessPdf", {}) or {}
            pdf_url = (pdf_info.get("url") or "").strip() if isinstance(pdf_info, dict) else ""
            
            # Publication types
            pub_types = entry.get("publicationTypes", [])
            publication_type = ", ".join(pub_types) if isinstance(pub_types, list) and pub_types else ""
            
            # Semantic Scholar URL
            paper_id = (entry.get("paperId") or "").strip()
            s2_url = f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else ""
            
            return {
                'title': title,
                'abstract': abstract,
                'authors': '; '.join(authors),
                'journal': journal,
                'publication_year': year,
                'doi': doi,
                'pmid': pmid,
                'citations': citations,
                'influential_citations': influential_citations,
                'open_access': open_access,
                'source': 'semantic_scholar',
                'link': pdf_url or s2_url,
                'pdf_url': pdf_url,
                'publication_type': publication_type,
                'semantic_scholar_id': paper_id
            }
            
        except Exception as e:
            logger.error(f"Error parsing Semantic Scholar entry: {e}")
            logger.debug(f"Failed entry data: {entry}")
            return None


# Convenience function for backward compatibility
async def fetch_semantic_scholar_articles(
    query: str,
    api_key: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    progress_callback: Optional[Callable[[str], None]] = None
) -> List[Dict]:
    """
    Convenience function to fetch Semantic Scholar articles with automatic chunking
    
    Args:
        query: Semantic Scholar search query string
        api_key: Semantic Scholar API key (optional)
        start_date: Start date in YYYY or YYYY-MM format
        end_date: End date in YYYY or YYYY-MM format
        progress_callback: Optional progress callback function
        
    Returns:
        List of standardized article dictionaries
    """
    fetcher = SemanticScholarBulkFetcher(api_key=api_key)
    return await fetcher.fetch_articles_chunked(query, start_date, end_date, progress_callback)


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    import asyncio
    
    load_dotenv()
    
    # Get API key from environment (optional)
    api_key = os.getenv('SEMANTIC_SCHOLAR_API_KEY')
    
    async def test_fetcher():
        def progress_callback(message):
            print(f"📥 {message}")
        
        # Test query
        test_query = 'recombinant "E. coli" protein'
        
        articles = await fetch_semantic_scholar_articles(
            query=test_query,
            api_key=api_key,
            start_date="2022",
            end_date="2024",
            progress_callback=progress_callback
        )
        
        print(f"Fetched {len(articles)} Semantic Scholar articles total")
        
        # Show first few articles
        for i, article in enumerate(articles[:3], 1):
            print(f"\n{i}. {article['title'][:100]}...")
            print(f"   Authors: {article['authors'][:100]}...")
            print(f"   Journal: {article['journal']}")
            print(f"   Year: {article['publication_year']}")
            print(f"   Citations: {article['citations']}")
            print(f"   Source: {article['source']}")
    
    asyncio.run(test_fetcher())