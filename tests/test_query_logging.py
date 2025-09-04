#!/usr/bin/env python3
"""Test the enhanced query logging system"""

import requests
import json
import time

def test_query_logging():
    """Test that all queries are properly logged"""
    
    base_url = "http://localhost:8000/api/v1"
    
    # Test with intelligent query to see all the transformations
    test_request = {
        "queries": ["insulin"],
        "sources": ["pubmed", "scopus"],  # Test both sources  
        "start_date": "2024",
        "end_date": "2024", 
        "intelligent_query": True
    }
    
    print("🧪 TESTING ENHANCED QUERY LOGGING")
    print("="*60)
    print(f"Request: {json.dumps(test_request, indent=2)}")
    
    try:
        # Submit fetch request
        response = requests.post(f"{base_url}/fetch", json=test_request)
        
        if response.status_code == 200:
            result = response.json()
            task_id = result['task_id']
            print(f"✅ Task started: {task_id}")
            
            # Monitor logs for query information
            for i in range(15):
                time.sleep(3)
                
                status_response = requests.get(f"{base_url}/fetch/status/{task_id}")
                if status_response.status_code == 200:
                    status = status_response.json()
                    
                    print(f"\n📊 Status Update {i+1}:")
                    print(f"  Status: {status['status']}")
                    print(f"  Progress: {status['progress']}")
                    
                    # Look for query logs
                    if status['logs']:
                        query_logs = [log for log in status['logs'] 
                                    if any(keyword in log.lower() for keyword in 
                                          ['final', 'query', 'input', 'generated', '🔎', '📝', '📋'])]
                        
                        if query_logs:
                            print(f"  🔍 Query Information:")
                            for log in query_logs[-5:]:  # Last 5 query logs
                                print(f"    {log}")
                    
                    if status['status'] in ['completed', 'failed']:
                        break
            
            print(f"\n✅ Query logging test completed!")
                
        else:
            print(f"❌ Error: {response.status_code}")
            print(f"Response: {response.text}")
            
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    test_query_logging()