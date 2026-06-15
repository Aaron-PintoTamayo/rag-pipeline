# LinkedIn Company Post Generator (RAG)

Scrapes web pages about recent events, indexes them in Pinecone, and has Claude
draft a LinkedIn-style company post you copy-paste manually. See [SPEC.md](SPEC.md).

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium          # for JS-rendered pages
```

Add your keys to `.env` (copy from `.env.example`):

```
ANTHROPIC_API_KEY=...
PINECONE_API_KEY=...
TAVILY_API_KEY=...     # only needed for --search
```

## Use

Edit `sources.yaml` to list the pages to scrape, then:

```bash
python src/main.py "the DoN AI Hackathon in San Diego"

# Also auto-discover recent pages via web search:
python src/main.py "DoN AI Hackathon" --search "Navy AI hackathon June San Diego"

# Widen/narrow the recency window (default 30 days):
python src/main.py "DoN AI Hackathon" --since-days 14
```

The draft prints to your terminal and is saved to `output/`.
