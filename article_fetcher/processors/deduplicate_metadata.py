"""
Advanced Article Deduplicator with Two-Stage Pipeline
Handles cross-source deduplication for protein literature using:
- Stage 1: Exact DOI/PMID matching with field enrichment
- Stage 2: Semantic clustering with PubMedBERT embeddings
"""

import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Set, Optional
from collections import defaultdict
import logging
import re
import os
import json
import hashlib
import uuid
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import multiprocessing

# For text similarity and clustering
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.cluster import AgglomerativeClustering

logger = logging.getLogger(__name__)

class ArticleDeduplicator:
    """
    Advanced Two-Stage Deduplication Pipeline:
    Stage 1: Exact DOI/PMID matching with field enrichment
    Stage 2: Semantic clustering with PubMedBERT embeddings
    """
    
    def __init__(self, use_parallel: bool = True):
        # Initialize PubMedBERT model (lazy loading)
        self._embedding_model = None
        self.use_parallel = use_parallel
        self.n_workers = min(4, multiprocessing.cpu_count())
        
        # Stage 2: Semantic clustering parameters
        self.title_similarity_threshold = 0.92  # 92% title similarity required
        self.author_jaccard_threshold = 0.5     # 50% author overlap required
        self.clustering_distance_threshold = 0.08  # Distance threshold (1 - 0.92 = 0.08)
        self.linkage = 'average'
        
        # Merge tracking
        self.merge_stats = {
            'stage1_exact_matches': 0,
            'stage2_semantic_matches': 0,
            'conflicts_flagged': 0,
            'fields_enriched': 0,
            'processing_time': 0
        }
    
    @property
    def embedding_model(self):
        """Lazy load PubMedBERT model for biomedical text"""
        if self._embedding_model is None:
            logger.info("Loading PubMedBERT model for biomedical text...")
            try:
                # Try PubMedBERT first (best for biomedical)
                self._embedding_model = SentenceTransformer('microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext')
            except Exception as e:
                logger.warning(f"Failed to load PubMedBERT, falling back to BioBERT: {e}")
                try:
                    # Fallback to BioBERT
                    self._embedding_model = SentenceTransformer('dmis-lab/biobert-base-cased-v1.1')
                except Exception as e2:
                    logger.warning(f"Failed to load BioBERT, using general model: {e2}")
                    # Final fallback to general model
                    self._embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
        return self._embedding_model
    
    def deduplicate_articles(self, articles: List[Dict]) -> List[Dict]:
        """
        Main Two-Stage Deduplication Pipeline:
        Stage 1: Exact DOI/PMID matching with field enrichment
        Stage 2: Semantic clustering with PubMedBERT embeddings
        
        Args:
            articles: List of article dictionaries from all sources
            
        Returns:
            List of unique articles with comprehensive merge info
        """
        if not articles:
            return []
        
        start_time = datetime.now()
        logger.info(f"🚀 Starting Two-Stage Deduplication Pipeline for {len(articles)} articles")
        
        # Convert to DataFrame and standardize fields
        df = pd.DataFrame(articles)
        df = self._standardize_fields(df)
        
        # Stage 1: Exact DOI/PMID Matching
        logger.info("🧩 Stage 1: Exact DOI/PMID matching with field enrichment...")
        stage1_results, remaining_articles = self._stage1_exact_matching(df)
        
        # Stage 2: Semantic Clustering on remaining articles
        logger.info("🧠 Stage 2: Semantic clustering with PubMedBERT...")
        stage2_results, conflicts = self._stage2_semantic_clustering(remaining_articles)
        
        # Combine results
        all_unique_articles = stage1_results + stage2_results
        
        # Add final processing timestamp and statistics
        for article in all_unique_articles:
            article['deduplicated_at'] = datetime.now().isoformat()
        
        # Calculate final statistics
        self.merge_stats['processing_time'] = (datetime.now() - start_time).total_seconds()
        duplicates_removed = len(articles) - len(all_unique_articles)
        
        logger.info(f"✅ Two-Stage Deduplication Complete!")
        logger.info(f"📊 Results: {len(articles)} → {len(all_unique_articles)} articles ({duplicates_removed} duplicates removed)")
        logger.info(f"🧩 Stage 1 (Exact): {self.merge_stats['stage1_exact_matches']} matches")
        logger.info(f"🧠 Stage 2 (Semantic): {self.merge_stats['stage2_semantic_matches']} matches")
        logger.info(f"⚠️ Conflicts flagged: {self.merge_stats['conflicts_flagged']}")
        logger.info(f"🔧 Fields enriched: {self.merge_stats['fields_enriched']}")
        logger.info(f"⏱️ Processing time: {self.merge_stats['processing_time']:.2f} seconds")
        
        return all_unique_articles
    
    def _stage1_exact_matching(self, df: pd.DataFrame) -> Tuple[List[Dict], pd.DataFrame]:
        """
        Stage 1: Exact DOI/PMID matching with intelligent field enrichment
        Fixed to handle cross-matches between DOI and PMID (null-safe)
        
        Returns:
            Tuple[merged_articles, remaining_unmatched_df]
        """
        merged_articles = []
        processed_indices = set()
        
        # Build comprehensive mapping of all identifiers to articles
        # Only add non-null, non-empty identifiers to prevent null grouping
        identifier_to_articles = defaultdict(set)
        
        for idx, row in df.iterrows():
            doi_clean = row.get('doi_clean', '').strip()
            pmid_clean = row.get('pmid_clean', '').strip()
            
            # Add article to all applicable identifier groups (NULL-SAFE)
            if doi_clean and doi_clean != '' and doi_clean.lower() not in ['n/a', 'nan', 'null', 'none']:
                identifier_to_articles[f"doi:{doi_clean}"].add(idx)
            if pmid_clean and pmid_clean != '' and pmid_clean.lower() not in ['n/a', 'nan', 'null', 'none']:
                identifier_to_articles[f"pmid:{pmid_clean}"].add(idx)
        
        # Find connected components (transitive closure)
        # Articles are connected if they share any identifier
        article_to_group = {}
        group_counter = 0
        
        for identifier, article_indices in identifier_to_articles.items():
            # Check if any articles in this identifier group are already assigned
            existing_groups = set()
            for idx in article_indices:
                if idx in article_to_group:
                    existing_groups.add(article_to_group[idx])
            
            if not existing_groups:
                # Create new group
                group_id = group_counter
                group_counter += 1
                for idx in article_indices:
                    article_to_group[idx] = group_id
            elif len(existing_groups) == 1:
                # Add to existing group
                group_id = list(existing_groups)[0]
                for idx in article_indices:
                    article_to_group[idx] = group_id
            else:
                # Merge multiple groups - assign all to the smallest group ID
                target_group = min(existing_groups)
                for idx in article_indices:
                    article_to_group[idx] = target_group
                # Update all articles in merged groups
                for idx, group in list(article_to_group.items()):
                    if group in existing_groups and group != target_group:
                        article_to_group[idx] = target_group
        
        # Group articles by their final group assignments
        groups = defaultdict(list)
        for idx, group_id in article_to_group.items():
            groups[group_id].append(idx)
        
        logger.info(f"Found {len(groups)} connected groups from DOI/PMID matching")
        
        # Process each group
        for group_id, indices in groups.items():
            if len(indices) > 1:
                # Multiple articles - merge them
                # Determine primary identifier for logging
                sample_row = df.iloc[indices[0]]
                primary_id = sample_row.get('doi_clean', sample_row.get('pmid_clean', f'group_{group_id}'))
                identifier_type = 'doi' if sample_row.get('doi_clean') and sample_row.get('doi_clean').strip() else 'pmid'
                
                logger.info(f"Merging {len(indices)} articles with {identifier_type}: {primary_id}")
                merged_article = self._merge_exact_group(df, indices, identifier_type, primary_id)
                merged_articles.append(merged_article)
                processed_indices.update(indices)
                self.merge_stats['stage1_exact_matches'] += len(indices) - 1
            else:
                # Single article - keep as unique
                article = df.iloc[indices[0]].to_dict()
                article.update(self._generate_tracking_info(1, 'stage1_single', indices))
                merged_articles.append(article)
                processed_indices.update(indices)
        
        # Handle articles with no valid identifiers
        remaining_indices = [idx for idx in df.index if idx not in processed_indices]
        for idx in remaining_indices.copy():
            row = df.iloc[idx]
            doi_clean = row.get('doi_clean', '').strip()
            pmid_clean = row.get('pmid_clean', '').strip()
            
            # If article has no valid identifiers, add as single
            if (not doi_clean or doi_clean == '' or doi_clean.lower() in ['n/a', 'nan', 'null', 'none']) and \
               (not pmid_clean or pmid_clean == '' or pmid_clean.lower() in ['n/a', 'nan', 'null', 'none']):
                article = row.to_dict()
                article.update(self._generate_tracking_info(1, 'stage1_no_id', [idx]))
                merged_articles.append(article)
                remaining_indices.remove(idx)
        
        # Remaining articles for Stage 2 (shouldn't be any after this fix)
        remaining_df = df.loc[remaining_indices].copy() if remaining_indices else pd.DataFrame()
        
        logger.info(f"Stage 1 complete: {len(merged_articles)} unique articles, {len(remaining_df)} remaining for Stage 2")
        return merged_articles, remaining_df
    
    def _merge_exact_group(self, df: pd.DataFrame, indices: List[int], match_type: str, match_value: str) -> Dict:
        """
        Merge articles that have exact DOI or PMID matches with intelligent field enrichment
        """
        articles = [df.iloc[idx] for idx in indices]
        
        # Select the most complete record as master
        master_article = self._select_most_complete_record(articles)
        merged_article = master_article.to_dict()
        
        # Enrich fields from other duplicates
        enriched_fields = []
        for field in ['title', 'authors', 'abstract', 'journal', 'year', 'doi', 'pmid', 'citations']:
            if self._is_field_missing(merged_article.get(field)):
                # Find best value from other articles
                best_value = self._find_best_field_value(articles, field)
                if best_value and not self._is_field_missing(best_value):
                    merged_article[field] = best_value
                    enriched_fields.append(field)
                    self.merge_stats['fields_enriched'] += 1
        
        # Generate UUID based on content
        merged_article['content_uuid'] = self._generate_content_uuid(merged_article)
        
        # Add comprehensive tracking information
        tracking_info = self._generate_tracking_info(len(indices), f'stage1_{match_type}', indices)
        tracking_info.update({
            'match_type': match_type,
            'match_value': match_value,
            'enriched_fields': enriched_fields,
            'original_sources': list(set([article.get('source', 'unknown') for article in articles])),
            'all_dois': list(set([str(article.get('doi', '')) for article in articles if not self._is_field_missing(article.get('doi'))])),
            'all_pmids': list(set([str(article.get('pmid', '')) for article in articles if not self._is_field_missing(article.get('pmid'))]))
        })
        
        merged_article.update(tracking_info)
        return merged_article
    
    def _stage2_semantic_clustering(self, df: pd.DataFrame) -> Tuple[List[Dict], List[Dict]]:
        """
        Stage 2: Semantic clustering with PubMedBERT embeddings and high-precision thresholds
        
        Returns:
            Tuple[merged_articles, conflict_articles]
        """
        if len(df) == 0:
            return [], []
        
        # Filter articles with valid titles and authors for comparison
        valid_articles = df[
            (df['title_clean'].str.len() > 0) & 
            (df['authors_clean'].apply(lambda x: len(x) > 0 if isinstance(x, set) else False))
        ].copy()
        
        if len(valid_articles) < 2:
            # Return remaining articles as unique
            unique_articles = []
            for idx, row in df.iterrows():
                article = row.to_dict()
                article.update(self._generate_tracking_info(1, 'stage2_single', [idx]))
                unique_articles.append(article)
            return unique_articles, []
        
        logger.info(f"Stage 2: Processing {len(valid_articles)} articles with valid titles/authors")
        
        # Compute high-precision similarity matrix
        similarity_matrix = self._compute_semantic_similarity_matrix(valid_articles)
        
        # Apply strict clustering with high thresholds
        distance_matrix = 1.0 - similarity_matrix
        clustering = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=self.clustering_distance_threshold,  # 0.08 = 92% similarity
            linkage=self.linkage,
            metric='precomputed'
        )
        
        cluster_labels = clustering.fit_predict(distance_matrix)
        
        # Process clusters with conflict detection
        merged_articles, conflicts = self._process_semantic_clusters(valid_articles, cluster_labels)
        
        # Add remaining invalid articles as unique
        invalid_indices = set(df.index) - set(valid_articles.index)
        for idx in invalid_indices:
            article = df.loc[idx].to_dict()
            article.update(self._generate_tracking_info(1, 'stage2_invalid', [idx]))
            merged_articles.append(article)
        
        logger.info(f"Stage 2 complete: {len(merged_articles)} unique articles, {len(conflicts)} conflicts flagged")
        return merged_articles, conflicts
    
    def _compute_semantic_similarity_matrix(self, df: pd.DataFrame) -> np.ndarray:
        """
        Compute semantic similarity matrix using PubMedBERT embeddings and author overlap
        High-precision approach with strict thresholds
        """
        n = len(df)
        titles = df['title_clean'].tolist()
        authors_list = df['authors_clean'].tolist()
        
        # Batch compute title embeddings for efficiency
        logger.info("Computing PubMedBERT title embeddings...")
        title_embeddings = self.embedding_model.encode(titles, batch_size=32, show_progress_bar=False)
        title_similarities = cosine_similarity(title_embeddings)
        
        # Compute author similarities
        logger.info("Computing author Jaccard similarities...")
        author_similarities = np.zeros((n, n))
        for i in range(n):
            for j in range(i, n):
                jaccard_sim = self._jaccard_similarity(authors_list[i], authors_list[j])
                author_similarities[i, j] = author_similarities[j, i] = jaccard_sim
        
        # Combined similarity with strict thresholds
        combined_similarities = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                if i == j:
                    combined_similarities[i, j] = 1.0
                else:
                    title_sim = title_similarities[i, j]
                    author_sim = author_similarities[i, j]
                    
                    # Apply strict thresholds: both conditions must be met
                    if title_sim >= self.title_similarity_threshold and author_sim >= self.author_jaccard_threshold:
                        # Weight combination for final similarity score
                        combined_similarities[i, j] = 0.7 * title_sim + 0.3 * author_sim
                    else:
                        # Below threshold = no similarity
                        combined_similarities[i, j] = 0.0
        
        return combined_similarities
    
    def _process_semantic_clusters(self, df: pd.DataFrame, cluster_labels: np.ndarray) -> Tuple[List[Dict], List[Dict]]:
        """
        Process semantic clustering results with conflict detection for same titles/different authors
        """
        merged_articles = []
        conflicts = []
        clusters = defaultdict(list)
        
        # Group by cluster
        for idx_pos, cluster_id in enumerate(cluster_labels):
            original_idx = df.index[idx_pos]  # Get original DataFrame index
            clusters[cluster_id].append(original_idx)
        
        for cluster_id, article_indices in clusters.items():
            if len(article_indices) == 1:
                # Single article - no duplicates
                article = df.loc[article_indices[0]].to_dict()
                article.update(self._generate_tracking_info(1, 'stage2_single', article_indices))
                merged_articles.append(article)
            else:
                # Multiple articles - check for conflicts before merging
                articles_in_cluster = [df.loc[idx] for idx in article_indices]
                
                # Conflict detection: same title but significantly different authors
                if self._detect_title_author_conflict(articles_in_cluster):
                    logger.warning(f"Conflict detected in cluster {cluster_id}: same titles, different authors")
                    # Flag for manual review instead of automatic merging
                    for idx in article_indices:
                        article = df.loc[idx].to_dict()
                        conflict_info = self._generate_tracking_info(1, 'stage2_conflict', [idx])
                        conflict_info.update({
                            'conflict_reason': 'same_title_different_authors',
                            'cluster_id': int(cluster_id),
                            'conflicted_with': [int(i) for i in article_indices if i != idx]
                        })
                        article.update(conflict_info)
                        conflicts.append(article)
                    
                    self.merge_stats['conflicts_flagged'] += len(article_indices)
                else:
                    # Safe to merge - high confidence duplicates
                    merged_article = self._merge_semantic_group(df, article_indices, cluster_id)
                    merged_articles.append(merged_article)
                    self.merge_stats['stage2_semantic_matches'] += len(article_indices) - 1
        
        return merged_articles, conflicts
    
    def _detect_title_author_conflict(self, articles: List) -> bool:
        """
        Detect potential conflicts: same/similar titles but significantly different author sets
        """
        if len(articles) < 2:
            return False
        
        titles = [article.get('title_clean', '') for article in articles]
        authors_sets = [article.get('authors_clean', set()) for article in articles]
        
        # Check if titles are very similar (>95%) but authors are very different (<20%)
        for i in range(len(articles)):
            for j in range(i + 1, len(articles)):
                title_sim = self._compute_string_similarity(titles[i], titles[j])
                author_sim = self._jaccard_similarity(authors_sets[i], authors_sets[j])
                
                # Conflict condition: high title similarity but low author overlap
                if title_sim > 0.95 and author_sim < 0.2:
                    return True
        
        return False
    
    def _merge_semantic_group(self, df: pd.DataFrame, indices: List[int], cluster_id: int) -> Dict:
        """
        Merge semantically similar articles with field enrichment
        """
        articles = [df.loc[idx] for idx in indices]
        
        # Select most complete record as master
        master_article = self._select_most_complete_record(articles)
        merged_article = master_article.to_dict()
        
        # Enrich missing fields
        enriched_fields = []
        for field in ['title', 'authors', 'abstract', 'journal', 'year', 'doi', 'pmid', 'citations']:
            if self._is_field_missing(merged_article.get(field)):
                best_value = self._find_best_field_value(articles, field)
                if best_value and not self._is_field_missing(best_value):
                    merged_article[field] = best_value
                    enriched_fields.append(field)
                    self.merge_stats['fields_enriched'] += 1
        
        # Generate content UUID
        merged_article['content_uuid'] = self._generate_content_uuid(merged_article)
        
        # Add tracking information
        tracking_info = self._generate_tracking_info(len(indices), 'stage2_semantic', indices)
        tracking_info.update({
            'semantic_cluster_id': int(cluster_id),
            'enriched_fields': enriched_fields,
            'original_sources': list(set([article.get('source', 'unknown') for article in articles])),
            'all_dois': list(set([str(article.get('doi', '')) for article in articles if not self._is_field_missing(article.get('doi'))])),
            'all_pmids': list(set([str(article.get('pmid', '')) for article in articles if not self._is_field_missing(article.get('pmid'))]))
        })
        
        merged_article.update(tracking_info)
        return merged_article
    
    def _select_most_complete_record(self, articles: List) -> pd.Series:
        """
        Select the most complete record from a group of duplicates
        Prioritizes completeness, recency, and source reliability
        """
        best_article = articles[0]
        best_score = 0
        
        for article in articles:
            score = 0
            
            # Completeness scoring
            if not self._is_field_missing(article.get('doi')):
                score += 5
            if not self._is_field_missing(article.get('pmid')):
                score += 5
            if not self._is_field_missing(article.get('abstract')) and len(str(article.get('abstract'))) > 100:
                score += 4
            if not self._is_field_missing(article.get('authors')):
                score += 3
            if not self._is_field_missing(article.get('journal')):
                score += 2
            if not self._is_field_missing(article.get('year')):
                score += 1
            
            # Citation scoring (capped)
            citations = article.get('citations', 0)
            if isinstance(citations, (int, float)) and citations > 0:
                score += min(citations / 20, 3)  # Up to 3 points for citations
            
            # Recency scoring
            try:
                year = int(article.get('year', 0))
                if year >= 2020:
                    score += 2
                elif year >= 2010:
                    score += 1
            except (ValueError, TypeError):
                pass
            
            # Source reliability scoring
            source_scores = {
                'pubmed': 3,
                'scopus': 2,
                'semantic_scholar': 1
            }
            score += source_scores.get(article.get('source', '').lower(), 0)
            
            if score > best_score:
                best_score = score
                best_article = article
        
        return best_article
    
    def _is_field_missing(self, value) -> bool:
        """Check if a field value is missing or empty"""
        if value is None:
            return True
        if pd.isna(value):
            return True
        if str(value).strip().lower() in ['', 'n/a', 'null', 'none', 'nan']:
            return True
        return False
    
    def _find_best_field_value(self, articles: List, field: str):
        """Find the best non-missing value for a field from a list of articles"""
        values = []
        for article in articles:
            value = article.get(field)
            if not self._is_field_missing(value):
                values.append((value, article))
        
        if not values:
            return None
        
        # For most fields, prefer the longest/most complete value
        if field in ['abstract', 'title']:
            return max(values, key=lambda x: len(str(x[0])))[0]
        elif field == 'citations':
            # Prefer highest citation count
            numeric_values = []
            for val, art in values:
                try:
                    numeric_values.append((int(val), art))
                except (ValueError, TypeError):
                    continue
            if numeric_values:
                return max(numeric_values, key=lambda x: x[0])[0]
            return values[0][0]
        elif field == 'year':
            # Prefer most recent year
            years = []
            for val, art in values:
                try:
                    years.append((int(val), art))
                except (ValueError, TypeError):
                    continue
            if years:
                return max(years, key=lambda x: x[0])[0]
            return values[0][0]
        else:
            # For other fields, just return the first valid value
            return values[0][0]
    
    def _generate_content_uuid(self, article: Dict) -> str:
        """Generate UUID based on article content for deduplication tracking"""
        content_string = f"{article.get('title', '')}{article.get('authors', '')}{article.get('abstract', '')}"
        content_hash = hashlib.md5(content_string.encode('utf-8')).hexdigest()
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, content_hash))
    
    def _generate_tracking_info(self, merged_count: int, merge_type: str, original_indices: List[int]) -> Dict:
        """Generate comprehensive tracking information for merged articles"""
        return {
            'is_merged': merged_count > 1,
            'merged_count': merged_count,
            'merge_type': merge_type,
            'original_indices': [int(idx) for idx in original_indices],
            'fetched_at': datetime.now().isoformat(),
            'merge_timestamp': datetime.now().isoformat()
        }
    
    def _compute_string_similarity(self, str1: str, str2: str) -> float:
        """Compute character-level similarity between two strings"""
        if not str1 and not str2:
            return 1.0
        if not str1 or not str2:
            return 0.0
        
        # Simple character overlap similarity
        set1 = set(str1.lower())
        set2 = set(str2.lower())
        
        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        
        return intersection / union if union > 0 else 0.0
    
    def _jaccard_similarity(self, set1: set, set2: set) -> float:
        """Compute Jaccard similarity between two sets"""
        if not set1 and not set2:
            return 1.0
        if not set1 or not set2:
            return 0.0
        
        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        
        return intersection / union if union > 0 else 0.0
    
    def _standardize_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Standardize fields for comparison"""
        df = df.copy()
        
        # Ensure required columns exist with default values
        required_columns = ['title', 'authors', 'abstract', 'doi', 'pmid']
        for col in required_columns:
            if col not in df.columns:
                df[col] = ''
        
        # Standardize titles
        df['title_clean'] = df['title'].apply(self._clean_text)
        
        # Standardize authors
        df['authors_clean'] = df['authors'].apply(self._clean_authors)
        
        # Standardize abstracts
        df['abstract_clean'] = df['abstract'].apply(self._clean_text)
        
        # Clean DOIs and PMIDs
        df['doi_clean'] = df['doi'].apply(self._clean_identifier)
        df['pmid_clean'] = df['pmid'].apply(self._clean_identifier)
        
        return df
    
    def _clean_text(self, text) -> str:
        """Clean and normalize text for comparison"""
        if pd.isna(text) or text == '' or text == 'N/A':
            return ''
        
        text = str(text).lower()
        # Remove extra whitespace and punctuation
        text = re.sub(r'[^\w\s]', ' ', text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    def _clean_authors(self, authors) -> set:
        """Clean and normalize author names"""
        if pd.isna(authors) or authors == '' or authors == 'N/A':
            return set()
        
        # Split by common separators
        author_list = re.split(r'[;,]', str(authors))
        cleaned_authors = set()
        
        for author in author_list:
            author = author.strip().lower()
            # Remove titles and extra spaces
            author = re.sub(r'\b(dr|prof|md|phd)\b', '', author)
            author = re.sub(r'\s+', ' ', author).strip()
            if author:
                cleaned_authors.add(author)
        
        return cleaned_authors
    
    def _clean_identifier(self, identifier) -> str:
        """Clean DOI or PMID"""
        if pd.isna(identifier) or identifier == '' or identifier == 'N/A':
            return ''
        
        identifier = str(identifier).strip().lower()
        # Remove common prefixes
        identifier = re.sub(r'^(doi:|pmid:)', '', identifier)
        return identifier
    

def run_deduplication_on_files(input_dir: str = "data/raw", output_dir: str = "data/processed") -> str:
    """
    Run deduplication on CSV files in input directory and save to output directory
    
    Args:
        input_dir: Directory containing raw CSV files
        output_dir: Directory to save deduplicated results
        
    Returns:
        Path to saved deduplicated file
    """
    logger.info(f"Starting deduplication process...")
    
    # Create output directory if it doesn't exist
    os.makedirs(output_dir, exist_ok=True)
    
    # Load articles from all CSV files in input directory
    all_articles = []
    
    csv_files = [
        'scopus_articles.csv',
        'pubmed_articles.csv', 
        'semantic_scholar_articles.csv'
    ]
    
    for filename in csv_files:
        filepath = os.path.join(input_dir, filename)
        if os.path.exists(filepath):
            logger.info(f"Loading articles from {filepath}")
            try:
                df = pd.read_csv(filepath)
                articles = df.to_dict('records')
                logger.info(f"Loaded {len(articles)} articles from {filename}")
                all_articles.extend(articles)
            except Exception as e:
                logger.error(f"Error loading {filepath}: {e}")
        else:
            logger.warning(f"File not found: {filepath}")
    
    if not all_articles:
        logger.warning("No articles found to deduplicate")
        return None
    
    logger.info(f"Total articles loaded: {len(all_articles)}")
    
    # Run deduplication
    deduplicator = ArticleDeduplicator()
    unique_articles = deduplicator.deduplicate_articles(all_articles)
    
    # Create output filename with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_filename = f"deduplicated_articles_{timestamp}.json"
    output_path = os.path.join(output_dir, output_filename)
    
    # Prepare comprehensive results
    results = {
        "metadata": {
            "timestamp": timestamp,
            "deduplication_method": "two_stage_pipeline",
            "processing_time_seconds": deduplicator.merge_stats.get('processing_time', 0),
            "model_used": "PubMedBERT (biomedical)",
            "title_similarity_threshold": deduplicator.title_similarity_threshold,
            "author_jaccard_threshold": deduplicator.author_jaccard_threshold
        },
        "deduplication_summary": {
            "original_count": len(all_articles),
            "unique_count": len(unique_articles),
            "duplicates_removed": len(all_articles) - len(unique_articles),
            "deduplication_rate": round((len(all_articles) - len(unique_articles)) / len(all_articles) * 100, 2)
        },
        "stage_breakdown": {
            "stage1_exact_matches": deduplicator.merge_stats.get('stage1_exact_matches', 0),
            "stage2_semantic_matches": deduplicator.merge_stats.get('stage2_semantic_matches', 0),
            "conflicts_flagged": deduplicator.merge_stats.get('conflicts_flagged', 0),
            "fields_enriched": deduplicator.merge_stats.get('fields_enriched', 0)
        },
        "source_breakdown": {
            "original": {
                "scopus": len([a for a in all_articles if a.get('source') == 'scopus']),
                "pubmed": len([a for a in all_articles if a.get('source') == 'pubmed']),
                "semantic_scholar": len([a for a in all_articles if a.get('source') == 'semantic_scholar'])
            },
            "unique": {
                "stage1_merged": len([a for a in unique_articles if a.get('merge_type', '').startswith('stage1') and a.get('is_merged', False)]),
                "stage2_merged": len([a for a in unique_articles if a.get('merge_type', '').startswith('stage2') and a.get('is_merged', False)]),
                "single_source": len([a for a in unique_articles if not a.get('is_merged', False)])
            }
        },
        "merge_statistics": {
            "avg_merge_size": round(
                sum([a.get('merged_count', 1) for a in unique_articles if a.get('is_merged', False)]) / 
                max(1, len([a for a in unique_articles if a.get('is_merged', False)])), 2
            ),
            "largest_merge": max([a.get('merged_count', 1) for a in unique_articles], default=1),
            "total_enriched_fields": deduplicator.merge_stats.get('fields_enriched', 0)
        },
        "unique_articles": unique_articles
    }
    
    # Save main results
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    # Also generate CSV file automatically
    csv_filename = f"deduplicated_articles_{timestamp}.csv"
    csv_path = os.path.join(output_dir, csv_filename)
    
    # Convert unique articles to DataFrame for CSV export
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
    
    # Save to CSV
    df.to_csv(csv_path, index=False, encoding='utf-8')
    
    logger.info(f"✅ CSV export complete! Saved to: {csv_path}")
    logger.info(f"📊 CSV contains {len(df)} articles with {len(df.columns)} columns")
    
    # Also save conflicts separately if any
    conflicts = [a for a in unique_articles if a.get('merge_type') == 'stage2_conflict']
    if conflicts:
        conflict_filename = f"conflicts_{timestamp}.json"
        conflict_path = os.path.join(output_dir, conflict_filename)
        with open(conflict_path, 'w', encoding='utf-8') as f:
            json.dump({
                "timestamp": timestamp,
                "conflict_count": len(conflicts),
                "conflicted_articles": conflicts
            }, f, indent=2, ensure_ascii=False, default=str)
        logger.warning(f"⚠️ {len(conflicts)} conflicts saved to: {conflict_path}")
    
    logger.info(f"✅ Two-Stage Deduplication complete! Results saved to: {output_path}")
    logger.info(f"📊 Summary: {len(all_articles)} → {len(unique_articles)} articles ({len(all_articles) - len(unique_articles)} duplicates removed)")
    logger.info(f"🧩 Stage 1 (Exact): {deduplicator.merge_stats['stage1_exact_matches']} matches")
    logger.info(f"🧠 Stage 2 (Semantic): {deduplicator.merge_stats['stage2_semantic_matches']} matches")
    logger.info(f"⚠️ Conflicts: {deduplicator.merge_stats['conflicts_flagged']} flagged")
    logger.info(f"🔧 Fields: {deduplicator.merge_stats['fields_enriched']} enriched")
    
    # Return both file paths
    return {
        "json_file": output_path,
        "csv_file": csv_path,
        "summary": {
            "original_count": len(all_articles),
            "unique_count": len(unique_articles),
            "duplicates_removed": len(all_articles) - len(unique_articles)
        }
    }

# Example usage and testing
if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    
    # Test with sample articles
    test_articles = [
        {
            'title': 'Insulin Function in Diabetes',
            'authors': 'John Smith; Jane Doe',
            'abstract': 'This paper studies insulin function in diabetes patients...',
            'doi': '10.1234/example1',
            'pmid': '12345',
            'source': 'pubmed'
        },
        {
            'title': 'Insulin Function in Diabetes',  # Exact duplicate
            'authors': 'J. Smith; J. Doe',  # Slight variation
            'abstract': 'This paper studies insulin function...',  # Truncated
            'doi': '10.1234/example1',  # Same DOI
            'pmid': '',
            'source': 'scopus'
        }
    ]
    
    # Test with sample data
    deduplicator = ArticleDeduplicator()
    unique_articles = deduplicator.deduplicate_articles(test_articles)
    
    print(f"Original: {len(test_articles)}, Unique: {len(unique_articles)}")
    print(f"Duplicate detected: {len(test_articles) != len(unique_articles)}")
    
    if unique_articles:
        merged_article = unique_articles[0]
        print(f"Merge type: {merged_article.get('merge_type', 'unknown')}")
        print(f"Merged sources: {merged_article.get('original_sources', [])}")
        print(f"Fields enriched: {merged_article.get('enriched_fields', [])}")
        print(f"Content UUID: {merged_article.get('content_uuid', 'N/A')}")
    
    # Display performance statistics
    print(f"\n📊 Performance Stats:")
    print(f"🧩 Stage 1 matches: {deduplicator.merge_stats['stage1_exact_matches']}")
    print(f"🧠 Stage 2 matches: {deduplicator.merge_stats['stage2_semantic_matches']}")
    print(f"⚠️ Conflicts flagged: {deduplicator.merge_stats['conflicts_flagged']}")
    print(f"🔧 Fields enriched: {deduplicator.merge_stats['fields_enriched']}")
    print(f"⏱️ Processing time: {deduplicator.merge_stats['processing_time']:.3f}s")
    
    # Run deduplication on actual files if they exist
    output_file = run_deduplication_on_files()
    if output_file:
        print(f"\n✅ Two-Stage Deduplication completed and saved to: {output_file}")
    else:
        print("\nNo files found to deduplicate")