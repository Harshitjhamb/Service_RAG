# Service_RAG

A production-ready, reasoning-based Retrieval-Augmented Generation (RAG) system built on microservices, designed for large technical documents. It follows PageIndex's vectorless approach: an LLM reasons over a hierarchical tree of the document to find relevant sections, with keyword lookup for exact matches.

## Key Features

- **Fast, deterministic tree extraction** from bookmarks, font styles and text patterns, with an LLM only as a fallback.
- **Layout-aware parsing** that preserves tables, equations and figures.
- **Summarized tree nodes** for more accurate section routing.
- **Cross-reference resolution** for equations, figures and appendices.
- **Iterative retrieval** that backtracks or checks adjacent sections when context is missing.
- **Hybrid lookup** combining tree navigation with exact keyword search.
- **Login** protecting your documents, chats and OpenAI key.
- **Saved chats** in the sidebar, which you can search, reopen and delete after logging in again.

## Tech Stack

**Frontend:** Next.js 14, React 18.2, Tailwind CSS 3.4, Socket.IO 4.5, TanStack Query 5, Framer Motion 11, Axios 1.6, React Hook Form 7.48

**Backend:** Python 3.11, FastAPI 0.121.1, Uvicorn 0.38.0, Pydantic 2.12.4, Python Socket.IO 5.12.0, OpenAI SDK 2.7.2, httpx 0.28.1, tiktoken 0.12.0, PyMuPDF 1.26.6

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
| Document | 8001 | PDF upload, text extraction, page mapping | FastAPI, PyMuPDF |
| Tree | 8002 | Tree generation and TOC detection | FastAPI, PyMuPDF, OpenAI API |
| Query | 8003 | Two-stage retrieval and answer generation | FastAPI, OpenAI, tiktoken |
| Chat | 8004 | Real-time streaming over WebSocket | FastAPI, Socket.IO |
| Storage | 8005 | Documents, trees and conversations | FastAPI, SQLite |
| Cache | 8006 | Query result caching with TTL | FastAPI, in-memory |
| Settings | 8007 | Login, API keys and configuration | FastAPI, encryption |

Only the frontend, gateway and chat ports are open, and only on the computer running Docker. The other services are reachable only from inside Docker.

## Login

The first visit to http://localhost:3000 asks you to create an account. Sign-up closes after that, because anyone with an account can read every document and spend your OpenAI credit.

- The gateway and the chat connection refuse every request without a login. Only `/health`, the gateway's status page and the login endpoints are public.
- Passwords are stored as salted scrypt hashes. Five failed logins in a row pause logins for a minute.
- A login lasts seven days. Its token is kept in an HttpOnly, SameSite cookie, and only a hash of it is stored.

**Forgotten password.** The app sends no email, so it gives you a recovery code instead. The code is shown once, when you create the account. "Forgot password?" on the login screen takes the code and a new password, logs out every other session and gives you a new code. Accounts created before this existed get a code at their next login.

**Change password.** Settings → Account changes the password and can replace a lost recovery code. Both ask for the current password.

If you have neither the password nor the code, run this on the computer running Docker:

```
docker exec -it service_rag-settings python reset_password.py
```

Before putting the app on the internet, serve it over HTTPS, replace the development servers, and update the allowed origins in `api-gateway/dependencies.py` and `chat-service/config.py`.

## How It Works

### Tree Generation

The Tree Service tries four tiers in strict order and stops at the first that produces a valid tree:

| Tier | Method | Used when |
|---|---|---|
| 1 | Embedded PDF bookmarks or outlines | The PDF has them |
| 2 | Font size, bold weight and line position, compared with the median body size | Bookmarks are missing |
| 3 | Markdown `#` headers and structural regex patterns | Font metadata is uniform or the text came from Marker OCR |
| 4 | LLM-based PageIndex TOC detection | Tiers 1–3 fail |

The tree is then enriched with node summaries and cross-reference links, saved, and the document is marked `indexed`. Tables become Markdown, equations become labelled text with sub- and superscripts, and figures are kept as labelled captions. Every tier outputs the same JSON schema, so downstream services and the frontend work unchanged.

Only Tier 4 and the optional AI summaries (`if_add_node_summary`) need an OpenAI key. Other summaries are extracted from the text.

Scanned PDFs need OCR first. Run Marker with `--paginate_output` and send its output as `marker_markdown`, along with `doc_id`, to the Tree Service's `POST /generate`. That service is only reachable from inside Docker.

Documents indexed by an earlier version keep their old tree until you call `POST /api/trees/generate/{doc_id}` again.

### Retrieval

1. **Tree search.** The LLM uses section titles and summaries to select relevant nodes. Exact lookups are supported by keyword search.
2. **Sufficiency check.** If the selected text is not enough, the system backtracks or checks adjacent sections.
3. **Answer generation.** The LLM answers with inline citations.

Each response includes the answer, citations, relevant nodes, cost and cache status. Repeating a question returns the cached answer at no cost until it expires, the document is re-indexed, or the model or answer settings change.

Optional Query Service environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `OUTLINE_MAX_TOKENS` | 30000 | Size limit for the outline used in tree search |
| `CONTEXT_MAX_TOKENS` | 60000 | Size limit for the section text used to answer |
| `MAX_BACKTRACKS` | 2 | Extra retrieval rounds; 0 turns backtracking off |

## Tests

With a service's requirements installed, run this from `api-gateway/`, `chat-service/`, `query-service/`, `settings-service/`, `storage-service/` or `tree-service/`. The gateway's tests also need the settings service's requirements, and the storage tests need `httpx`.

```
python -m unittest discover -s tests
```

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
- **Context limits.** Sections that exceed `CONTEXT_MAX_TOKENS` are trimmed to the most relevant pages.
- **Equations and figures.** Equations are plain text, not LaTeX, unless they come from Marker. Images are not analysed, only their captions.
