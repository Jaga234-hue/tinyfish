"""Quick debug script - test /analyze and print full error"""
import requests
import json

try:
    r = requests.post(
        "http://127.0.0.1:8000/analyze",
        json={"product_name": "tesla", "platforms": ["Google"]},
        timeout=10,
    )
    print(f"Status: {r.status_code}")
    print(f"Body: {r.text}")
except Exception as e:
    print(f"Connection error: {e}")
