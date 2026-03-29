from fish_agents import scrape_twitter
import json

print("Testing Twitter Scraper...")
res = scrape_twitter("tesla")
print("TYPE:", type(res))
try:
    print("CONTENT:", json.dumps(res, indent=2))
except:
    print("CONTENT:", res)
