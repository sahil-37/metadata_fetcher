# /config.py

# Load environment variables from a .env file for security (optional, but recommended for API keys)
import os
from dotenv import load_dotenv

# Load environment variables from a .env file if it exists
load_dotenv()

# Scopus API configuration
SCOPUS_API_KEY = os.getenv("SCOPUS_API_KEY", "your_scopus_api_key_here")  # Optional, fallback to default value
SCOPUS_BASE_URL = "https://api.elsevier.com/content/search/scopus"
SCOPUS_SORT_ORDER = "citedby-count"
SCOPUS_DATE_RANGE = "2000-2023"

# PubMed API configuration (using Metapub)
PUBMED_BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PUBMED_EMAIL = os.getenv("PUBMED_EMAIL", "your_email@example.com")  # PubMed requires an email for identification
PUBMED_API_KEY = os.getenv("PUBMED_API_KEY", "your_pubmed_api_key_here")  # Optional, fallback to default value

# Semantic Scholar API configuration
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "your_semantic_scholar_api_key_here")
SEMANTIC_SCHOLAR_BASE_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
