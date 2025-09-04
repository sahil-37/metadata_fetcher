"""Field mapping and normalization utilities for standardizing article metadata"""

from typing import Dict, List, Any, Optional
from datetime import datetime
import json
from langdetect import detect
from langdetect.lang_detect_exception import LangDetectException
import logging

logger = logging.getLogger(__name__)

# Standard field mappings for normalization
FIELD_MAPPINGS = {
    # Title variations
    'title': 'title',
    'article_title': 'title',
    'publication_title': 'title',
    
    # Abstract variations  
    'abstract': 'abstract',
    'description': 'abstract',
    'summary': 'abstract',
    
    # Author variations
    'authors': 'authors',
    'author': 'authors',
    'creator': 'authors',
    'author_names': 'authors',
    
    # Journal variations
    'journal': 'journal',
    'publication': 'journal',
    'venue': 'journal',
    'publication_name': 'journal',
    'source': 'journal',
    'container_title': 'journal',
    
    # Year variations
    'year': 'publication_year',
    'publication_year': 'publication_year',
    'pub_year': 'publication_year',
    'date': 'publication_year',
    'published': 'publication_year',
    
    # DOI variations
    'doi': 'doi',
    'digital_object_identifier': 'doi',
    
    # PMID variations
    'pmid': 'pmid',
    'pubmed_id': 'pmid',
    'pubmed_pmid': 'pmid',
    
    # Citation variations
    'citations': 'citations',
    'citation_count': 'citations',
    'cited_by': 'citations',
    'times_cited': 'citations',
    
    # Open access variations
    'open_access': 'open_access',
    'free_full_text': 'open_access',
    'is_open_access': 'open_access',
    'oa_status': 'open_access',
    
    # Links variations - these get processed specially
    'pubmed_link': '_temp_links',
    'link': '_temp_links',
    'url': '_temp_links',
    'external_urls': '_temp_links',
    
    # Source variations
    'source': 'source',
    'database': 'source',
    'fetched_from': 'source'
}

def detect_language(text: str) -> str:
    """
    Detect language of text, return 'en' for English or mixed-English content
    
    Args:
        text: Text to analyze
        
    Returns:
        'en' if English/mixed-English, 'other' otherwise
    """
    if not text or len(text.strip()) < 10:
        return 'en'  # Default to English for short/empty text
    
    try:
        detected = detect(text)
        # Accept English and common mixed-language patterns
        if detected == 'en':
            return 'en'
        
        # Check for mixed-English content by looking for common English words
        english_indicators = ['the', 'and', 'or', 'in', 'of', 'to', 'for', 'with', 'by', 'from']
        text_lower = text.lower()
        english_word_count = sum(1 for word in english_indicators if f' {word} ' in text_lower)
        
        if english_word_count >= 3:  # Threshold for mixed-English content
            return 'en'
        
        return 'other'
        
    except (LangDetectException, Exception):
        return 'en'  # Default to English if detection fails


def normalize_open_access(value: Any) -> bool:
    """
    Normalize various open access indicators to boolean
    
    Args:
        value: Open access indicator (string, boolean, etc.)
        
    Returns:
        Boolean open access status
    """
    if isinstance(value, bool):
        return value
    
    if isinstance(value, str):
        value_lower = value.lower().strip()
        true_values = {'yes', 'true', '1', 'open', 'free', 'available'}
        return value_lower in true_values
    
    if isinstance(value, (int, float)):
        return bool(value)
    
    return False


def normalize_citations(value: Any) -> int:
    """
    Normalize citation count to integer
    
    Args:
        value: Citation count (string, int, float, etc.)
        
    Returns:
        Integer citation count
    """
    if value is None:
        return 0
    
    try:
        if isinstance(value, str):
            # Handle strings like "23 citations", "cited by 45", etc.
            import re
            numbers = re.findall(r'\d+', value)
            if numbers:
                return int(numbers[0])
            return 0
        
        return max(0, int(float(value)))
        
    except (ValueError, TypeError):
        return 0


def normalize_authors(value: Any) -> str:
    """
    Normalize author information to semicolon-separated string
    
    Args:
        value: Author information (string, list, etc.)
        
    Returns:
        Semicolon-separated author string
    """
    if value is None:
        return ""
    
    if isinstance(value, list):
        # Filter out empty strings and join with semicolons
        authors = [str(author).strip() for author in value if str(author).strip()]
        return '; '.join(authors)
    
    if isinstance(value, str):
        # Already formatted or single author
        return value.strip()
    
    return str(value).strip()


