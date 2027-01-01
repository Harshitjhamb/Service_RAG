# Service_RAG

A production-ready, reasoning-based Retrieval-Augmented Generation (RAG) system built on microservices, designed for large technical documents. It follows PageIndex's vectorless approach: an LLM reasons over a hierarchical tree of the document to find relevant sections, with keyword lookup for exact matches.

## Key Features

- **Fast, deterministic tree extraction** from bookmarks, font styles and text patterns, with an LLM only as a fallback.
- **Layout-aware parsing** that preserves tables, equations and figures.
- **Summarized tree nodes** for more accurate section routing.
- **Cross-reference resolution** for equations, figures and appendices.
- **Iterative retrieval** that backtracks or checks adjacent sections when context is missing.
- **Hybrid lookup** combining tree navigation with exact keyword search.

## Tech Stack

**Frontend:** Next.js 14, React 18.2, Tailwind CSS 3.4, Socket.IO 4.5, TanStack Query 5, Framer Motion 11, Axios 1.6, React Hook Form 7.48

**Backend:** Python 3.11, FastAPI 0.121.1, Uvicorn 0.38.0, Pydantic 2.12.4, Python Socket.IO 5.12.0, OpenAI SDK 2.7.2, httpx 0.28.1, tiktoken 0.12.0, PyPDF 6.2.0

**Infrastructure:** Docker, Docker Compose, SQLite 3

## Architecture

The system has nine services, each with a single responsibility: a frontend, an API gateway and seven backend services.

```
                  Next.js Frontend (:3000)
                  React + WebSocket
                            │
                            │ REST + WebSocket
                            ▼
                  API Gateway (:8000)
                  FastAPI: routing and orchestration
                            │
    ┌────────┬────────┬─────┴──┬─────────┬────────┬──────────┐
    ▼        ▼        ▼        ▼         ▼        ▼          ▼
 Document   Tree    Query    Chat     Storage   Cache    Settings
  :8001    :8002    :8003    :8004     :8005    :8006     :8007
```

| Service | Port | Responsibility | Technology |
|---|---|---|---|
| Frontend | 3000 | User interface with live updates | Next.js 14, React |
| API Gateway | 8000 | Request routing and orchestration | FastAPI, async Python |
| Document | 8001 | PDF upload, text extraction, page mapping | FastAPI, PyPDF |
| Tree | 8002 | Tree generation and TOC detection | FastAPI, OpenAI API |
| Query | 8003 | Two-stage retrieval and answer generation | FastAPI, OpenAI, tiktoken |
| Chat | 8004 | Real-time streaming over WebSocket | FastAPI, Socket.IO |
| Storage | 8005 | Documents, trees and conversations | FastAPI, SQLite |
| Cache | 8006 | Query result caching with TTL | FastAPI, in-memory |
| Settings | 8007 | API keys and configuration | FastAPI, encryption |

## How It Works

### Tree Generation

The Tree Service tries four tiers in strict order and stops at the first that produces a valid tree:

| Tier | Method | Used when |
|---|---|---|
| 1 | Embedded PDF bookmarks or outlines | The PDF has them |
| 2 | Font size, bold weight and line position, compared with the median body size | Bookmarks are missing |
| 3 | Markdown `#` headers and structural regex patterns | Font metadata is uniform or the text came from Marker OCR |
| 4 | LLM-based PageIndex TOC detection | Tiers 1–3 fail |

The tree is then enriched with node summaries and cross-reference links, saved, and the document is marked `indexed`. Tables, equations and figures are preserved during parsing. Every tier outputs the same JSON schema, so downstream services and the frontend work unchanged.

### Retrieval

1. **Tree search.** The LLM uses section titles and summaries to select relevant nodes. Exact lookups are supported by keyword search.
2. **Sufficiency check.** If the selected text is not enough, the system backtracks or checks adjacent sections.
3. **Answer generation.** The LLM answers with inline citations.

Each response includes the answer, citations, relevant nodes, cost and cache status. Results are cached for identical future queries.

## Why PageIndex?

- **No vector database or embedding costs**, which means less infrastructure.
- **Reasoning-based retrieval** that follows the document's structure.
- **Explainable results**, since selected sections can be traced.
- **Preserved context** through parent-child relationships.
- **Compact storage**, holding document trees in place of vectors.

## Limitations

- **LLM dependency.** Answering queries requires a capable language model.
- **Query latency.** Each uncached query needs at least two LLM calls, and more when backtracking.
- **Fallback indexing speed.** Documents that reach Tier 4 index much more slowly.
- **API cost.** Usage depends on OpenAI pricing, partly offset by caching.
- **Context limits.** Very large sections may exceed the model's context window.
