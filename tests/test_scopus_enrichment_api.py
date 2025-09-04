#!/usr/bin/env python3
"""Test Scopus enrichment through the API"""

import requests
import json
import time

def test_scopus_enrichment_api():
    """Test Scopus enrichment through the full API"""
    
    base_url = "http://localhost:8000/api/v1"
    
    # Test with small sample to see enrichment quickly
    test_request = {
        "queries": ["insulin"],
        "sources": ["scopus"],  
        "start_date": "2024",
        "end_date": "2024", 
        "intelligent_query": True  
    }
    
    print("🧪 TESTING SCOPUS ENRICHMENT THROUGH API")
    print("="*60)
    print(f"Request data: {json.dumps(test_request, indent=2)}")
    
    try:
        # Submit fetch request
        response = requests.post(f"{base_url}/fetch", json=test_request)
        
        if response.status_code == 200:
            result = response.json()
            task_id = result['task_id']
            print(f"✅ Task started successfully: {task_id}")
            
            # Monitor progress - look for enrichment messages
            for i in range(20):
                time.sleep(3)
                
                status_response = requests.get(f"{base_url}/fetch/status/{task_id}")
                if status_response.status_code == 200:
                    status = status_response.json()
                    
                    print(f"\n📊 Status Update {i+1}:")
                    print(f"  Status: {status['status']}")
                    print(f"  Progress: {status['progress']}")
                    print(f"  Articles: {status['total_articles']}")
                    
                    # Look for enrichment logs
                    if status['logs']:
                        enrichment_logs = [log for log in status['logs'] if 'enriched' in log.lower() or 'pubmed' in log.lower()]
                        if enrichment_logs:
                            print(f"  🧬 Enrichment activity:")
                            for log in enrichment_logs[-2:]:  # Last 2 enrichment logs
                                print(f"    {log}")
                    
                    if status['status'] in ['completed', 'failed']:
                        break
            
            if status['status'] == 'completed':
                print(f"\n✅ Scopus enrichment test completed!")
                print(f"Total articles: {status['total_articles']}")
                
                # Check the saved file to see enrichment results
                print(f"\n📁 Check data/raw/scopus_articles.csv for enriched results")
            else:
                print(f"\n❌ Task failed or still running")
                
        else:
            print(f"❌ Error starting fetch: {response.status_code}")
            print(f"Response: {response.text}")
            
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    test_scopus_enrichment_api()