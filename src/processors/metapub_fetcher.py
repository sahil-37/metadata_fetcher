# /src/fetchers/metapub_fetcher.py
from metapub import PubMedFetcher
import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Optional, Dict, Tuple

logger = logging.getLogger(__name__)

class TimeoutException(Exception):
    pass

class MetaPubFetcher:
    def __init__(self):
        """Initialize MetaPubFetcher to interact with PubMed."""
        self.fetcher = PubMedFetcher()
        self.timeout = 15  # 15 second timeout per PMID
        self.cache = {}  # Cache articles to avoid redundant API calls
        
    def _fetch_article_with_timeout(self, pmid: str) -> Optional[object]:
        """Fetch article with timeout and caching using thread-safe approach"""
        # Check cache first
        if pmid in self.cache:
            logger.debug(f"Using cached article for PMID {pmid}")
            return self.cache[pmid]
            
        def _fetch_article():
            """Internal method to fetch article without timeout handling"""
            return self.fetcher.article_by_pmid(pmid)
        
        try:
            logger.debug(f"Fetching article for PMID {pmid} (timeout: {self.timeout}s)")
            
            # Use ThreadPoolExecutor for timeout handling (thread-safe)
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_fetch_article)
                try:
                    article = future.result(timeout=self.timeout)
                    # Cache successful result (including None)
                    self.cache[pmid] = article
                    logger.debug(f"Successfully fetched and cached article for PMID {pmid}")
                    return article
                except FuturesTimeoutError:
                    logger.warning(f"Timeout fetching article for PMID {pmid} (>{self.timeout}s)")
                    self.cache[pmid] = None  # Cache failure to avoid retry
                    return None
            
        except Exception as e:
            logger.warning(f"Error fetching article for PMID {pmid}: {e}")
            self.cache[pmid] = None  # Cache failure to avoid retry
            return None
    
    def fetch_article_data(self, pmid: str) -> Dict[str, Optional[str]]:
        """Fetch both abstract and authors in a single call with timeout"""
        result = {
            'abstract': None,
            'authors': None,
            'success': False,
            'error': None
        }
        
        try:
            article = self._fetch_article_with_timeout(pmid)
            
            if article:
                # Extract abstract
                if hasattr(article, 'abstract') and article.abstract:
                    result['abstract'] = article.abstract.strip()
                    
                # Extract authors
                if hasattr(article, 'authors') and article.authors:
                    result['authors'] = article.authors
                    
                result['success'] = True
                logger.debug(f"Successfully enriched PMID {pmid}")
            else:
                result['error'] = 'Article not found or inaccessible'
                logger.debug(f"No article data found for PMID {pmid}")
                
        except Exception as e:
            result['error'] = str(e)
            logger.warning(f"Failed to enrich PMID {pmid}: {e}")
            
        return result

    def fetch_abstract(self, pmid: str) -> Optional[str]:
        """Fetch abstract from PubMed using MetaPub with timeout - kept for backward compatibility"""
        data = self.fetch_article_data(pmid)
        return data.get('abstract')
       
    def fetch_authors(self, pmid: str) -> Optional[list]:
        """Fetch list of authors for a PubMed article with timeout - kept for backward compatibility"""
        data = self.fetch_article_data(pmid)
        return data.get('authors')
        
    def fetch_batch_article_data(self, pmids: list[str], batch_size: int = 8) -> Dict[str, Dict]:
        """
        Fetch article data for multiple PMIDs efficiently in batches
        
        Args:
            pmids: List of PMIDs to fetch
            batch_size: Number of PMIDs to process simultaneously (default 8)
            
        Returns:
            Dictionary mapping PMID -> article data
        """
        results = {}
        
        # Filter out already cached PMIDs
        uncached_pmids = [pmid for pmid in pmids if pmid not in self.cache]
        
        if not uncached_pmids:
            # Return cached results
            for pmid in pmids:
                if self.cache.get(pmid):
                    results[pmid] = {
                        'abstract': getattr(self.cache[pmid], 'abstract', None),
                        'authors': getattr(self.cache[pmid], 'authors', None),
                        'success': True,
                        'error': None
                    }
                else:
                    results[pmid] = {'abstract': None, 'authors': None, 'success': False, 'error': 'Cached failure'}
            return results
        
        logger.debug(f"Batch processing {len(uncached_pmids)} uncached PMIDs in batches of {batch_size}")
        
        # Process in batches to avoid overwhelming PubMed
        for i in range(0, len(uncached_pmids), batch_size):
            batch = uncached_pmids[i:i + batch_size]
            logger.debug(f"Processing batch {i//batch_size + 1}: {len(batch)} PMIDs")
            
            for pmid in batch:
                try:
                    # Use existing single-fetch method with timeout and caching
                    result = self.fetch_article_data(pmid)
                    results[pmid] = result
                    
                    # Small delay between requests in batch
                    time.sleep(0.1)  # Reduced from 0.2s for batch processing
                    
                except Exception as e:
                    logger.warning(f"Error in batch processing PMID {pmid}: {e}")
                    results[pmid] = {'abstract': None, 'authors': None, 'success': False, 'error': str(e)}
            
            # Longer pause between batches
            if i + batch_size < len(uncached_pmids):
                time.sleep(0.3)  # Brief pause between batches
        
        # Add cached results for already-processed PMIDs
        for pmid in pmids:
            if pmid not in results and pmid in self.cache:
                if self.cache[pmid]:
                    results[pmid] = {
                        'abstract': getattr(self.cache[pmid], 'abstract', None),
                        'authors': getattr(self.cache[pmid], 'authors', None),
                        'success': True,
                        'error': None
                    }
                else:
                    results[pmid] = {'abstract': None, 'authors': None, 'success': False, 'error': 'Cached failure'}
        
        logger.debug(f"Batch processing complete: {len(results)} results returned")
        return results
        
    def get_cache_stats(self) -> Dict[str, int]:
        """Get cache statistics for debugging"""
        total = len(self.cache)
        successful = sum(1 for article in self.cache.values() if article is not None)
        failed = total - successful
        
        return {
            'total_cached': total,
            'successful': successful,
            'failed': failed,
            'hit_rate': round(successful / total * 100, 1) if total > 0 else 0
        }
