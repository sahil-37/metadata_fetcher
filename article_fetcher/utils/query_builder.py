"""Query building utilities for different literature databases"""

from typing import List, Optional
from enum import Enum

class DatabaseType(Enum):
    PUBMED = "pubmed"
    SCOPUS = "scopus" 
    SEMANTIC_SCHOLAR = "semantic_scholar"

class QueryBuilder:
    """Build database-specific queries from common search terms"""
    
    
    @staticmethod
    def build_query(
        terms: List[str], 
        organisms: Optional[List[str]] = None,
        processes: Optional[List[str]] = None,
        database: DatabaseType = DatabaseType.PUBMED,
        date_range: Optional[str] = None
    ) -> str:
        """
        Build a database-specific query from search terms
        
        Args:
            terms: Main search terms/keywords
            organisms: Organism-related terms (optional)
            processes: Process-related terms (optional)
            database: Target database
            date_range: Date range filter (optional)
            
        Returns:
            Formatted query string for the specified database
        """
        if database == DatabaseType.PUBMED:
            return QueryBuilder._build_pubmed_query(terms, organisms, processes, date_range)
        elif database == DatabaseType.SCOPUS:
            return QueryBuilder._build_scopus_query(terms, organisms, processes, date_range)
        elif database == DatabaseType.SEMANTIC_SCHOLAR:
            return QueryBuilder._build_semantic_query(terms, organisms, processes, date_range)
        else:
            raise ValueError(f"Unsupported database type: {database}")
    
    @staticmethod
    def _build_pubmed_query(
        terms: List[str],
        organisms: Optional[List[str]] = None,
        processes: Optional[List[str]] = None,
        date_range: Optional[str] = None
    ) -> str:
        """Build PubMed-specific query using MeSH terms and field tags"""
        
        query_parts = []
        
        # Main terms - search in title/abstract
        if terms:
            term_query = " OR ".join([f'"{term}"[Title/Abstract]' if " " in term else f"{term}[Title/Abstract]" 
                                    for term in terms])
            query_parts.append(f"({term_query})")
        
        # Organism terms
        if organisms:
            org_query = " OR ".join([f'"{org}"[Title/Abstract]' for org in organisms])
            query_parts.append(f"({org_query})")
        
        # Process terms
        if processes:
            proc_query = " OR ".join([f"{proc}[Title/Abstract]" for proc in processes])
            query_parts.append(f"({proc_query})")
        
        query = " AND ".join(query_parts)
        
        # Add publication type filters to focus on research articles
        query += ' AND ("journal article"[Publication Type] OR "research article"[Publication Type])'
        
        return query
    
    @staticmethod
    def _build_scopus_query(
        terms: List[str],
        organisms: Optional[List[str]] = None,
        processes: Optional[List[str]] = None,
        date_range: Optional[str] = None
    ) -> str:
        """Build Scopus-specific query using TITLE-ABS-KEY syntax"""
        
        query_parts = []
        
        # Main terms
        if terms:
            term_query = " OR ".join([f'"{term}"' if " " in term else term for term in terms])
            query_parts.append(f"TITLE-ABS-KEY({term_query})")
        
        # Organism terms
        if organisms:
            org_query = " OR ".join([f'"{org}"' for org in organisms])
            query_parts.append(f"TITLE-ABS-KEY({org_query})")
        
        # Process terms
        if processes:
            proc_query = " OR ".join(processes)
            query_parts.append(f"TITLE-ABS-KEY({proc_query})")
        
        query = " AND ".join(query_parts)
        
        # Add document type filter
        query += ' AND (DOCTYPE(ar) OR DOCTYPE(re))'  # Articles and reviews
        
        return query
    
    @staticmethod
    def _build_semantic_query(
        terms: List[str],
        organisms: Optional[List[str]] = None,
        processes: Optional[List[str]] = None,
        date_range: Optional[str] = None
    ) -> str:
        """Build Semantic Scholar query using their search syntax"""
        
        query_parts = []
        
        # Main terms - use quoted phrases for multi-word terms
        if terms:
            formatted_terms = []
            for term in terms:
                if " " in term:
                    formatted_terms.append(f'"{term}"')
                else:
                    formatted_terms.append(term)
            term_query = " | ".join(formatted_terms)
            query_parts.append(f"({term_query})")
        
        # Organism terms
        if organisms:
            org_terms = [f'"{org}"' for org in organisms]
            org_query = " | ".join(org_terms)
            query_parts.append(f"({org_query})")
        
        # Process terms
        if processes:
            proc_query = " | ".join(processes)
            query_parts.append(f"({proc_query})")
        
        # Semantic Scholar uses + for AND, | for OR
        query = " + ".join(query_parts)
        
        return query
    