def extract_year_from_date(date_value: Any) -> str:
    """
    Extract year from various date formats
    
    Args:
        date_value: Date in various formats
        
    Returns:
        Year as string, empty if not found
    """
    if not date_value:
        return ""
    
    date_str = str(date_value).strip()
    
    # Try to extract 4-digit year
    import re
    year_match = re.search(r'\b(19|20)\d{2}\b', date_str)
    if year_match:
        return year_match.group()
    
    # Try parsing as datetime
    try:
        for fmt in ['%Y-%m-%d', '%Y/%m/%d', '%Y-%m', '%Y/%m', '%Y']:
            try:
                parsed_date = datetime.strptime(date_str[:10], fmt)
                return str(parsed_date.year)
            except ValueError:
                continue
    except Exception:
        pass
    
    return ""


def process_links(article_data: Dict[str, Any]) -> List[str]:
    """
    Process and collect all link-related fields into a list
    
    Args:
        article_data: Raw article data
        
    Returns:
        List of unique links
    """
    links = set()
    
    # Common link field names
    link_fields = ['pubmed_link', 'link', 'url', 'external_urls', 'doi_link', 'pdf_url']
    
    for field in link_fields:
        value = article_data.get(field)
        if value:
            if isinstance(value, str) and value.strip():
                links.add(value.strip())
            elif isinstance(value, list):
                for link in value:
                    if isinstance(link, str) and link.strip():
                        links.add(link.strip())
    
    # Add DOI link if DOI exists but no direct link
    doi = article_data.get('doi')
    if doi and not any('doi.org' in link for link in links):
        doi_clean = doi.replace('https://doi.org/', '').replace('http://doi.org/', '').replace('doi:', '')
        if doi_clean:
            links.add(f"https://doi.org/{doi_clean}")
    
    return sorted(list(links))


def standardize_article_fields(article_data: Dict[str, Any], source: str, fetched_at: str) -> Dict[str, Any]:
    """
    Standardize article fields according to the defined schema
    
    Args:
        article_data: Raw article data from fetcher
        source: Source database name
        fetched_at: Timestamp when article was fetched
        
    Returns:
        Standardized article dictionary
    """
    standardized = {
        'title': '',
        'abstract': '',
        'authors': '',
        'journal': '',
        'publication_year': '',
        'doi': '',
        'pmid': '',
        'citations': 0,
        'open_access': False,
        'source': source,
        'links': [],
        'fetched_at': fetched_at
    }
    
    # Map fields using the field mapping dictionary
    for original_field, value in article_data.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
            
        mapped_field = FIELD_MAPPINGS.get(original_field.lower(), original_field)
        
        if mapped_field in standardized:
            if mapped_field == 'publication_year':
                standardized[mapped_field] = extract_year_from_date(value)
            elif mapped_field == 'open_access':
                standardized[mapped_field] = normalize_open_access(value)
            elif mapped_field == 'citations':
                standardized[mapped_field] = normalize_citations(value)
            elif mapped_field == 'authors':
                standardized[mapped_field] = normalize_authors(value)
            else:
                standardized[mapped_field] = str(value).strip()
    
    # Process links specially
    standardized['links'] = process_links(article_data)
    
    # Ensure source is set
    if not standardized['source']:
        standardized['source'] = source
    
    # Filter by language - keep only English or mixed-English content
    title_lang = detect_language(standardized['title'])
    if title_lang != 'en':
        return None  # Filter out non-English articles
    
    return standardized


def batch_standardize_articles(articles: List[Dict[str, Any]], source: str, fetched_at: str) -> List[Dict[str, Any]]:
    """
    Standardize a batch of articles
    
    Args:
        articles: List of raw article data
        source: Source database name
        fetched_at: Timestamp when articles were fetched
        
    Returns:
        List of standardized articles (filtered for English content)
    """
    standardized_articles = []
    
    for article in articles:
        try:
            standardized = standardize_article_fields(article, source, fetched_at)
            if standardized:  # Only add if not filtered out
                standardized_articles.append(standardized)
        except Exception as e:
            logger.warning(f"Failed to standardize article: {e}")
            continue
    
    return standardized_articles