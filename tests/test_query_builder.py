#!/usr/bin/env python3
"""
Test script to verify the integrated query builder functionality
"""

from src.utils.query_builder import build_comprehensive_protein_query, DatabaseType

def test_query_builder():
    """Test the query builder with different inputs"""
    
    test_cases = [
        {
            'name': 'Single protein',
            'input': 'insulin',
            'expected_keywords': ['insulin', 'E. coli', 'express', 'produc', 'yield']
        },
        {
            'name': 'Multiple proteins',
            'input': 'insulin, growth hormone',
            'expected_keywords': ['insulin', 'growth hormone', 'E. coli', 'bacteria']
        },
        {
            'name': 'Protein phrase',
            'input': 'therapeutic antibodies',
            'expected_keywords': ['therapeutic antibodies', 'bacteria', 'express', 'cloning']
        }
    ]
    
    print("🧪 TESTING QUERY BUILDER INTEGRATION")
    print("="*60)
    
    for test_case in test_cases:
        print(f"\n📋 Test: {test_case['name']}")
        print(f"Input: '{test_case['input']}'")
        print("-" * 40)
        
        # Test all three database types
        for db_type in [DatabaseType.PUBMED, DatabaseType.SCOPUS, DatabaseType.SEMANTIC_SCHOLAR]:
            try:
                query = build_comprehensive_protein_query(test_case['input'], db_type)
                print(f"\n{db_type.value.upper()}: ")
                print(f"  Query: {query[:150]}{'...' if len(query) > 150 else ''}")
                
                # Verify expected keywords are present
                missing_keywords = []
                for keyword in test_case['expected_keywords']:
                    if keyword.lower() not in query.lower():
                        missing_keywords.append(keyword)
                
                if missing_keywords:
                    print(f"  ⚠️  Missing keywords: {', '.join(missing_keywords)}")
                else:
                    print(f"  ✅ All expected keywords present")
                    
            except Exception as e:
                print(f"  ❌ Error: {e}")
    
    print(f"\n{'='*60}")
    print("✅ Query builder testing completed!")

if __name__ == "__main__":
    test_query_builder()