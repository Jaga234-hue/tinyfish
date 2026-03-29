"""
tinyfish_scraper.py
-------------------
Parallel TinyFish scraper using all 4 API keys.

Strategy:
  - Gemini generates 4 different angle queries for a product
  - Each TinyFish API key handles ONE query simultaneously
  - All 4 run in parallel → maximum throughput, minimum wall-clock time
  - Goals are kept SHORT to avoid TinyFish timeouts
"""

import os
import logging
import concurrent.futures
from typing import List, Dict, Any, Optional, Callable

from tinyfish import TinyFish
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Client Pool — one client per API key
# ──────────────────────────────────────────────────────────────────────────────
_raw_keys = [
    os.getenv("TINYFISH_API_KEY_1", "").strip(),
    os.getenv("TINYFISH_API_KEY_2", "").strip(),
    os.getenv("TINYFISH_API_KEY_3", "").strip(),
    os.getenv("TINYFISH_API_KEY_4", "").strip(),
]
API_KEYS: List[str] = [k for k in _raw_keys if k]

if not API_KEYS:
    raise EnvironmentError("No TinyFish API keys found in .env")

# Create one TinyFish client per key
_clients: List[TinyFish] = [TinyFish(api_key=k) for k in API_KEYS]
logger.info(f"✅ TinyFish pool ready: {len(_clients)} clients")


def _get_client(index: int) -> TinyFish:
    """Round-robin client selection."""
    return _clients[index % len(_clients)]


# ──────────────────────────────────────────────────────────────────────────────
# Low-level scrape with one client
# ──────────────────────────────────────────────────────────────────────────────
def _scrape(client: TinyFish, url: str, goal: str) -> Any:
    """Run a single TinyFish agent task and return raw result."""
    try:
        response = client.agent.run(url=url, goal=goal)
        if response.status == "COMPLETED" and response.result:
            return response.result
        if response.error:
            logger.warning(f"TinyFish error: {response.error.message}")
            return {"error": response.error.message}
        return {"error": "No result returned"}
    except Exception as e:
        logger.warning(f"TinyFish exception: {e}")
        return {"error": str(e)}


# ──────────────────────────────────────────────────────────────────────────────
# Platform-specific scrapers (short, focused goals to avoid timeout)
# ──────────────────────────────────────────────────────────────────────────────
def scrape_twitter(keyword: str, client_index: int = 0) -> Any:
    url = f"https://x.com/search?q={keyword.replace(' ', '+')}&src=typed_query&f=top"
    goal = (
        f"Find top tweets about '{keyword}'. "
        "Return JSON list, each item: platform='twitter', author, post_text, likes, url, timestamp. "
        "Max 5 items."
    )
    return _scrape(_get_client(client_index), url, goal)


def scrape_youtube(keyword: str, client_index: int = 0) -> Any:
    url = f"https://www.youtube.com/results?search_query={keyword.replace(' ', '+')}"
    goal = (
        f"Find YouTube videos about '{keyword}'. "
        "Return JSON list, each item: platform='youtube', author, post_text (title+description), likes, url, timestamp. "
        "Max 5 items."
    )
    return _scrape(_get_client(client_index), url, goal)


def scrape_reddit(keyword: str, client_index: int = 0) -> Any:
    url = f"https://www.reddit.com/search/?q={keyword.replace(' ', '+')}&sort=top"
    goal = (
        f"Find top Reddit posts about '{keyword}'. "
        "Return JSON list, each item: platform='reddit', author, post_text, upvotes, url, timestamp. "
        "Max 5 items."
    )
    return _scrape(_get_client(client_index), url, goal)


def scrape_google(keyword: str, client_index: int = 0) -> Any:
    url = f"https://www.google.com/search?q={keyword.replace(' ', '+')}"
    goal = (
        f"Find top results for '{keyword}'. "
        "Return JSON list, each item: platform='google', author (site name), post_text (snippet), url. "
        "Max 5 items."
    )
    return _scrape(_get_client(client_index), url, goal)


# ──────────────────────────────────────────────────────────────────────────────
# Parallel dispatcher
# ──────────────────────────────────────────────────────────────────────────────
def _extract_list(raw: Any) -> List[dict]:
    """Normalize TinyFish result to a flat list of dicts."""
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict) and "error" not in item]
    if isinstance(raw, dict):
        if "error" in raw:
            return []
        # Some agents wrap results: {"results": [...]}
        for v in raw.values():
            if isinstance(v, list):
                return [item for item in v if isinstance(item, dict)]
    return []


_PLATFORM_FN = {
    "twitter": scrape_twitter,
    "x": scrape_twitter,
    "youtube": scrape_youtube,
    "reddit": scrape_reddit,
    "google": scrape_google,
    "news": scrape_google,
}


def run_parallel_scraping(
    tasks: List[Dict[str, Any]],
    progress_callback: Optional[Callable[[str, str, int], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Runs scraping tasks in parallel, one per TinyFish API key.

    Args:
        tasks: list of {'type': 'twitter'|'youtube'|'reddit'|'google', 'keyword': str}
        progress_callback: optional fn(platform, keyword, post_count) called when each task completes

    Returns:
        Flat list of scraped post dicts
    """
    all_results: List[dict] = []

    # Cap workers to number of available API keys (4 max)
    max_workers = min(len(API_KEYS), len(tasks)) if tasks else 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map: Dict[concurrent.futures.Future, Dict] = {}

        for idx, task in enumerate(tasks):
            t_type = task.get("type", "google").lower()
            keyword = task.get("keyword", "")
            fn = _PLATFORM_FN.get(t_type, scrape_google)
            # Assign client index round-robin so each future uses a different key
            future = executor.submit(fn, keyword, idx)
            future_map[future] = task

        for future in concurrent.futures.as_completed(future_map):
            task = future_map[future]
            t_type = task.get("type", "google")
            keyword = task.get("keyword", "")
            try:
                raw = future.result()
                posts = _extract_list(raw)
                all_results.extend(posts)
                logger.info(f"✅ {t_type} '{keyword}' → {len(posts)} posts")
                if progress_callback:
                    progress_callback(t_type, keyword, len(posts))
            except Exception as exc:
                logger.warning(f"❌ {t_type} '{keyword}' failed: {exc}")
                if progress_callback:
                    progress_callback(t_type, keyword, 0)

    return all_results
