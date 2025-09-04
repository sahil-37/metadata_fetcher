"""Enhanced Scopus fetcher with yearly chunking and 5000 result limit per year"""

import requests
import time
import asyncio
import aiohttp
from typing import List, Dict, Optional, Tuple, Callable
from datetime import datetime
import logging
import math
import json

from ..utils.timestamp import get_fetch_timestamp, generate_yearly_chunks, estimate_time_to_complete
from ..utils.field_mapper import standardize_article_fields, batch_standardize_articles
from ..processors.metapub_fetcher import MetaPubFetcher

logger = logging.getLogger(__name__)

class ScopusBulkFetcher:
    """
    Enhanced Scopus fetcher with yearly chunking and 5000 result limit per year.
    
    Strategy:
    - Always use yearly chunks for date ranges
    - Take up to 5000 results per year (sorted by citation count)
    - No monthly fallback - prioritize speed over completeness
    """
    
    def __init__(self, api_key: str, sort: str = "-citedby-count,+pubyear", enrich_with_pubmed: bool = True):
        """
        Initialize Scopus bulk fetcher
        
        Args:
            api_key: Elsevier/Scopus API key (required)
            sort: Sort order (default: most cited first, then newest)
                 Options: artnum, citedby-count, coverDate, creator, orig-load-date, 
                         pagecount, pagefirst, pageRange, publicationName, pubyear, 
                         relevancy, volume
                 Format: +/-field[,+/-field2,+/-field3]
                 + = ascending, - = descending (default if no +/-)
            enrich_with_pubmed: Whether to enrich results with PubMed data when PMID is available
        """
        self.api_key = api_key
        self.sort = sort
        self.enrich_with_pubmed = enrich_with_pubmed
        self.base_url = "https://api.elsevier.com/content/search/scopus"
        self.headers = {
            "Accept": "application/json",
            "X-ELS-APIKey": self.api_key,
        }
        
        # Initialize MetaPubFetcher for enrichment if enabled
        if self.enrich_with_pubmed:
            try:
                self.metapub_fetcher = MetaPubFetcher()
                logger.info("MetaPubFetcher initialized for Scopus result enrichment")
            except Exception as e:
                logger.warning(f"Could not initialize MetaPubFetcher: {e}")
                self.enrich_with_pubmed = False
                self.metapub_fetcher = None
        
        # Scopus API limits
        self.rate_limit_delay = 0.1  # 10 requests per second
        self.max_results_per_query = 5000  # Scopus practical limit
        self.max_results_per_request = 25  # Scopus limit per request
        
        logger.info(f"Initialized Scopus fetcher with sort: {self.sort}, enrichment: {self.enrich_with_pubmed}")
        
    async def _make_request_async(self, session: aiohttp.ClientSession, params: Dict) -> Dict:
        """Make async rate-limited request to Scopus API"""
        
        await asyncio.sleep(self.rate_limit_delay)  # Rate limiting
        
        try:
            async with session.get(
                self.base_url, 
                headers=self.headers, 
                params=params, 
                timeout=30
            ) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 429:  # Rate limit exceeded
                    logger.warning("Rate limit exceeded, waiting longer...")
                    await asyncio.sleep(5)
                    async with session.get(
                        self.base_url, 
                        headers=self.headers, 
                        params=params, 
                        timeout=30
                    ) as retry_response:
                        retry_response.raise_for_status()
                        return await retry_response.json()
                else:
                    response.raise_for_status()
                    
        except Exception as e:
            logger.error(f"Scopus request failed: {e}")
            raise
    
    def _make_request_sync(self, params: Dict) -> Dict:
        """Make synchronous rate-limited request to Scopus API"""
        
        time.sleep(self.rate_limit_delay)  # Rate limiting
        
        try:
            response = requests.get(self.base_url, headers=self.headers, params=params, timeout=30)
            
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:  # Rate limit exceeded
                logger.warning("Rate limit exceeded, waiting longer...")
                time.sleep(5)
                retry_response = requests.get(self.base_url, headers=self.headers, params=params, timeout=30)
                retry_response.raise_for_status()
                return retry_response.json()
            else:
                response.raise_for_status()
                
        except Exception as e:
            logger.error(f"Scopus request failed: {e}")
            raise
    
    def estimate_result_count(self, query: str, start_date: Optional[str] = None, 
                            end_date: Optional[str] = None) -> int:
        """
        Estimate total result count for a query without fetching results
        
        Args:
            query: Scopus search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            
        Returns:
            Estimated total result count
        """
        logger.info(f"Estimating Scopus result count for query: {query[:100]}...")
        
        params = {
            "query": query,
            "count": 0,  # Don't return actual results, just count
            "view": "STANDARD"
        }
        
        # Add date range if specified
        if start_date and end_date:
            date_filter = self._build_date_filter(start_date, end_date)
            params["query"] = f"({query}) AND {date_filter}"
        
        try:
            data = self._make_request_sync(params)
            
            total_results = int(data.get("search-results", {}).get("opensearch:totalResults", 0))
            
            logger.info(f"Estimated Scopus count: {total_results:,} articles")
            return total_results
            
        except Exception as e:
            logger.error(f"Error estimating Scopus result count: {e}")
            return 0
    
    def _build_date_filter(self, start_date: str, end_date: str) -> str:
        """Build date filter for Scopus query using PUBYEAR field"""
        
        # Extract years from date strings
        start_year = int(start_date.split('-')[0])
        end_year = int(end_date.split('-')[0])
        
        if start_year == end_year:
            # Same year - use exact match
            return f"PUBYEAR = {start_year}"
        else:
            # Different years - use range (Scopus uses > and < operators)
            return f"PUBYEAR > {start_year - 1} AND PUBYEAR < {end_year + 1}"
    
    def should_split_query(self, estimated_count: int) -> Tuple[bool, str]:
        """
        Determine if query should be split based on estimated count
        
        Args:
            estimated_count: Estimated result count
            
        Returns:
            Tuple of (should_split, strategy) where strategy is always 'yearly'
        """
        if estimated_count <= self.max_results_per_query:
            return False, 'none'
        else:
            # Always use yearly chunking with 5000 result limit per year
            # No monthly fallback - just take top results by citation count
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
            query: Scopus search query string
            start_date: Start date in YYYY or YYYY-MM format
            end_date: End date in YYYY or YYYY-MM format
            progress_callback: Optional callback for progress updates
            
        Returns:
            List of standardized article dictionaries
        """
        if progress_callback:
            progress_callback(f"Starting Scopus fetch for query: {query[:100]}...")
        
        # Estimate total count first
        total_count = self.estimate_result_count(query, start_date, end_date)
        
        if total_count == 0:
            logger.warning("No Scopus articles found for query")
            return []
        
        # Determine if we need to split the query
        should_split, strategy = self.should_split_query(total_count)
        
        if not should_split:
            # Fetch normally without chunking
            if progress_callback:
                progress_callback(f"Fetching {total_count:,} Scopus articles directly...")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        # Split query into chunks
        if start_date and end_date:
            # Always use yearly chunks (strategy is always 'yearly' when splitting)
            chunks = generate_yearly_chunks(start_date, end_date)
        else:
            # Can't split without date range
            logger.warning("Large Scopus result set but no date range provided - fetching first 5,000 results")
            return await self._fetch_single_chunk(query, start_date, end_date, progress_callback)
        
        if progress_callback:
            time_estimate = estimate_time_to_complete(len(chunks), 3.0)  # Rough estimate
            progress_callback(
                f"Scopus query has {total_count:,} results → Splitting into {len(chunks)} {strategy} chunks "
                f"(estimated time: {time_estimate})"
            )
        
        # Process chunks
        all_articles = []
        
        async with aiohttp.ClientSession() as session:
            for i, (chunk_start, chunk_end) in enumerate(chunks, 1):
                if progress_callback:
                    progress_callback(f"Processing Scopus chunk {i}/{len(chunks)}: {chunk_start} to {chunk_end}")
                
                # Fetch the chunk with yearly limit (no monthly fallback)
                chunk_articles = await self._fetch_chunk_with_yearly_limit(
                    session, query, chunk_start, chunk_end, progress_callback
                )
                all_articles.extend(chunk_articles)
                
                if progress_callback:
                    progress_callback(f"✅ Scopus chunk {i}/{len(chunks)} complete: {len(chunk_articles)} articles")
        
        logger.info(f"Completed Scopus chunked fetch: {len(all_articles)} total articles")
        return all_articles
    
    async def _fetch_chunk_with_yearly_limit(
        self,
        session: aiohttp.ClientSession,
        query: str,
        start_date: str,
        end_date: str,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict]:
        """
        Fetch a chunk with yearly limit - take up to 5000 results per year, no monthly fallback
        """
        # Check result count for this chunk
        count = await self._estimate_chunk_count(session, query, start_date, end_date)
        
        if count > self.max_results_per_query:
            # Too many results - take first 5000 (sorted by citation count)
            if progress_callback:
                progress_callback(f"📊 Yearly Scopus chunk {start_date}-{end_date} has {count:,} results - taking top {self.max_results_per_query:,}")
        
        # Fetch the chunk (API will naturally limit to max_results_per_query due to our loop logic)
        return await self._fetch_chunk_async(session, query, start_date, end_date, progress_callback)
    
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
        # Build Scopus query with date range
        date_query = query
        if start_date and end_date:
            # Add Scopus date filter
            date_query = f"{query} AND PUBYEAR >= {start_date[:4]} AND PUBYEAR <= {end_date[:4]}"
        
        params = {
            "query": date_query,
            "count": 0,  # We only want the count
            "view": "STANDARD"
        }
        
        headers = {
            "Accept": "application/json",
            "X-ELS-APIKey": self.api_key
        }
        
        try:
            async with session.get("https://api.elsevier.com/content/search/scopus", 
                                 params=params, headers=headers) as response:
                if response.status == 200:
                    result = await response.json()
                    return int(result.get('search-results', {}).get('opensearch:totalResults', 0))
                else:
                    logger.warning(f"Failed to estimate Scopus count for chunk {start_date}-{end_date}, assuming large")
                    return self.max_results_per_query + 1
        except Exception as e:
            logger.warning(f"Error estimating Scopus count for chunk {start_date}-{end_date}: {e}, assuming large")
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
        
        # Build query with date filter if provided
        full_query = query
        if start_date and end_date:
            date_filter = self._build_date_filter(start_date, end_date)
            full_query = f"({query}) AND {date_filter}"
        
        # Log the exact final query being sent to Scopus
        if progress_callback:
            progress_callback(f"🔎 Final SCOPUS query: {full_query}")
        
        all_articles = []
        fetched_at = get_fetch_timestamp()
        start = 0
        
        while True:
            params = {
                "query": full_query,
                "count": self.max_results_per_request,
                "start": start,
                "sort": self.sort,
                "view": "STANDARD"  # Use STANDARD view (COMPLETE requires special permissions)
            }
            
            try:
                data = await self._make_request_async(session, params)
                
                search_results = data.get("search-results", {})
                entries = search_results.get("entry", [])
                
                if not entries:
                    break
                
                # Parse articles from this batch
                batch_articles = []
                
                for entry in entries:
                    article_data = self._parse_scopus_entry(entry)
                    if article_data:
                        batch_articles.append(article_data)
                
                # Individual enrich with PubMed data if enabled
                if self.enrich_with_pubmed and self.metapub_fetcher:
                    enrichment_count = await self._individual_enrich_with_pubmed(batch_articles, progress_callback)
                    if progress_callback and enrichment_count > 0:
                        progress_callback(f"📋 Enriched {enrichment_count}/{len(batch_articles)} articles with PubMed data")
                
                # Standardize fields
                standardized_articles = batch_standardize_articles(batch_articles, 'scopus', fetched_at)
                all_articles.extend(standardized_articles)
                
                # Check if we've reached the end
                total_results = int(search_results.get("opensearch:totalResults", 0))
                if start + len(entries) >= total_results or start + len(entries) >= self.max_results_per_query:
                    break
                
                start += len(entries)
                
                if progress_callback:
                    progress_callback(f"Fetched {len(all_articles)} Scopus articles so far...")
                
            except Exception as e:
                logger.error(f"Error fetching Scopus chunk: {e}")
                break
        
        # Show final enrichment statistics
        if self.enrich_with_pubmed and self.metapub_fetcher and progress_callback:
            cache_stats = self.metapub_fetcher.get_cache_stats()
            if cache_stats['total_cached'] > 0:
                progress_callback(f"📊 MetaPub enrichment stats: {cache_stats['successful']}/{cache_stats['total_cached']} successful ({cache_stats['hit_rate']}% success rate)")
        
        return all_articles
    
    async def _individual_enrich_with_pubmed(self, articles: List[Dict], progress_callback: Optional[Callable[[str], None]] = None) -> int:
        """
        Enrich multiple articles with PubMed data using individual processing
        
        Args:
            articles: List of article dictionaries to enrich
            progress_callback: Optional progress callback
            
        Returns:
            Number of articles successfully enriched
        """
        if not self.metapub_fetcher or not articles:
            return 0
        
        # Collect PMIDs that need enrichment
        pmids_to_enrich = []
        pmid_to_article = {}
        
        for article in articles:
            pmid = article.get('pmid')
            if not pmid:
                continue
                
            # Smart skip logic - only enrich if data is poor quality
            existing_abstract = article.get('abstract', '').strip()
            existing_authors = article.get('authors', '').strip()
            
            need_abstract = not existing_abstract or len(existing_abstract) < 50
            need_authors = not existing_authors
            
            if need_abstract or need_authors:
                pmids_to_enrich.append(pmid)
                pmid_to_article[pmid] = article
        
        if not pmids_to_enrich:
            return 0
        
        if progress_callback:
            progress_callback(f"🔍 Individually enriching {len(pmids_to_enrich)} articles with MetaPub...")
        
        # Process articles one by one (individual enrichment only)
        enrichment_count = 0
        for i, pmid in enumerate(pmids_to_enrich, 1):
            try:
                # Individual enrichment using existing method
                enrichment_data = self.metapub_fetcher.fetch_article_data(pmid)
                
                if enrichment_data.get('success'):
                    article = pmid_to_article[pmid]
                    enrichment_made = False
                    
                    # Apply abstract if needed and available
                    existing_abstract = article.get('abstract', '').strip()
                    if (not existing_abstract or len(existing_abstract) < 50) and enrichment_data.get('abstract'):
                        enhanced_abstract = enrichment_data['abstract']
                        if len(enhanced_abstract) > 50:
                            article['abstract'] = enhanced_abstract
                            enrichment_made = True
                            logger.debug(f"✅ Enhanced abstract for PMID {pmid}")
                    
                    # Apply authors if needed and available
                    existing_authors = article.get('authors', '').strip()
                    if not existing_authors and enrichment_data.get('authors'):
                        enhanced_authors = enrichment_data['authors']
                        if isinstance(enhanced_authors, list) and enhanced_authors:
                            article['authors'] = '; '.join(enhanced_authors)
                            enrichment_made = True
                            logger.debug(f"✅ Enhanced authors for PMID {pmid}")
                        elif isinstance(enhanced_authors, str) and enhanced_authors.strip():
                            article['authors'] = enhanced_authors.strip()
                            enrichment_made = True
                            logger.debug(f"✅ Enhanced authors for PMID {pmid}")
                    
                    if enrichment_made:
                        enrichment_count += 1
                
                # Progress update every 5 articles
                if i % 5 == 0 and progress_callback:
                    progress_callback(f"   📋 Individual enrichment: {i}/{len(pmids_to_enrich)} processed")
                    
            except Exception as individual_error:
                logger.debug(f"Individual enrichment failed for PMID {pmid}: {individual_error}")
                continue
        
        logger.info(f"Individual enrichment completed: {enrichment_count}/{len(pmids_to_enrich)} successful")
        return enrichment_count
    
    async def _enrich_with_pubmed(self, article_data: Dict) -> Optional[Dict]:
        """Enrich Scopus article with PubMed data using PMID"""
        
        pmid = article_data.get('pmid')
        if not pmid or not self.metapub_fetcher:
            return None
        
        # Skip enrichment if we already have good data
        existing_abstract = article_data.get('abstract', '').strip()
        existing_authors = article_data.get('authors', '').strip()
        
        if existing_abstract and len(existing_abstract) > 100 and existing_authors:
            return None  # No need to enrich
        
        try:
            # Add small delay to avoid overwhelming PubMed  
            await asyncio.sleep(0.2)  # Slightly longer delay for PubMed politeness
            
            # Create enriched copy
            enriched_article = article_data.copy()
            enrichment_made = False
            
            # Use optimized single-call enrichment with timeout and caching
            need_abstract = not existing_abstract or len(existing_abstract) < 50
            need_authors = not existing_authors
            
            if need_abstract or need_authors:
                try:
                    # Single call gets both abstract and authors with timeout protection
                    enrichment_data = self.metapub_fetcher.fetch_article_data(pmid)
                    
                    if enrichment_data['success']:
                        # Apply abstract if needed and available
                        if need_abstract and enrichment_data.get('abstract'):
                            enhanced_abstract = enrichment_data['abstract']
                            if len(enhanced_abstract) > 50:
                                enriched_article['abstract'] = enhanced_abstract
                                enrichment_made = True
                                logger.debug(f"✅ Enhanced abstract for PMID {pmid}")
                        
                        # Apply authors if needed and available
                        if need_authors and enrichment_data.get('authors'):
                            enhanced_authors = enrichment_data['authors']
                            if isinstance(enhanced_authors, list) and enhanced_authors:
                                enriched_article['authors'] = '; '.join(enhanced_authors)
                                enrichment_made = True
                                logger.debug(f"✅ Enhanced authors for PMID {pmid}")
                            elif isinstance(enhanced_authors, str) and enhanced_authors.strip():
                                enriched_article['authors'] = enhanced_authors.strip()
                                enrichment_made = True
                                logger.debug(f"✅ Enhanced authors for PMID {pmid}")
                    else:
                        logger.debug(f"⚠️ PMID {pmid} enrichment failed: {enrichment_data.get('error', 'Unknown')} - continuing...")
                        
                except Exception as e:
                    # Never let enrichment break the main flow
                    logger.warning(f"⚠️ Exception enriching PMID {pmid}: {e} - skipping and continuing...")
                    pass
            
            return enriched_article if enrichment_made else None
            
        except Exception as e:
            logger.debug(f"Failed to enrich Scopus article with PMID {pmid}: {e}")
            return None
    
    def _parse_scopus_entry(self, entry: Dict) -> Optional[Dict]:
        """Parse a single Scopus entry into article dictionary"""
        
        try:
            # Extract basic information
            title = entry.get("dc:title", "").strip()
            if not title:
                return None
            
            # Authors
            authors = []
            author_data = entry.get("author", [])
            if isinstance(author_data, list):
                for author in author_data:
                    authname = author.get("authname", "").strip()
                    if authname:
                        authors.append(authname)
            
            # Publication info
            journal = entry.get("prism:publicationName", "").strip()
            
            # Date/Year
            cover_date = entry.get("prism:coverDate", "")
            year = ""
            if cover_date:
                year = cover_date.split("-")[0] if "-" in cover_date else cover_date[:4]
            
            # DOI
            doi = entry.get("prism:doi", "").strip()
            
            # Citations
            citations = 0
            cited_by = entry.get("citedby-count")
            if cited_by:
                try:
                    citations = int(cited_by)
                except (ValueError, TypeError):
                    citations = 0
            
            # Open access
            open_access = False
            oa_flag = entry.get("openaccess")
            if oa_flag:
                open_access = str(oa_flag).lower() in ['1', 'true', 'yes']
            
            # Links
            scopus_link = ""
            links = entry.get("link", [])
            for link in links:
                if isinstance(link, dict) and link.get("@ref") == "scopus":
                    scopus_link = link.get("@href", "")
                    break
            
            # Abstract (if available)
            abstract = entry.get("dc:description", "").strip()
            
            # PMID if available
            pmid = ""
            pubmed_id = entry.get("pubmed-id")
            if pubmed_id:
                pmid = str(pubmed_id).strip()
            
            return {
                'title': title,
                'abstract': abstract,
                'authors': '; '.join(authors),
                'journal': journal,
                'publication_year': year,
                'doi': doi,
                'pmid': pmid,
                'citations': citations,
                'open_access': open_access,
                'source': 'scopus',
                'link': scopus_link,
                'scopus_id': entry.get("dc:identifier", "").replace("SCOPUS_ID:", "")
            }
            
        except Exception as e:
            logger.error(f"Error parsing Scopus entry: {e}")
            return None


# Convenience function for backward compatibility
async def fetch_scopus_articles(
    query: str,
    api_key: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    progress_callback: Optional[Callable[[str], None]] = None,
    sort: str = "-citedby-count,+pubyear",
    enrich_with_pubmed: bool = True
) -> List[Dict]:
    """
    Convenience function to fetch Scopus articles with automatic chunking
    
    Args:
        query: Scopus search query string
        api_key: Elsevier/Scopus API key (required)
        start_date: Start date in YYYY or YYYY-MM format
        end_date: End date in YYYY or YYYY-MM format
        progress_callback: Optional progress callback function
        sort: Sort order (default: most cited first, then newest)
        enrich_with_pubmed: Whether to enrich with PubMed data when PMID available
        
    Returns:
        List of standardized article dictionaries
    """
    fetcher = ScopusBulkFetcher(api_key=api_key, sort=sort, enrich_with_pubmed=enrich_with_pubmed)
    return await fetcher.fetch_articles_chunked(query, start_date, end_date, progress_callback)


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    import asyncio
    
    load_dotenv()
    
    # Get API key from environment
    api_key = os.getenv('SCOPUS_API_KEY')
    
    if not api_key:
        print("❌ Please set SCOPUS_API_KEY in your .env file")
        exit(1)
    
    async def test_fetcher():
        def progress_callback(message):
            print(f"📥 {message}")
        
        # Test query
        test_query = 'TITLE-ABS-KEY(recombinant AND "E. coli" AND protein)'
        
        articles = await fetch_scopus_articles(
            query=test_query,
            api_key=api_key,
            start_date="2022",
            end_date="2024",
            progress_callback=progress_callback
        )
        
        print(f"Fetched {len(articles)} Scopus articles total")
        
        # Show first few articles
        for i, article in enumerate(articles[:3], 1):
            print(f"\n{i}. {article['title'][:100]}...")
            print(f"   Authors: {article['authors'][:100]}...")
            print(f"   Journal: {article['journal']}")
            print(f"   Year: {article['publication_year']}")
            print(f"   Citations: {article['citations']}")
            print(f"   Source: {article['source']}")
    
    asyncio.run(test_fetcher())