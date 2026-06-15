# SPEC: LinkedIn Company Post Generator (RAG Pipeline)

**Status:** Draft · **Owner:** Aaron Pinto · **Last updated:** 2026-06-13

## 1. Goal

Generate LinkedIn-ready company posts about **recent/upcoming events** by scraping
web pages for source material, retrieving the most relevant facts, and having Claude
draft a post in our house style. The user reviews the draft and copy-pastes it into
LinkedIn manually.

**Non-goal:** No LinkedIn API integration (auth, auto-posting, scraping LinkedIn).
Output is plain text the user pastes by hand.

## 2. Inputs & Outputs

**Input:** A list of web page URLs (event pages, press releases, announcements) +
an optional short prompt/topic from the user (e.g. "the DoN AI Hackathon in June").

**Output:** One or more draft LinkedIn posts as plain text, matching the target style
below.

### Target post style (derived from reference example)

- **Length:** ~100–150 words, 3–5 short paragraphs.
- **Tone:** Professional, energetic, mission-driven. Formal but not stiff.
- **Structure:**
  1. **Hook / announcement** — what's happening + enthusiasm ("excited to support...").
  2. **Strategic context** — why it matters, ties to broader goals/programs.
  3. **Targeted CTA** — call out a specific audience and ask them to act.
  4. **Rallying sign-off** — short motivating closer (e.g. "See you in San Diego!").
- **No hashtags, no emoji** (per reference example — revisit if style changes).
- **Facts only from retrieved sources** — no invented dates, names, or numbers.

> Reference example (the bar we're aiming for):
> "The Department of War CDAO is excited to officially support the upcoming
> Department of the Navy AI Hackathon this June 16-19 in San Diego! ... See you in
> San Diego!"

## 3. Architecture

```
sources.yaml (URLs)            user topic/prompt
        |                              |
        v                              |
  [1] Scrape  --> raw HTML/text        |
        |                              |
        v                              |
  [2] Clean + Chunk                    |
        |                              |
        v                              |
  [3] Embed --> [4] Vector store       |
                       |               |
                       v               v
                 [5] Retrieve relevant chunks
                       |
                       v
                 [6] Claude generates post (style-guided prompt)
                       |
                       v
                 [7] Output draft (stdout / file)  --> user copy-pastes
```

### Stages

1. **Scrape** — fetch each URL from `sources.yaml`, extract readable text and the
   article's publish date.
2. **Clean + chunk** — strip boilerplate, pack paragraphs into ~400-word chunks
   without splitting mid-paragraph (oversized paragraphs are hard-split).
3. **Index** — upsert chunks to Pinecone (which embeds server-side), with metadata
   (`url`, `title`, `published_ts`, `scrape_ts`) and a URL-derived ID so re-scrapes
   replace, not duplicate. (See Decision 5 on freshness.)
4. **Retrieve** — pull a wider candidate set, **rerank** with a cross-encoder
   (`bge-reranker-v2-m3`), prefer chunks published within `--since-days`, then cap
   chunks per source so one page can't dominate.
5. **Generate** — prompt Claude with the retrieved context + a style guide (Section 2)
   to produce the post.
6. **Output** — print the draft and save to `output/`.

## 4. "Plug-and-Play" Sources (Config-Driven)

Sources live in `sources.yaml`. Add/remove/swap URLs without touching code.

```yaml
# sources.yaml
sources:
  - url: https://example.gov/news/ai-hackathon
    label: DoN AI Hackathon announcement
  - url: https://example.com/press/open-arsenal
    label: Open Arsenal program page
```

The scraper iterates over every entry. A bad/unreachable URL is logged and skipped,
not fatal.

## 5. Tech Stack

- **Language:** Python 3.11+
- **LLM:** Anthropic Claude (API key available). Default model: `claude-opus-4-8`
  for generation; a cheaper model (e.g. Haiku) is fine if cost matters.
- **Scraping:** `httpx` + `trafilatura` for clean text extraction on static pages,
  with **Playwright fallback** for JS-rendered pages (try static first; if the
  extracted text is empty/too short, re-fetch with a headless browser).
- **Web search** (for auto-discovery of recent event pages): a search API —
  default **Tavily** (LLM-friendly, simple). Brave Search or SerpAPI are drop-in
  alternatives. Requires its own API key.
- **Vector store + embeddings:** **Pinecone** with **integrated embedding** — upsert
  raw text and Pinecone embeds it server-side (default model `llama-text-embed-v2`).
  No separate embedding provider/key needed. Uses the existing `PINECONE_API_KEY`.
- **Config:** `pyyaml` for `sources.yaml`.

## 6. Project Layout (proposed)

```
rag-pipeline/
  sources.yaml          # plug-and-play URL list
  src/
    search.py           # optional web search -> candidate URLs (Tavily)
    scrape.py           # stages 1-2 (httpx + trafilatura, Playwright fallback)
    index.py            # stages 3-4 (chunk -> upsert to Pinecone, server-side embed)
    generate.py         # stages 5-6 (retrieve + Claude)
    main.py             # CLI entry: ties it together
  output/               # generated post drafts
  .env                  # ANTHROPIC_API_KEY, PINECONE_API_KEY, TAVILY_API_KEY (gitignored)
  SPEC.md
```

## 7. Decisions

1. **Full RAG with Pinecone.** Chunk scraped text and upsert to Pinecone, which embeds
   server-side; retrieve top-k at query time. Chosen so the corpus can grow over many
   runs without overflowing the context window.
2. **URL discovery: both.** Always read `sources.yaml`; optionally also run a web search
   (Tavily) for recent event pages and merge the discovered URLs into the scrape list.
   Controlled by a CLI flag (e.g. `--search "DoN AI hackathon"`).
3. **Page type: handle both.** Scrape static HTML first; if extraction yields little/no
   text, fall back to a Playwright headless browser for the same URL.
4. **Output: one draft per run** (printed to stdout and saved to `output/`).
5. **Freshness (decided):** Persistent Pinecone index, but built for recency:
   - Each chunk's vector ID is derived from its **source URL** (e.g. `sha1(url)#<n>`),
     so re-scraping a page **upserts/replaces** its chunks instead of duplicating them.
   - Store the article's **publish date** (`published_ts`) plus `scrape_ts` and `url`
     in chunk **metadata**. Pages with no detectable publish date fall back to scrape
     time so they aren't silently dropped.
   - At retrieval, **prefer recent**: filter to chunks *published* within a window
     (default last 30 days, `--since-days` to override) and fall back to unfiltered
     if too few hits. Recency keys off publish date, not scrape time, so the filter
     reflects how current the *event* is — not when we happened to fetch it.
6. **Retrieval quality (decided):** rerank candidates with a cross-encoder before
   selection, and cap chunks per source URL (default 2) so a single page can't
   dominate a post that should synthesize across sources.

## 8. Success Criteria

- Editing `sources.yaml` and running one command produces a draft post.
- `--search "<topic>"` discovers and scrapes fresh pages in addition to the config list.
- JS-rendered pages still yield text (Playwright fallback works).
- The draft only uses facts present in the scraped sources (no hallucinated details).
- Output reads like the reference example in tone, length, and structure.
