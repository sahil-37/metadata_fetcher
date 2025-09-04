"""
Article Fetcher: A tool for fetching and processing academic articles from multiple sources
"""

__version__ = "1.0.0"
__author__ = "Your Name"
__email__ = "your.email@example.com"

# Core modules
from . import fetchers
from . import processors
from . import utils
from . import api

# Key functions for easy access
from .core.utils import save_data, get_logger, rate_limit

__all__ = [
    "fetchers",
    "processors", 
    "utils",
    "api",
    "save_data",
    "get_logger", 
    "rate_limit",
]