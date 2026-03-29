
import json
from tinyfish import TinyFish

client = TinyFish(api_key="sk-tinyfish-ecY8ysvom9Og-Qo7nNSxHpF5CQxMzL7e")

print("🚀 Starting Biodata Extraction (Synchronous Run)...\n")

response = client.agent.run(
    url="https://x.com/?lang=en-in",
    goal=(
        "search about virat and rcb "
        """return json
            platform
            author
            post_text
            likes
            comments
            url
            timestamp"""
    ),
)

print(f"🏁 Run Status: {response.status}")

if response.status == "COMPLETED" and response.result:
    print("\n✅ Extracted Biodata:\n")
    print(json.dumps(response.result, indent=2))
elif response.error:
    print(f"\n❌ Error: {response.error.message}")
else:
    print("\n⚠️ No structured result returned. Full response object:")
    print(response.model_dump_json(indent=2))
