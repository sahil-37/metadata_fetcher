#!/usr/bin/env python3
"""
Test Scopus through the API integration
"""

import requests
import json
import time

def test_scopus_api():
    """Test Scopus through the full API"""
    
    base_url = "http://localhost:8000/api/v1"
    
    # Test data - just Scopus with intelligent query
    test_request = {
        "queries": ["insulin"],
        "sources": ["scopus"],  
        "start_date": "2023",
        "end_date": "2024", 
        "intelligent_query": True  
    }
    
    print("🧪 TESTING SCOPUS API INTEGRATION")
    print("="*50)
    print(f"Request data: {json.dumps(test_request, indent=2)}")
    
    try:
        # Submit fetch request
        response = requests.post(f"{base_url}/fetch", json=test_request)
        
        if response.status_code == 200:
            result = response.json()
            task_id = result['task_id']
            print(f"✅ Task started successfully: {task_id}")
            
            # Monitor progress
            for i in range(15):  # Check for 30 seconds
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
                    
                    # Check for errors in logs
                    if status['logs']:
                        error_logs = [log for log in status['logs'] if 'error' in log.lower() or 'failed' in log.lower()]
                        if error_logs:
                            print(f"  ❌ ERRORS FOUND:")
                            for error in error_logs:
                                print(f"    {error}")
                    
                    if status['status'] in ['completed', 'failed']:
                        break
                else:
                    print(f"❌ Error getting status: {status_response.status_code}")
            
            print(f"\n{'='*50}")
            if status['status'] == 'completed':
                print("✅ Scopus API integration test completed successfully!")
            else:
                print("❌ Scopus API integration test failed!")
                
        else:
            print(f"❌ Error starting fetch: {response.status_code}")
            print(f"Response: {response.text}")
            
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    test_scopus_api()