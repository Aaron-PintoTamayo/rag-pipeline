"""Chunk scraped text and upsert to Pinecone (which embeds server-side).

Chunk IDs derive from the source URL, so re-scraping a page replaces its chunks
instead of duplicating them. Each chunk stores `scrape_ts` for recency filtering.
"""
import hashlib
import os
import time
from datetime import datetime, timezone

from pinecone import Pinecone

INDEX_NAME = "linkedin-posts"
NAMESPACE = "events"
TEXT_FIELD = "chunk_text"  # must match field_map below and the retrieval query

_WORDS_PER_CHUNK = 400
_UPSERT_BATCH = 90  # Pinecone caps records per upsert_records call


def get_index():
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    if not pc.has_index(INDEX_NAME):
        pc.create_index_for_model(
            name=INDEX_NAME,
            cloud="aws",
            region="us-east-1",
            embed={"model": "llama-text-embed-v2", "field_map": {"text": TEXT_FIELD}},
        )
    return pc.Index(INDEX_NAME)


def _split_long(para: str) -> list[str]:
    """Hard-split a paragraph that exceeds the chunk size into word windows."""
    words = para.split()
    if len(words) <= _WORDS_PER_CHUNK:
        return [para]
    return [" ".join(words[i : i + _WORDS_PER_CHUNK]) for i in range(0, len(words), _WORDS_PER_CHUNK)]


def _chunk(text: str) -> list[str]:
    """Pack paragraphs into ~chunk-sized blocks without splitting mid-paragraph."""
    units = [u for para in text.split("\n") if para.strip() for u in _split_long(para.strip())]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for unit in units:
        n = len(unit.split())
        if cur and cur_len + n > _WORDS_PER_CHUNK:
            chunks.append("\n\n".join(cur))
            cur, cur_len = [], 0
        cur.append(unit)
        cur_len += n
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def _date_ts(published: str | None, default: int) -> int:
    """ISO date string -> epoch seconds. Falls back to `default` when unknown/unparseable."""
    if not published:
        return default
    try:
        return int(datetime.fromisoformat(published).replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return default


def index_document(index, url: str, title: str, text: str, published: str | None = None) -> int:
    """Upsert one scraped page. Returns the number of chunks indexed."""
    url_hash = hashlib.sha1(url.encode()).hexdigest()
    scrape_ts = int(time.time())
    # Recency is keyed off the article's publish date; pages with no date fall
    # back to scrape time so they aren't silently dropped by the recency filter.
    published_ts = _date_ts(published, scrape_ts)
    records = [
        {
            "_id": f"{url_hash}#{i}",
            TEXT_FIELD: chunk,
            "url": url,
            "title": title,
            "scrape_ts": scrape_ts,
            "published_ts": published_ts,
        }
        for i, chunk in enumerate(_chunk(text))
    ]
    for i in range(0, len(records), _UPSERT_BATCH):
        index.upsert_records(namespace=NAMESPACE, records=records[i : i + _UPSERT_BATCH])
    return len(records)
