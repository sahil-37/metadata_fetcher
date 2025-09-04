"""Timestamp utility functions for the literature fetcher application"""

from datetime import datetime, timezone
from typing import Optional
import time


def get_fetch_timestamp() -> str:
    """
    Get current timestamp in ISO format for fetched_at field
    
    Returns:
        ISO formatted timestamp string
    """
    return datetime.now(timezone.utc).isoformat()


def format_date_range(start_date: str, end_date: str) -> str:
    """
    Format date range for API queries
    
    Args:
        start_date: Start date in YYYY or YYYY-MM format
        end_date: End date in YYYY or YYYY-MM format
        
    Returns:
        Formatted date range string for API queries
    """
    return f"{start_date}:{end_date}"


def parse_date_to_year_month(date_str: str) -> tuple[int, Optional[int]]:
    """
    Parse date string to year and optional month
    
    Args:
        date_str: Date in YYYY or YYYY-MM format
        
    Returns:
        Tuple of (year, month) where month is None if not specified
    """
    parts = date_str.split('-')
    year = int(parts[0])
    month = int(parts[1]) if len(parts) > 1 else None
    return year, month


def generate_yearly_chunks(start_date: str, end_date: str) -> list[tuple[str, str]]:
    """
    Generate yearly date chunks for splitting large queries
    
    Args:
        start_date: Start date in YYYY or YYYY-MM format
        end_date: End date in YYYY or YYYY-MM format
        
    Returns:
        List of (start_chunk, end_chunk) tuples for each year
    """
    start_year, start_month = parse_date_to_year_month(start_date)
    end_year, end_month = parse_date_to_year_month(end_date)
    
    chunks = []
    for year in range(start_year, end_year + 1):
        if year == start_year and year == end_year:
            # Same year
            chunks.append((start_date, end_date))
        elif year == start_year:
            # First year
            chunk_end = f"{year}-12" if start_month else str(year)
            chunks.append((start_date, chunk_end))
        elif year == end_year:
            # Last year
            chunk_start = f"{year}-01" if end_month else str(year)
            chunks.append((chunk_start, end_date))
        else:
            # Middle years
            chunks.append((str(year), str(year)))
    
    return chunks


def generate_monthly_chunks(start_date: str, end_date: str) -> list[tuple[str, str]]:
    """
    Generate monthly date chunks for splitting very large queries
    
    Args:
        start_date: Start date in YYYY-MM format
        end_date: End date in YYYY-MM format
        
    Returns:
        List of (start_chunk, end_chunk) tuples for each month
    """
    start_year, start_month = parse_date_to_year_month(start_date)
    end_year, end_month = parse_date_to_year_month(end_date)
    
    # Default to month 1 if not specified
    if start_month is None:
        start_month = 1
    if end_month is None:
        end_month = 12
    
    chunks = []
    current_year = start_year
    current_month = start_month
    
    while current_year < end_year or (current_year == end_year and current_month <= end_month):
        chunk_date = f"{current_year}-{current_month:02d}"
        chunks.append((chunk_date, chunk_date))
        
        current_month += 1
        if current_month > 12:
            current_month = 1
            current_year += 1
    
    return chunks


def generate_monthly_chunks_for_year(start_date: str, end_date: str) -> list[tuple[str, str]]:
    """
    Generate monthly chunks for a specific year range (used for fallback when yearly chunks are too large)
    
    Args:
        start_date: Start date in YYYY or YYYY-MM format  
        end_date: End date in YYYY or YYYY-MM format
        
    Returns:
        List of (start_chunk, end_chunk) tuples for each month in the range
    """
    return generate_monthly_chunks(start_date, end_date)


def estimate_time_to_complete(total_requests: int, rate_limit_delay: float) -> str:
    """
    Estimate time to complete all requests given rate limiting
    
    Args:
        total_requests: Total number of API requests needed
        rate_limit_delay: Delay between requests in seconds
        
    Returns:
        Human-readable time estimate
    """
    total_seconds = total_requests * rate_limit_delay
    
    if total_seconds < 60:
        return f"{total_seconds:.0f} seconds"
    elif total_seconds < 3600:
        minutes = total_seconds / 60
        return f"{minutes:.1f} minutes"
    else:
        hours = total_seconds / 3600
        return f"{hours:.1f} hours"