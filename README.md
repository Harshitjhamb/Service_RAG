# Service_RAG

A production-ready, reasoning-based Retrieval-Augmented Generation (RAG) system built on microservices, designed for large technical documents. It follows PageIndex's vectorless approach: an LLM reasons over a hierarchical tree of the document to find relevant sections, with keyword lookup for exact matches.

## Key Features

- **Fast, deterministic tree extraction** from bookmarks, font styles and text patterns, with an LLM only as a fallback.
- **Layout-aware parsing** that preserves tables, equations and figures.
- **Summarized tree nodes** for more accurate section routing.
- **Cross-reference resolution** for equations, figures and appendices.
- **Iterative retrieval** that backtracks or checks adjacent sections when context is missing.
- **Hybrid lookup** combining tree navigation with exact keyword search.
- **User accounts** that keep everyone's documents and chats private.
- **Saved chats** in the sidebar, which you can search, reopen and delete after logging in again.
- **Sources** with every answer: the sections and pages it is based on, marked on a strip that stands for the whole document.
- **Page reader**: click a source to open the PDF at that page, beside the answer, with the closest lines marked. You can turn, zoom and drag through the pages. Finding the lines compares words, so it costs nothing.
- **Google Drive**: pick PDFs from your Drive as well as from your computer, once it is set up.
- **Dark mode**, with a light mode you can switch to. Your browser remembers the choice.

## Tech Stack

**Frontend:** Next.js 14, React 18.2, Tailwind CSS 3.4, Socket.IO 4.5, TanStack Query 5, Framer Motion 11, Axios 1.6, React Hook Form 7.48

**Backend:** Python 3.11, FastAPI 0.170.9, Uvicorn 0.38.0, Pydantic 2.12.4, Python Socket.IO 5.16.2, OpenAI SDK 2.7.2, httpx 0.28.1, tiktoken 0.12.0, PyMuPDF 1.26.7

**Infrastructure:** Docker, Docker Compose, SQLite 3, Caddy (production)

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
| Document | 8001 | PDF upload, text extraction, page images, finding the lines behind an answer | FastAPI, PyMuPDF |
| Tree | 8002 | Tree generation and TOC detection | FastAPI, PyMuPDF, OpenAI API |
| Query | 8003 | Two-stage retrieval and answer generation | FastAPI, OpenAI, tiktoken |
| Chat | 8004 | Real-time streaming over WebSocket | FastAPI, Socket.IO |
| Storage | 8005 | Documents, trees and conversations | FastAPI, SQLite |
| Cache | 8006 | Query result caching with TTL | FastAPI, in-memory |
| Settings | 8007 | Accounts and configuration | FastAPI, SQLite |

Only the frontend, gateway and chat ports are open, and only on the computer running Docker. The other services are reachable only from inside Docker.

## Setup

1. Copy `.env.example` to `.env` and add your OpenAI key after `OPENAI_API_KEY=`.
2. Run `docker compose up -d --build` and open http://localhost:3000.

The key stays in `.env`, which Git ignores. It is not stored in the database or sent to the browser. After changing it, run `docker compose up -d` again.

## Daily Limits

Everyone's questions are paid with the OpenAI key in `.env`. Two values there limit what that can cost in a day:

| Value | Limits | Without a value | On Render |
|---|---|---|---|
| `DAILY_QUESTIONS` | Questions each user can ask | No limit | 20 |
| `DAILY_BUDGET` | Dollars for everyone together | No limit | 0.5 |

- Every OpenAI call is checked first. Once a limit is reached, the chat says so and nothing more is spent. Calls already running finish, so the total can end slightly above the budget.
- Repeated questions are answered from the cache. They are free and do not count.
- Preparing a PDF is free unless it reaches Tier 4 or AI summaries are on. Those calls count towards the budget.
- The limits start again at midnight UTC. They apply to the admin too.
- The counts are in the database, so on Render's free plan they also start again when the app sleeps or restarts. Prepaid OpenAI credit with auto recharge off is the firm limit there.

## Accounts

The app opens on a login screen where anyone can also sign up with a username, a password and a security question. To let in only people you invite, set `SIGNUP_CODE` in `.env`. Signing up then also asks for that code.

- **Private by user.** Everyone sees only their own documents and chats.
- **The first account is the admin.** Only it can see or change the settings everyone shares, such as the model. Everyone's questions use the OpenAI key in `.env`, so they spend its credit, within the [daily limits](#daily-limits).
- **Forgotten password.** "Forgot password?" asks the security question, sets a new password and logs out every other session. The app needs no email server for this.
- **Settings → Account** changes the password or the security question. Both ask for the current password.

How it is protected:

