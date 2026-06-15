"""Retrieve relevant chunks and have Claude draft a LinkedIn post."""
import time

import anthropic

from index import NAMESPACE, TEXT_FIELD

MODEL = "claude-opus-4-8"

STYLE_GUIDE = """You write LinkedIn posts for an organization's company page.

House style (match it closely):
- 100-150 words, 3-5 short paragraphs.
- Tone: professional, energetic, mission-driven. Formal but not stiff.
- Structure: (1) hook/announcement with enthusiasm, (2) why it matters / ties to
  broader goals, (3) a targeted call-to-action to a specific audience, (4) a short
  rallying sign-off.
- No hashtags. No emoji.

Hard rule: use ONLY facts present in the provided source material. Do not invent
dates, names, locations, numbers, or programs. If a detail isn't in the sources,
leave it out. Output only the post text — no preamble, no explanation."""


_RERANK = {"model": "bge-reranker-v2-m3", "rank_fields": [TEXT_FIELD]}
_PER_SOURCE = 2  # cap chunks from any single URL so one page can't dominate


def _diversify(hits: list[dict], limit: int) -> list[dict]:
    """Keep rerank order but cap how many chunks come from each source URL."""
    out: list[dict] = []
    counts: dict[str, int] = {}
    for h in hits:
        url = h["fields"].get("url", "")
        if counts.get(url, 0) >= _PER_SOURCE:
            continue
        counts[url] = counts.get(url, 0) + 1
        out.append(h)
        if len(out) >= limit:
            break
    return out


def retrieve(index, topic: str, top_k: int = 10, since_days: int = 30) -> list[dict]:
    """Retrieve, rerank, and diversify chunks for the topic, preferring recent ones.

    Pulls a wider candidate set, reranks it with a cross-encoder, prefers chunks
    published within `since_days`, and caps chunks per source. Falls back to an
    unfiltered query if nothing recent matches.
    """
    fields = [TEXT_FIELD, "url", "title"]
    fetch_k = max(top_k * 3, 30)
    rerank = {**_RERANK, "top_n": fetch_k}
    cutoff = int(time.time()) - since_days * 86400
    query = {
        "inputs": {"text": topic},
        "top_k": fetch_k,
        "filter": {"published_ts": {"$gte": cutoff}},
    }
    hits = index.search(namespace=NAMESPACE, query=query, rerank=rerank, fields=fields)["result"]["hits"]
    if not hits:  # nothing recent — retry without the recency filter
        query.pop("filter")
        hits = index.search(namespace=NAMESPACE, query=query, rerank=rerank, fields=fields)["result"]["hits"]
    return _diversify(hits, top_k)


def generate_post(topic: str, hits: list[dict]) -> str:
    context = "\n\n".join(
        f"Source: {h['fields'].get('url', '')}\n{h['fields'][TEXT_FIELD]}"
        for h in hits
    )
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        thinking={"type": "adaptive"},
        system=STYLE_GUIDE,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Topic: {topic}\n\n"
                    f"Source material:\n{context}\n\n"
                    "Write the LinkedIn post."
                ),
            }
        ],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip()
