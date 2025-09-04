#!/usr/bin/env python3
"""
Test the full API integration with intelligent query mode
"""

import requests
import json
import time

def test_api_integration():
    """Test the API with intelligent query mode"""
    
    base_url = "http://localhost:8000/api/v1"
    
    # Test data
    test_request = {
        "queries": ["insulin"],
        "sources": ["pubmed"],  # Just test with PubMed for now
        "start_date": "2023",
        "end_date": "2024", 
        "intelligent_query": True  # Enable intelligent query mode
    }
    
    print("🧪 TESTING FULL API INTEGRATION")
    print("="*50)
    print(f"Request data: {json.dumps(test_request, indent=2)}")
    
    try:
        # Submit fetch request
        response = requests.post(f"{base_url}/fetch", json=test_request)
        
        if response.status_code == 200:
            result = response.json()
            task_id = result['task_id']
            print(f"✅ Task started successfully: {task_id}")
            
            # Monitor progress for a few seconds
            for i in range(10):  # Check for 20 seconds
                time.sleep(2)
                
                status_response = requests.get(f"{base_url}/fetch/status/{task_id}")
                if status_response.status_code == 200:
                    status = status_response.json()
                    
                    print(f"\n📊 Status Update {i+1}:")
                    print(f"  Status: {status['status']}")
                    print(f"  Progress: {status['progress']}")
                    print(f"  Articles: {status['total_articles']}")
                    
                    # Show recent logs
                    if status['logs']:
                        print(f"  Recent logs:")
                        for log in status['logs'][-3:]:  # Last 3 logs
                            print(f"    {log}")
                    
                    if status['status'] in ['completed', 'failed']:
                        break
                else:
                    print(f"❌ Error getting status: {status_response.status_code}")
            
            print(f"\n{'='*50}")
            print("✅ API integration test completed!")
            
        else:
            print(f"❌ Error starting fetch: {response.status_code}")
            print(f"Response: {response.text}")
            
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    test_api_integration()