- The gateway and the chat connection refuse every request without a login. Only `/health`, the gateway's status page and the login endpoints are public.
- New passwords need at least 8 characters. The 100,000 most used passwords and the username are refused, even with a few numbers or symbols added.
- Passwords and answers are stored as salted scrypt hashes. Five wrong passwords in a row pause that account's logins for a minute, and five wrong answers pause its password reset for 15 minutes.
- A login lasts seven days. Its token is kept in an HttpOnly, SameSite cookie, and only a hash of it is stored.

An installation from before there were several accounts keeps its account as the admin, along with all its documents and chats.

If someone cannot answer their question either, whoever runs the server can set a new password for them:

```
docker exec -it service_rag-settings python reset_password.py
```

## Google Drive

The documents page can also add PDFs from Google Drive. The button appears once the app has two values from your own Google Cloud project, which is free:

1. [Create a project and enable the Google Picker API and the Google Drive API](https://console.cloud.google.com/flows/enableapi?apiid=picker.googleapis.com,drive.googleapis.com).
2. Open [Google Auth platform](https://console.cloud.google.com/auth/overview), choose **Get started**, and fill in the app's name and your email. Choose **External** as the audience. Under **Branding**, fill in the app's address and its `/privacy` and `/terms` pages. Then press **Publish app** under **Audience**, so that everyone can use it. Until then, only people listed there as test users can.
3. Under **Clients**, create a client of the type **Web application**. Add the app's addresses under **Authorized JavaScript origins**, such as `http://localhost:3000` and `https://rag.example.com`. Its client ID is the first value.
4. Under [Credentials](https://console.cloud.google.com/apis/credentials), create an **API key**. Restrict it to the two APIs above, and to the websites from step 3 plus `https://docs.google.com/*`. This is the second value.

Put them in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_API_KEY` and run `docker compose up -d`. On Render, add them under **Environment**.

Visitors' browsers see both values, which is how Google's picker works. The restrictions in steps 3 and 4 stop other websites from using them. The app can open only the files someone picks. It copies them through the browser and does not store the access.

## Deploy on Render

[Render](https://render.com) can run the whole app in one container. The `Dockerfile` in this folder builds it, `start.py` runs the services in it, and `render.yaml` describes it to Render.

1. In Render, choose **New → Blueprint** and connect this repository.
2. Enter your OpenAI key when Render asks for it.
3. When the deploy is done, open the address Render shows and sign up straight away, because the first account is the admin.

Everyone who signs up spends your OpenAI credit, within the [daily limits](#daily-limits). You can change those under **Environment**. To let in only people you invite, add a `SIGNUP_CODE` under **Environment**. With your own domain, also add `ALLOWED_ORIGINS`, such as `https://rag.example.com`.

`render.yaml` uses Render's free plan, which sleeps after 15 minutes without visitors. Sleeping and restarting delete all accounts, chats and documents. To keep them, switch to the paid plan with a disk, as described in that file.

## Deploy on Your Own Server

`docker-compose.prod.yml` changes the setup for a public server. Caddy serves the built frontend, gets and renews the HTTPS certificate, and is the only part reachable from the internet.

You need a Linux server with at least 2 GB of memory, [Docker](https://docs.docker.com/engine/install/), and ports 80 and 443 open. You also need a domain that points to the server. Without one, use the server's IP address followed by `.sslip.io`, such as `203.0.113.7.sslip.io`.

1. Clone this repository on the server and copy `.env.example` to `.env`.
2. In `.env`, add your OpenAI key and fill in the lines under "On a server".
3. Run `docker compose up -d --build`, open `https://` followed by your domain, and sign up straight away, because the first account is the admin.

Everyone who signs up spends your OpenAI credit, so set a `SIGNUP_CODE` and the [daily limits](#daily-limits).

To update, run `git pull` and then `docker compose up -d --build`. All accounts, chats and documents are in `volumes/`. Back that folder up, or copy it to another server to move them there.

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
| `INDEX_CACHE_SIZE` | 4 | Documents whose keyword index stays in memory |

## Tests

With a service's requirements installed, run this from `api-gateway/`, `chat-service/`, `document-service/`, `query-service/`, `settings-service/`, `storage-service/` or `tree-service/`. The gateway's tests also need the settings and storage services' requirements, and the storage tests need `httpx`.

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
- **API cost.** Usage depends on OpenAI pricing, partly offset by caching. [Daily limits](#daily-limits) cap it.
- **Context limits.** Sections that exceed `CONTEXT_MAX_TOKENS` are trimmed to the most relevant pages.
- **Equations and figures.** Equations are plain text, not LaTeX, unless they come from Marker. Images are not analysed, only their captions.
