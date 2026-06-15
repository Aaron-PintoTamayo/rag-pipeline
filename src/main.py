"""CLI: scrape sources -> index in Pinecone -> generate one LinkedIn post draft.

Usage:
  python src/main.py "the DoN AI Hackathon in San Diego"
  python src/main.py "DoN AI Hackathon" --search "Navy AI hackathon June San Diego"
"""
import argparse
import pathlib
import sys
import time

import yaml
from dotenv import load_dotenv

from generate import generate_post, retrieve
from index import get_index, index_document
from scrape import scrape
from search import search_urls

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "sources.yaml"
OUTPUT_DIR = ROOT / "output"


def load_source_urls() -> list[str]:
    data = yaml.safe_load(SOURCES_FILE.read_text()) or {}
    return [s["url"] for s in data.get("sources", []) if s.get("url")]


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Generate a LinkedIn post from scraped event pages.")
    parser.add_argument("topic", help="What the post should be about.")
    parser.add_argument("--search", metavar="QUERY", help="Also discover recent pages via web search.")
    parser.add_argument("--since-days", type=int, default=30, help="Prefer chunks scraped within N days (default 30).")
    parser.add_argument("--top-k", type=int, default=10, help="Number of chunks to retrieve (default 10).")
    args = parser.parse_args()

    urls = load_source_urls()
    if args.search:
        urls += search_urls(args.search)
    urls = list(dict.fromkeys(urls))  # dedupe, keep order
    if not urls:
        sys.exit("No URLs to scrape. Add some to sources.yaml or pass --search.")

    index = get_index()
    for url in urls:
        try:
            text, title, published = scrape(url)
        except Exception as e:  # bad/unreachable URL — skip, don't abort
            print(f"  skip {url}: {e}", file=sys.stderr)
            continue
        if not text:
            print(f"  skip {url}: no text extracted", file=sys.stderr)
            continue
        n = index_document(index, url, title, text, published)
        print(f"  indexed {url} ({n} chunks)")

    hits = retrieve(index, args.topic, top_k=args.top_k, since_days=args.since_days)
    if not hits:
        sys.exit("No relevant content found. Try different sources or a broader topic.")

    post = generate_post(args.topic, hits)

    OUTPUT_DIR.mkdir(exist_ok=True)
    out_file = OUTPUT_DIR / f"post-{int(time.time())}.txt"
    out_file.write_text(post)
    print(f"\n{'-' * 60}\n{post}\n{'-' * 60}\nSaved to {out_file}")


if __name__ == "__main__":
    main()
