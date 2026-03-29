import os
import json
from tinyfish import TinyFish
from dotenv import load_dotenv

load_dotenv()

# Initialize TinyFish client
API_KEY = os.getenv("TINYFISH_API_KEY_1")
client = TinyFish(api_key=API_KEY)

def scrape_platform_data(url: str, goal: str):
    """
    General wrapper for TinyFish agent execution.
    """
    try:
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

def scrape_twitter(keyword: str, platform="twitter"):
    url = f"https://x.com/search?q={keyword}&src=typed_query"
    goal = (
        f"Search for '{keyword}' on Twitter. "
        """Extract top tweets and return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'twitter'), author, post_text, likes, retweets, replies, url, timestamp. 
        Limit to 5 recent top posts."""
    )
    return scrape_platform_data(url, goal)

def scrape_youtube_comments(keyword: str):
    url = f"https://www.youtube.com/results?search_query={keyword}"
    goal = (
        f"Search for '{keyword}' on YouTube. Open the top result and read its comments. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'youtube'), author, post_text (comment body), likes, url, timestamp. 
        Limit to 5 recent top comments."""
    )
    return scrape_platform_data(url, goal)

def scrape_reddit(keyword: str):
    url = f"https://www.reddit.com/search/?q={keyword}"
    goal = (
        f"Search for '{keyword}' on Reddit. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'reddit'), author, post_text (title + snippet), upvotes, comments, url, timestamp. 
        Limit to 5 top posts."""
    )
    return scrape_platform_data(url, goal)

def scrape_google_search(keyword: str):
    url = f"https://www.google.com/search?q={keyword}"
    goal = (
        f"Search for '{keyword}' on Google. "
        """Return result in JSON format as a list of dictionaries with keys: 
        platform (fixed 'google'), author (website name), post_text (snippet), url. 
        Limit to 5 top organic search results."""
    )
    return scrape_platform_data(url, goal)
