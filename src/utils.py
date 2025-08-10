import logging
import time
from functools import wraps
import argparse
import os
import pandas as pd
from pymongo import MongoClient
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

def get_logger(name):
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger

def rate_limit(calls=1, period=1):
    def decorator(func):
        last_called = [0.0]
        @wraps(func)
        def wrapper(*args, **kwargs):
            elapsed = time.time() - last_called[0]
            left_to_wait = period - elapsed
            if left_to_wait > 0:
                time.sleep(left_to_wait)
            ret = func(*args, **kwargs)
            last_called[0] = time.time()
            return ret
        return wrapper
    return decorator


def parse_arguments():
    parser = argparse.ArgumentParser(description="Fetch articles from APIs.")
    
    # Arguments for storage mode and filenames
    parser.add_argument("--storage-mode", choices=["csv", "mongodb"], default="csv", help="Storage mode: 'csv' or 'mongodb'")
    parser.add_argument("--scopus-filename", default="scopus_articles.csv", help="CSV filename for saving Scopus articles")
    parser.add_argument("--semantic-filename", default="semantic_scholar_articles.csv", help="CSV filename for saving Semantic Scholar articles")
    parser.add_argument('--pubmed-filename', type=str, default="pubmed_articles.csv", help="Output filename for PubMed articles (if CSV storage mode is used)")

    return parser.parse_args()





def save_data(articles, storage_mode, filename):
    """
    Save the fetched articles to a specified storage mode: CSV or MongoDB.
    Args:
    - articles: List of articles (dictionaries).
    - storage_mode: Storage type ('csv' or 'mongodb').
    - csv_filename: Name of the CSV file for storage (used if storage_mode is 'csv').
    """
    if storage_mode == "csv":
        # Save to CSV
        os.makedirs("data/raw", exist_ok=True)
        file_path = os.path.join("data/raw", filename)
        pd.DataFrame(articles).to_csv(file_path, index=False, na_rep="")
        print(f"✅ Data saved to {file_path}")
    elif storage_mode == "mongodb":
        # Build MongoDB URI from environment variables
        mongo_host = os.getenv("MONGODB_HOST", "localhost")
        mongo_port = os.getenv("MONGODB_PORT", "27017")
        mongo_user = os.getenv("MONGODB_USER")
        mongo_pass = os.getenv("MONGODB_PASS")

        # If credentials are provided, use authentication
        if mongo_user and mongo_pass:
            mongo_uri = f"mongodb://{mongo_user}:{mongo_pass}@{mongo_host}:{mongo_port}"
        else:
            mongo_uri = f"mongodb://{mongo_host}:{mongo_port}"

        # Connect to MongoDB
        client = MongoClient(mongo_uri)
        db = client.get_database("research_papers")

        # Assign collection properly
        collection_name = f"{filename}_articles"  # Collection name based on filename
        collection = db.get_collection(collection_name)  # Get the collection

        # Insert articles
        if articles:
            collection.insert_many(articles)
            print(f"✅ Data saved to MongoDB collection: {collection_name}")
        else:
            print("⚠️ No articles to save.")

