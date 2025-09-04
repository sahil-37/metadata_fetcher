"""
Entry point for running article_fetcher as a module
Usage: python -m article_fetcher [args]
"""

import sys
from article_fetcher.cli.main import main

if __name__ == "__main__":
    sys.exit(main())