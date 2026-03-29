import os
import json
import concurrent.futures
from tinyfish import TinyFish
from dotenv import load_dotenv
from typing import List, Dict, Any

load_dotenv()

# Initialize TinyFish clients with multiple API keys
API_KEYS = [
    os.getenv("TINYFISH_API_KEY_1"),
    os.getenv("TINYFISH_API_KEY_2"),
    os.getenv("TINYFISH_API_KEY_3"),
    os.getenv("TINYFISH_API_KEY_4")
]

# Filter out None keys
API_KEYS = [k for k in API_KEYS if k]

# Create a pool of clients
clients = [TinyFish(api_key=k) for k in API_KEYS]

def get_client(index: int) -> TinyFish:
    """Returns a client based on index (modulo available keys)."""
    return clients[index % len(clients)]

def scrape_platform_data(client: TinyFish, url: str, goal: str):
    """
    General wrapper for TinyFish agent execution.
    """
    try:
        # Don't force to search much more - limit time/effort
        response = client.agent.run(
            url=url,
            goal=goal
        )

        if response.status == "COMPLETED" and response.result:
            return response.result
        elif response.error:
            return {"error": response.error.message}
        else:
            return {"error": "No structured result returned."}
    except Exception as e:
        return {"error": str(e)}

def scrape_twitter(keyword: str, client_index: int = 0):
    url = f"https://x.com/search?q={keyword}&src=typed_query"
    goal = (
        f"Search for '{keyword}' on Twitter. "
        """Extract top tweets and return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'twitter'), author, post_text, likes, retweets, replies, url, timestamp. 
        Limit to 5 recent top posts. Be quick!"""
    )
    return scrape_platform_data(get_client(client_index), url, goal)

def scrape_youtube_comments(keyword: str, client_index: int = 0):
    url = f"https://www.youtube.com/results?search_query={keyword}"
    goal = (
        f"Search for '{keyword}' on YouTube. Open the top result and read its comments. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'youtube'), author, post_text (comment body), likes, url, timestamp. 
        Limit to 5 recent top comments. Be quick!"""
    )
    return scrape_platform_data(get_client(client_index), url, goal)

def scrape_reddit(keyword: str, client_index: int = 0):
    url = f"https://www.reddit.com/search/?q={keyword}"
    goal = (
        f"Search for '{keyword}' on Reddit. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'reddit'), author, post_text (title + snippet), upvotes, comments, url, timestamp. 
        Limit to 5 top posts. Be quick!"""
    )
    return scrape_platform_data(get_client(client_index), url, goal)

def scrape_google_search(keyword: str, client_index: int = 0):
    url = f"https://www.google.com/search?q={keyword}"
    goal = (
        f"Search for '{keyword}' on Google. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'google'), author (website name), post_text (snippet), url. 
        Limit to 5 top organic search results. Be quick!"""
    )
    return scrape_platform_data(get_client(client_index), url, goal)

def run_parallel_scraping(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Runs scraping tasks in parallel using the available API keys.
    tasks: List of dicts with {'type': 'twitter'|'youtube'|'reddit'|'google', 'keyword': str}
    """
    results = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(API_KEYS)) as executor:
        future_to_task = {}
        for i, task in enumerate(tasks):
            t_type = task['type']
            kw = task['keyword']
            if t_type == 'twitter':
                future = executor.submit(scrape_twitter, kw, i)
            elif t_type == 'youtube':
                future = executor.submit(scrape_youtube_comments, kw, i)
            elif t_type == 'reddit':
                future = executor.submit(scrape_reddit, kw, i)
            elif t_type == 'google':
                future = executor.submit(scrape_google_search, kw, i)
            else:
                continue
            future_to_task[future] = task

        for future in concurrent.futures.as_completed(future_to_task):
            try:
                data = future.result()
                if isinstance(data, list):
                    results.extend(data)
                elif isinstance(data, dict) and "error" not in data:
                    # Handle single dict result if any
                    results.append(data)
            except Exception as exc:
                print(f"Task generated an exception: {exc}")
                
    return results