# Convenience functions
def build_comprehensive_protein_query(
    user_input: str = "",
    database: DatabaseType = DatabaseType.PUBMED
) -> str:
    """
    Build a comprehensive query for protein expression research
    Can work with or without specific protein names since protein engineering terms are included
    
    Args:
        user_input: Optional protein name or keywords (e.g., "insulin", "growth hormone", "EGF,IGF")
        database: Target database
        
    Returns:
        Database-specific comprehensive query string
    """
    
    # Parse multiple proteins if comma-separated
    protein_list = [p.strip() for p in user_input.split(',') if p.strip()] if user_input else []
    
    # Comprehensive terms - organized by category
    organism_terms = ["e. coli", "Escherichia coli", "bacteria*", "fermentation"] 
    process_terms = [
        "protein", "synth*", "express*", "produc*", "yield*", "solub*", "activ*", 
        "clon*", "purif*", "vector", "construct*", "plasmid", "stab*", "codon"
    ]
    engineering_terms = ["recombinant", "heterologous", "protein engineering"]
    
    # Build comprehensive query based on database
    if database == DatabaseType.PUBMED:
        query_parts = []
        
        # Build protein-specific terms for PubMed (OR) - only if proteins provided
        if protein_list:
            if len(protein_list) > 1:
                protein_terms = [f'"{protein}"' for protein in protein_list]
                protein_query = "(" + " OR ".join(protein_terms) + ")"
            else:
                protein_query = f'"{user_input}"'
            query_parts.append(protein_query)
            
        # PubMed format
        organism_query = "(" + " OR ".join(organism_terms) + ")"
        process_query = "(" + " OR ".join(process_terms) + ")"
        engineering_query = "(" + " OR ".join(engineering_terms) + ")"
        
        query_parts.extend([organism_query, process_query, engineering_query])
        
        # Final query: combine all parts with AND
        query = " AND ".join(query_parts)
        return query
        
    elif database == DatabaseType.SCOPUS:
        query_parts = []
        
        # Build protein-specific terms for Scopus (OR) - only if proteins provided
        if protein_list:
            if len(protein_list) > 1:
                protein_terms = [f'"{protein}"' for protein in protein_list]
                protein_query = "(" + " OR ".join(protein_terms) + ")"
            else:
                protein_query = f'"{user_input}"'
            query_parts.append(f'TITLE-ABS-KEY({protein_query})')
            
        # Scopus format with TITLE-ABS-KEY structure
        organism_query = " OR ".join([f'"{org}"' if " " in org else org for org in organism_terms])
        process_query = " OR ".join(process_terms)
        engineering_query = " OR ".join([f'"{term}"' if " " in term else term for term in engineering_terms])
        
        query_parts.extend([
            f'TITLE-ABS-KEY({organism_query})',
            f'TITLE-ABS-KEY({process_query})',
            f'TITLE-ABS-KEY({engineering_query})'
        ])
        
        # Build Scopus query structure
        query = " AND ".join(query_parts)
        return query
        
    elif database == DatabaseType.SEMANTIC_SCHOLAR:
        query_parts = []
        
        # Build protein-specific terms for Semantic Scholar - only if proteins provided
        if protein_list:
            if len(protein_list) > 1:
                protein_terms = [f'"{protein}"' for protein in protein_list]
                protein_query = "(" + "|".join(protein_terms) + ")"  # No spaces around |
            else:
                protein_query = f'"{user_input}"'
            query_parts.append(protein_query)
        
        # Semantic Scholar format - match working syntax exactly
        # 1. Engineering terms (put first like working example)
        eng_terms_formatted = [f'"{term}"' if " " in term else term for term in engineering_terms]
        engineering_query = "(" + "|".join(eng_terms_formatted) + ")"
        query_parts.append(engineering_query)
        
        # 2. Organism terms  
        org_terms_formatted = [f'"{org}"' if " " in org else org for org in organism_terms]
        organism_query = "(" + "|".join(org_terms_formatted) + ")"
        query_parts.append(organism_query)
        
        # 3. Process terms - use shorter wildcards like working example
        # Convert some terms to match working format
        process_terms_semantic = []
        for term in process_terms:
            if term == "express*":
                process_terms_semantic.append("expres*")  # Shorter wildcard
            elif term == "yield*":
                process_terms_semantic.append("yiel*")   # Shorter wildcard
            elif term == "construct*":
                process_terms_semantic.append("construc*")  # Shorter wildcard
            else:
                process_terms_semantic.append(term)
        
        proc_terms_formatted = [f'"{term}"' if " " in term else term for term in process_terms_semantic]
        process_query = "(" + "|".join(proc_terms_formatted) + ")"
        query_parts.append(process_query)
        
        # Join with + and spaces like working example
        query = " + ".join(query_parts)
        return query
    
    return user_input




