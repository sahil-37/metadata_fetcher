#!/usr/bin/env python3
"""
Convert deduplicated JSON output to CSV format
"""

import json
import pandas as pd
import os
from datetime import datetime
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def convert_json_to_csv(json_file_path, output_dir="data/processed"):
    """
    Convert deduplicated JSON file to CSV format
    
    Args:
        json_file_path: Path to the JSON file from deduplication
        output_dir: Directory to save CSV output
    """
    logger.info(f"Converting {json_file_path} to CSV format...")
    
    # Load the JSON data
    with open(json_file_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Extract the unique articles from the JSON structure
    unique_articles = data.get('unique_articles', [])
    
    if not unique_articles:
        logger.error("No unique articles found in the JSON file")
        return None
    
    logger.info(f"Found {len(unique_articles)} unique articles to convert")
    
    # Convert to DataFrame
    df = pd.DataFrame(unique_articles)
    
    # Clean up complex fields that might not display well in CSV
    def clean_field(value):
        """Clean complex fields for CSV display"""
        if isinstance(value, list):
            if all(isinstance(item, str) for item in value):
                return '; '.join(value)  # Join string lists
            else:
                return str(value)  # Convert complex lists to string
        elif isinstance(value, dict):
            return str(value)  # Convert dicts to string
        elif pd.isna(value) or value is None:
            return ''
        else:
            return value
    
    # Apply cleaning to all columns
    for col in df.columns:
        df[col] = df[col].apply(clean_field)
    
    # Reorder columns to put most important ones first
    important_cols = [
        'title', 'authors', 'abstract', 'journal', 'publication_year', 
        'doi', 'pmid', 'citations', 'open_access', 'source', 'links',
        'is_merged', 'merged_count', 'merge_type', 'original_sources'
    ]
    
    # Get columns that exist in the dataframe
    existing_cols = [col for col in important_cols if col in df.columns]
    remaining_cols = [col for col in df.columns if col not in existing_cols]
    
    # Reorder columns
    df = df[existing_cols + remaining_cols]
    
    # Create output filename
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_filename = f"deduplicated_articles_{timestamp}.csv"
    output_path = os.path.join(output_dir, output_filename)
    
    # Save to CSV
    df.to_csv(output_path, index=False, encoding='utf-8')
    
    logger.info(f"✅ CSV conversion complete!")
    logger.info(f"📁 Saved to: {output_path}")
    logger.info(f"📊 Articles: {len(df)}")
    logger.info(f"📋 Columns: {len(df.columns)}")
    
    # Print summary statistics from metadata
    metadata = data.get('metadata', {})
    summary = data.get('deduplication_summary', {})
    stage_breakdown = data.get('stage_breakdown', {})
    
    print(f"\n📊 Deduplication Summary:")
    print(f"   Original articles: {summary.get('original_count', 'N/A'):,}")
    print(f"   Unique articles: {summary.get('unique_count', 'N/A'):,}")
    print(f"   Duplicates removed: {summary.get('duplicates_removed', 'N/A'):,}")
    print(f"   Deduplication rate: {summary.get('deduplication_rate', 'N/A')}%")
    
    print(f"\n🔧 Stage Breakdown:")
    print(f"   Stage 1 (Exact matches): {stage_breakdown.get('stage1_exact_matches', 'N/A'):,}")
    print(f"   Stage 2 (Semantic matches): {stage_breakdown.get('stage2_semantic_matches', 'N/A'):,}")
    print(f"   Conflicts flagged: {stage_breakdown.get('conflicts_flagged', 'N/A'):,}")
    print(f"   Fields enriched: {stage_breakdown.get('fields_enriched', 'N/A'):,}")
    
    print(f"\n⏱️  Processing time: {metadata.get('processing_time_seconds', 'N/A')} seconds")
    
    return output_path

def find_latest_json_file(data_dir="data/processed"):
    """Find the most recent deduplicated JSON file"""
    json_files = [f for f in os.listdir(data_dir) if f.startswith('deduplicated_articles_') and f.endswith('.json')]
    
    if not json_files:
        return None
    
    # Sort by modification time (newest first)
    json_files.sort(key=lambda x: os.path.getmtime(os.path.join(data_dir, x)), reverse=True)
    return os.path.join(data_dir, json_files[0])

def main():
    """Main entry point for the CSV conversion script"""
    # Find the latest deduplicated JSON file
    latest_json = find_latest_json_file()
    
    if latest_json:
        logger.info(f"Found latest deduplicated file: {latest_json}")
        csv_output = convert_json_to_csv(latest_json)
        
        if csv_output:
            print(f"\n✅ Conversion successful!")
            print(f"CSV file saved to: {csv_output}")
        else:
            print(f"\n❌ Conversion failed!")
    else:
        logger.error("No deduplicated JSON files found in data/processed/")
        print("❌ No deduplicated JSON files found. Please run the deduplication process first.")

if __name__ == "__main__":
    main()