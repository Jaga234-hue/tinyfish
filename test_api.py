import requests
import json
import time

BASE_URL = "http://localhost:8001"

def test_health():
    print(f"📡 Testing health check at {BASE_URL}/...")
    try:
        response = requests.get(BASE_URL)
        print(f"🏁 Status Code: {response.status_code}")
        print(f"📄 Response: {response.json()}")
        return response.status_code == 200
    except Exception as e:
        print(f"❌ Health check failed: {e}")
        return False

def test_search():
    payload = {
        "url": "https://jagabandhu.page.gd/?i=1",
        "query": "Find personal info"
    }
    print(f"\n📡 Sending search request to {BASE_URL}/search...")
    try:
        # Long timeout because TinyFish might take time
        response = requests.post(f"{BASE_URL}/search", json=payload, timeout=300)
        print(f"🏁 Status Code: {response.status_code}")
        if response.status_code == 200:
            print("\n✅ Extracted Data:\n")
            print(json.dumps(response.json(), indent=2))
        else:
            print(f"\n❌ Error: {response.text}")
    except Exception as e:
        print(f"\n❌ Exception during search: {e}")

if __name__ == "__main__":
    if test_health():
        test_search()
