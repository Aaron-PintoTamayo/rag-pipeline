"""Optional web search -> candidate URLs (Tavily). Used by the --search flag."""
import os

from tavily import TavilyClient


def search_urls(query: str, max_results: int = 5) -> list[str]:
    """Find recent pages for a topic. Returns a list of URLs."""
    client = TavilyClient(os.environ["TAVILY_API_KEY"])
    resp = client.search(query=query, max_results=max_results, topic="news")
    return [r["url"] for r in resp.get("results", [])]
