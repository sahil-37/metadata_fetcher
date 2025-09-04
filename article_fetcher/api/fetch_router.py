"""FastAPI router for literature fetching with async processing and progress tracking"""

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import asyncio
import logging
import os
import csv
from datetime import datetime
import json

from ..fetchers.pubmed_fetcher_bulk import fetch_pubmed_articles
from ..fetchers.scopus_fetcher_bulk import fetch_scopus_articles  
from ..fetchers.semantic_scholar_fetcher_bulk import fetch_semantic_scholar_articles
from ..utils.timestamp import get_fetch_timestamp
from ..utils.field_mapper import batch_standardize_articles
from ..utils.query_builder import build_comprehensive_protein_query, DatabaseType

logger = logging.getLogger(__name__)

router = APIRouter()

# Pydantic models for request/response
class FetchRequest(BaseModel):
    queries: List[str] = Field(..., description="List of search queries (one per line)")
    sources: List[str] = Field(..., description="List of sources: 'pubmed', 'scopus', 'semantic_scholar'")
    start_date: Optional[str] = Field(None, description="Start date in YYYY or YYYY-MM format")
    end_date: Optional[str] = Field(None, description="End date in YYYY or YYYY-MM format")
    intelligent_query: bool = Field(False, description="Use intelligent query building for protein terms")
    
class FetchResponse(BaseModel):
    task_id: str
    status: str
    message: str
    total_articles: int = 0
    results_by_source: Dict[str, int] = {}
    logs: List[str] = []

class FetchStatus(BaseModel):
    task_id: str
    status: str  # 'pending', 'running', 'completed', 'failed'
    progress: str
    total_articles: int = 0
    results_by_source: Dict[str, int] = {}
    logs: List[str] = []
    error: Optional[str] = None

# In-memory storage for task status (in production, use Redis or similar)
task_storage: Dict[str, FetchStatus] = {}

def get_api_credentials() -> Dict[str, Optional[str]]:
    """Get API credentials from environment variables"""
    return {
        'ncbi_email': os.getenv('NCBI_EMAIL', 'maaheshwarispandan21@gmail.com'),
        'ncbi_api_key': os.getenv('NCBI_API_KEY'),
        'scopus_api_key': os.getenv('SCOPUS_API_KEY'),
        'semantic_scholar_api_key': os.getenv('SEMANTIC_SCHOLAR_API_KEY')
    }

def get_database_type(source: str) -> DatabaseType:
    """Convert source string to DatabaseType enum"""
    source_map = {
        'pubmed': DatabaseType.PUBMED,
        'scopus': DatabaseType.SCOPUS,
        'semantic_scholar': DatabaseType.SEMANTIC_SCHOLAR
    }
    return source_map.get(source, DatabaseType.PUBMED)

def save_articles_to_csv(articles: List[Dict], source: str) -> str:
    """Save articles to CSV file and return filename"""
    if not articles:
        return ""
    
    # Ensure data directory exists
    os.makedirs("data/raw", exist_ok=True)
    
    filename = f"data/raw/{source}_articles.csv"
    
    try:
        # Get field names from first article
        fieldnames = list(articles[0].keys())
        
        with open(filename, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(articles)
            
        logger.info(f"Saved {len(articles)} {source} articles to {filename}")
        return filename
        
    except Exception as e:
        logger.error(f"Error saving {source} articles to CSV: {e}")
        return ""

async def fetch_from_source(
    source: str, 
    query: str, 
    start_date: Optional[str], 
    end_date: Optional[str],
    credentials: Dict[str, Optional[str]],
    progress_callback
) -> List[Dict]:
    """Fetch articles from a specific source"""
    
    try:
        if source == 'pubmed':
            if not credentials['ncbi_email']:
                raise ValueError("NCBI email is required for PubMed")
            return await fetch_pubmed_articles(
                query=query,
                email=credentials['ncbi_email'],
                api_key=credentials['ncbi_api_key'],
                start_date=start_date,
                end_date=end_date,
                progress_callback=progress_callback
            )
            
        elif source == 'scopus':
            if not credentials['scopus_api_key']:
                raise ValueError("Scopus API key is required")
            return await fetch_scopus_articles(
                query=query,
                api_key=credentials['scopus_api_key'],
                start_date=start_date,
                end_date=end_date,
                progress_callback=progress_callback
            )
            
        elif source == 'semantic_scholar':
            return await fetch_semantic_scholar_articles(
                query=query,
                api_key=credentials['semantic_scholar_api_key'],
                start_date=start_date,
                end_date=end_date,
                progress_callback=progress_callback
            )
            
        else:
            raise ValueError(f"Unknown source: {source}")
            
    except Exception as e:
        logger.error(f"Error fetching from {source}: {e}")
        raise

async def run_fetch_task(task_id: str, request: FetchRequest):
    """Background task to run the actual fetching"""
    
    task_storage[task_id].status = "running"
    task_storage[task_id].progress = "Initializing fetch task..."
    
    try:
        credentials = get_api_credentials()
        all_results = {}
        total_articles = 0
        
        # Progress callback to update task status
        def progress_callback(message: str):
            task_storage[task_id].progress = message
            task_storage[task_id].logs.append(f"{datetime.now().strftime('%H:%M:%S')} - {message}")
        
        progress_callback("Starting literature fetch...")
        
        # Process each query-source combination, or generate general query if empty list in intelligent mode
        queries_to_process = request.queries if request.queries else [""]
        
        for query_idx, query in enumerate(queries_to_process, 1):
            display_query = query if query else "general protein engineering"
            progress_callback(f"Processing query {query_idx}/{len(queries_to_process)}: {display_query[:50]}...")
            
            for source in request.sources:
                # Build intelligent query if enabled
                if request.intelligent_query:
                    database_type = get_database_type(source)
                    processed_query = build_comprehensive_protein_query(query, database_type)
                    if query:
                        progress_callback(f"🧠 Intelligent Query Mode: Converting '{query}' to sophisticated search pattern")
                    else:
                        progress_callback(f"🧠 Intelligent Query Mode: Building general protein engineering query")
                else:
                    processed_query = query
                
                # Show full query being used
                date_info = ""
                if request.start_date and request.end_date:
                    date_info = f" | Date Range: {request.start_date} to {request.end_date}"
                
                # Create a query logger callback to capture the final query
                final_query_used = None
                
                def query_aware_callback(message: str):
                    nonlocal final_query_used
                    # Capture final query messages
                    if "Final query sent to" in message or "Query with date filter" in message:
                        final_query_used = message
                    progress_callback(message)
                
                progress_callback(f"📋 {source.upper()} Input Query: {processed_query[:150]}...{date_info}")
                progress_callback(f"🔍 Estimating result count for {source.title()}...")
                
                try:
                    # Fetch articles for this query-source combination
                    articles = await fetch_from_source(
                        source=source,
                        query=processed_query,
                        start_date=request.start_date,
                        end_date=request.end_date,
                        credentials=credentials,
                        progress_callback=query_aware_callback
                    )
                    
                    if articles:
                        # Initialize source results if not exists
                        if source not in all_results:
                            all_results[source] = []
                        
                        all_results[source].extend(articles)
                        total_articles += len(articles)
                        
                        progress_callback(f"✅ {len(articles)} articles fetched from {source.title()}")
                        if request.intelligent_query:
                            progress_callback(f"📝 Original user input: '{query}'")
                            progress_callback(f"📝 Intelligent query generated: {processed_query[:200]}...")
                        else:
                            progress_callback(f"📝 Direct query used: {processed_query[:200]}...")
                    else:
                        progress_callback(f"⚠️ No records found in {source.title()} for query: {query[:50]}")
                        
                except Exception as e:
                    error_msg = f"❌ Error fetching from {source} for query '{query[:50]}': {str(e)}"
                    progress_callback(error_msg)
                    logger.error(error_msg)
                    continue
        
        # Save results to CSV files
        progress_callback("Saving results to CSV files...")
        results_by_source = {}
        
        for source, articles in all_results.items():
            if articles:
                filename = save_articles_to_csv(articles, source)
                results_by_source[source] = len(articles)
                progress_callback(f"Saved {len(articles)} records to {filename}")
            else:
                results_by_source[source] = 0
        
        # Update final task status
        task_storage[task_id].status = "completed"
        task_storage[task_id].total_articles = total_articles
        task_storage[task_id].results_by_source = results_by_source
        task_storage[task_id].progress = f"✅ Fetch completed! Total articles: {total_articles}"
        
        # Final summary
        summary_lines = [
            f"📊 Fetch Summary:",
            f"  • Total queries processed: {len(request.queries)}",
            f"  • Total sources: {len(request.sources)}",
            f"  • Total articles fetched: {total_articles}"
        ]
        
        for source, count in results_by_source.items():
            summary_lines.append(f"  • {source.title()}: {count:,} articles")
            
        for line in summary_lines:
            task_storage[task_id].logs.append(f"{datetime.now().strftime('%H:%M:%S')} - {line}")
        
        logger.info(f"Fetch task {task_id} completed successfully with {total_articles} articles")
        
    except Exception as e:
        error_msg = f"Fetch task failed: {str(e)}"
        task_storage[task_id].status = "failed"
        task_storage[task_id].error = error_msg
        task_storage[task_id].progress = f"❌ {error_msg}"
        logger.error(f"Fetch task {task_id} failed: {e}")

@router.post("/fetch", response_model=FetchResponse)
async def start_fetch(request: FetchRequest, background_tasks: BackgroundTasks):
    """Start a literature fetch task"""
    
    # Validate request
    if not request.queries and not request.intelligent_query:
        raise HTTPException(status_code=400, detail="At least one query is required")
    
    if not request.sources:
        raise HTTPException(status_code=400, detail="At least one source is required")
    
    valid_sources = ['pubmed', 'scopus', 'semantic_scholar']
    invalid_sources = [s for s in request.sources if s not in valid_sources]
    if invalid_sources:
        raise HTTPException(
            status_code=400, 
            detail=f"Invalid sources: {invalid_sources}. Valid sources: {valid_sources}"
        )
    
    # Check required credentials
    credentials = get_api_credentials()
    missing_creds = []
    
    if 'pubmed' in request.sources and not credentials['ncbi_email']:
        missing_creds.append("NCBI_EMAIL (required for PubMed)")
    
    if 'scopus' in request.sources and not credentials['scopus_api_key']:
        missing_creds.append("SCOPUS_API_KEY (required for Scopus)")
    
    if missing_creds:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required credentials: {', '.join(missing_creds)}"
        )
    
    # Generate unique task ID
    task_id = f"fetch_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{hash(str(request)) % 10000:04d}"
    
    # Initialize task status
    task_storage[task_id] = FetchStatus(
        task_id=task_id,
        status="pending",
        progress="Task queued...",
        logs=[f"{datetime.now().strftime('%H:%M:%S')} - Task created with ID: {task_id}"]
    )
    
    # Start background task
    background_tasks.add_task(run_fetch_task, task_id, request)
    
    return FetchResponse(
        task_id=task_id,
        status="pending",
        message=f"Fetch task started with ID: {task_id}. Use /fetch/status/{task_id} to check progress."
    )

@router.get("/fetch/status/{task_id}", response_model=FetchStatus)
async def get_fetch_status(task_id: str):
    """Get status of a fetch task"""
    
    if task_id not in task_storage:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    
    return task_storage[task_id]

@router.get("/fetch/tasks")
async def list_fetch_tasks():
    """List all fetch tasks"""
    
    return {
        "tasks": [
            {
                "task_id": task_id,
                "status": status.status,
                "progress": status.progress,
                "total_articles": status.total_articles
            }
            for task_id, status in task_storage.items()
        ]
    }

@router.delete("/fetch/tasks/{task_id}")
async def delete_fetch_task(task_id: str):
    """Delete a fetch task from storage"""
    
    if task_id not in task_storage:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    
    del task_storage[task_id]
    
    return {"message": f"Task {task_id} deleted successfully"}

@router.post("/deduplicate")
async def run_deduplication():
    """Run deduplication on processed articles"""
    
    try:
        from ..processors.deduplicate_metadata import run_deduplication_on_files
        
        logger.info("Starting deduplication process...")
        
        # Run deduplication on CSV files in data/raw
        result = run_deduplication_on_files(
            input_dir="data/raw",
            output_dir="data/processed"
        )
        
        if result:
            # Extract file information from the result dictionary
            json_path = result["json_file"]
            csv_path = result["csv_file"]
            summary = result["summary"]
            
            return {
                "status": "success",
                "message": f"Deduplication completed successfully - {summary['duplicates_removed']} duplicates removed",
                "files": {
                    "json": {
                        "filename": os.path.basename(json_path),
                        "full_path": json_path
                    },
                    "csv": {
                        "filename": os.path.basename(csv_path),
                        "full_path": csv_path
                    }
                },
                "summary": summary
            }
        else:
            return {
                "status": "warning",
                "message": "No articles found to deduplicate",
                "files": None
            }
            
    except Exception as e:
        logger.error(f"Error running deduplication: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to run deduplication: {str(e)}")

@router.get("/sources")
async def get_available_sources():
    """Get information about available sources and their requirements"""
    
    credentials = get_api_credentials()
    
    sources = {
        "pubmed": {
            "name": "PubMed",
            "description": "NCBI PubMed database for biomedical literature",
            "required_credentials": ["NCBI_EMAIL"],
            "optional_credentials": ["NCBI_API_KEY"],
            "available": bool(credentials['ncbi_email']),
            "rate_limit": "3/sec (10/sec with API key)",
            "max_results": 10000
        },
        "scopus": {
            "name": "Scopus",
            "description": "Elsevier Scopus database for scientific literature",
            "required_credentials": ["SCOPUS_API_KEY"],
            "optional_credentials": [],
            "available": bool(credentials['scopus_api_key']),
            "rate_limit": "10/sec",
            "max_results": 5000
        },
        "semantic_scholar": {
            "name": "Semantic Scholar",
            "description": "Allen Institute's Semantic Scholar for computer science and biomedical literature",
            "required_credentials": [],
            "optional_credentials": ["SEMANTIC_SCHOLAR_API_KEY"],
            "available": True,  # No key required, but recommended
            "rate_limit": "1/sec (100/sec with API key)",
            "max_results": 10000
        }
    }
    
    return {"sources": sources}