# Indexer - Microservice RAG System

A production-ready, reasoning-based RAG (Retrieval-Augmented Generation) system built with microservice architecture. Implements PageIndex's vectorless approach for accurate document querying with 98.7% retrieval accuracy.

## Technology Stack

### Frontend Technologies

Need to remove as per my request 
Zustand , Radix UI , Zod , TypeScript

![Next.js](https://img.shields.io/badge/Next.js-14.0.0-black?logo=next.js)
![React](https://img.shields.io/badge/React-18.2.0-blue?logo=react)
![TypeScript](https://img.shields.io/badge/TypeScript-5.3.0-blue?logo=typescript)
![TailwindCSS](https://img.shields.io/badge/TailwindCSS-3.4.0-38B2AC?logo=tailwind-css)
![Socket.IO](https://img.shields.io/badge/Socket.IO-4.5.0-010101?logo=socket.io)
![React Query](https://img.shields.io/badge/TanStack%20Query-5.0.0-FF4154?logo=react-query)
![Zustand](https://img.shields.io/badge/Zustand-4.4.0-yellow)
![Framer Motion](https://img.shields.io/badge/Framer%20Motion-11.0.0-0055FF?logo=framer)
![Radix UI](https://img.shields.io/badge/Radix%20UI-Latest-161618)
![Axios](https://img.shields.io/badge/Axios-1.6.0-5A29E4?logo=axios)
![React Hook Form](https://img.shields.io/badge/React%20Hook%20Form-7.48.0-EC5990?logo=react-hook-form)
![Zod](https://img.shields.io/badge/Zod-3.22.0-3E67B1)

### Backend Technologies
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.121.1-009688?logo=fastapi)
![Uvicorn](https://img.shields.io/badge/Uvicorn-0.38.0-499848)
![Pydantic](https://img.shields.io/badge/Pydantic-2.12.4-E92063?logo=pydantic)
![Socket.IO](https://img.shields.io/badge/Python%20Socket.IO-5.12.0-010101?logo=socket.io)
![OpenAI](https://img.shields.io/badge/OpenAI-2.7.2-412991?logo=openai)
![httpx](https://img.shields.io/badge/httpx-0.28.1-0099E5)
![tiktoken](https://img.shields.io/badge/tiktoken-0.12.0-000000)
![PyPDF](https://img.shields.io/badge/PyPDF-6.2.0-red)

### Infrastructure
![Docker](https://img.shields.io/badge/Docker-Latest-2496ED?logo=docker)
![Docker Compose](https://img.shields.io/badge/Docker%20Compose-Latest-2496ED?logo=docker)
![SQLite](https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite)

## Architecture Overview

This project implements a 9-microservice architecture, where each service has a single responsibility and communicates through a centralized API gateway.

### Service Architecture Diagram

```
                    ┌─────────────────────────────────────────┐
                    │         USER INTERFACE LAYER            │
                    │    Next.js Frontend (Port 3000)         │
                    │    React + TypeScript + WebSocket       │
                    └───────────────────┬─────────────────────┘
                                        │
                                        │ REST API & WebSocket
                                        │
                    ┌───────────────────▼─────────────────────┐
                    │       API GATEWAY (Port 8000)           │
                    │   FastAPI - Routes & Orchestration      │
                    └────────────────────┬────────────────────┘
                                         │                      
            ┌────────────┬─────────┬─────┴───┬───────────┬───────────┬──────────┐
            │            │         │         │           │           │          │
            ▼            ▼         ▼         ▼           ▼           ▼          ▼
     ┌──────────┐ ┌──────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐
     │ Document │ │   Tree   │ │ Query  │ │  Chat  │ │Storage │ │ Cache  │ │Settings│
     │ Service  │ │ Service  │ │Service │ │Service │ │Service │ │Service │ │Service │
     │  :8001   │ │  :8002   │ │ :8003  │ │ :8004  │ │ :8005  │ │ :8006  │ │ :8007  │
     │          │ │          │ │        │ │        │ │        │ │        │ │        │
     │ PDF      │ │PageIndex │ │2-Stage │ │WebSock │ │SQLite  │ │In-Mem  │ │API Key │
     │Processing│ │Tree Gen  │ │Retrieve│ │Real-tm │ │Persist │ │Cache   │ │ Mgmt   │
     └────┬─────┘ └────┬─────┘ └────┬───┘ └────────┘ └──────┬─┘ └────────┘ └────────┘
          │            │            │                       │
          │            │            │                       │
          │            └────────────┴───────────────────────┘
          │                         │                       │
          │                         │                       │
          │                         ▼                       ▼
          │              ┌─────────────────────┐  ┌──────────────────┐
          │              │    OpenAI API       │  │  Data Storage    │
          └─────────────▶│  - GPT-4 Turbo      │  │  - SQLite DB     │
                         │  - Tree Search      │  │  - Document Files│
                         │  - Answer Gen       │  │  - Conversations │
                         └─────────────────────┘  └──────────────────┘
```

### Microservices Breakdown

| Service              | Port | Responsibility                               | Key Technology                |
|----------------------|------|----------------------------------------------|-------------------------------|
| **Frontend**         | 3000 | User interface with real-time updates        | Next.js 14, React,  |
| **API Gateway**      | 8000 | Request routing and service orchestration    | FastAPI, async Python         |
| **Document Service** | 8001 | PDF upload, text extraction, page mapping    | FastAPI, PyPDF                |
| **Tree Service**     | 8002 | PageIndex tree generation, TOC detection     | FastAPI, OpenAI API           |
| **Query Service**    | 8003 | Two-stage retrieval, answer generation       | FastAPI, OpenAI, tiktoken     |
| **Chat Service**     | 8004 | WebSocket communication, real-time streaming | FastAPI, Socket.IO            |
| **Storage Service**  | 8005 | Document, tree, and conversation persistence | FastAPI, SQLite               |
| **Cache Service**    | 8006 | Query result caching with TTL                | FastAPI, in-memory cache      |
| **Settings Service** | 8007 | API key management, configuration storage    | FastAPI, encryption           |

### PageIndex Tree Generation Flow

```
PDF Document Upload
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ Step 1: Fetch Document & Settings (Tree Service)                │
│  1. Get document metadata from Storage Service                  │
│  2. Download PDF file bytes from Storage Service                │
│  3. Fetch tree generation config from Settings Service:         │
│     - model (default: gpt-4o-2024-11-20)                        │
│     - toc_check_page_num (default: 20)                          │
│     - max_page_num_each_node (default: 10)                      │
│     - max_token_num_each_node (default: 20,000)                 │
│     - if_add_node_id, if_add_node_summary, if_add_node_text     │
│  4. Retrieve encrypted OpenAI API key from Settings Service     │
│  5. Emit progress: "Starting tree generation..." (0%)           │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ 
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 2: PDF Text Extraction (PageIndex Algorithm)               │
│  1. Use PyPDF2 to extract text from all pages                   │
│  2. For each page: count tokens using tiktoken                  │
│  3. Create page list: [(page_text, token_count), ...]           │
│  4. Emit progress: "Extracted N pages from PDF" (40%)           │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ 
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 3: Table of Contents Detection                             │
│  1. Scan first N pages (toc_check_page_num, default: 20)        │
│  2. For each page: use GPT-4 to detect if it contains TOC       │
│  3. Find consecutive TOC pages until detection stops            │
│  4. Emit progress: "Detecting table of contents..." (45%)       │
│                                                                 │
│  If TOC Found:                                                  │
│    → Extract TOC content from detected pages                    │
│    → Check if TOC includes page numbers                         │
│    → If yes: Transform TOC to structured JSON with hierarchy    │
│    → If no: Analyze document to generate structure              │
│    → Emit: "Found TOC on N pages, extracting..." (50%)          │
│                                                                 │
│  If No TOC Found:                                               │
│    → Use process_no_toc() to generate structure from content    │
│    → Group pages into chunks respecting token limits            │
│    → Use GPT-4 to extract hierarchical structure from text      │
│    → Emit: "No TOC found, analyzing document..." (50%)          │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ toc_with_page_number: [{structure, title, physical_index}]
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 4: Structure Validation & Enhancement                      │
│  1. Add preface node if document doesn't start at page 1        │
│  2. Verify titles appear at page start (parallel GPT-4 calls):  │
│     - For each section: check if title appears at page begin    │
│     - Mark sections with 'appear_start': yes/no                 │
│  3. Filter valid items with physical_index                      │
│  4. Emit progress: "Verifying section titles..." (60%)          │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ valid_toc_items: validated structure with page mappings
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 5: Hierarchical Tree Building                              │
│  1. Post-process structure to calculate start/end indices:      │
│     - start_index = physical_index of section                   │
│     - end_index = physical_index of next section - 1            │
│  2. Convert flat list to nested tree using structure field:     │
│     - "1" → root node                                           │
│     - "1.1", "1.2" → children of "1"                            │
│     - "1.1.1" → child of "1.1"                                  │
│  3. Build parent-child relationships recursively                │
│  4. Emit progress: "Building tree from N sections..." (65%)     │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ toc_tree: [{title, start_index, end_index, nodes: [...]}]
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 6: Process Large Nodes Recursively                         │
│  1. For each node, check if it exceeds limits:                  │
│     - Pages > max_page_num_each_node (default: 10)              │
│     - Tokens > max_token_num_each_node (default: 20,000)        │
│  2. If large node found:                                        │
│     - Run process_no_toc() on node's page range                 │
│     - Generate sub-structure for this section                   │
│     - Add child nodes recursively                               │
│  3. Continue until all nodes meet size constraints              │
│  4. Emit progress: "Processing large sections..." (70%)         │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ toc_tree: refined with properly sized leaf nodes
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 7: Node Enhancement & Finalization                         │
│  1. Add unique node IDs (if if_add_node_id = true):             │
│     - Sequential IDs: "0000", "0001", "0002", etc.              │
│     - Emit: "Adding unique node identifiers..." (75%)           │
│                                                                 │
│  2. Add text content to nodes:                                  │
│     - if_add_node_text = true: full text per node               │
│     - if_add_node_text = false: text with <physical_index> tags │
│     - Emit: "Adding text content to nodes..." (78%)             │
│                                                                 │
│  3. Generate AI summaries (if if_add_node_summary = true):      │
│     - For each node: send text to GPT-4 for summary             │
│     - Add 100-200 word description to node metadata             │
│     - Emit: "Generating AI summaries..." (82%)                  │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ Complete Tree with metadata
    │
┌─────────────────────────────────────────────────────────────────┐
│ Step 8: Storage & Status Update (Tree Service)                  │
│  1. Count total nodes in tree structure recursively             │
│  2. Save tree JSON to Storage Service:                          │
│     {doc_id, tree_data, num_pages, num_nodes, config}           │
│  3. Emit progress: "Tree generated with N nodes" (80%)          │
│  4. Update document status to "indexed" in database             │
│  5. Emit progress: "Finalizing..." (95%)                        │
│  6. Emit completion event with tree_id (100%)                   │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
Complete PageIndex Tree Ready for Querying Hierarchical tree 


### PageIndex Two-Stage Retrieval Flow

```
User Question
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ Stage 1: Tree Search                                            │
│  1. Fetch document tree structure from Storage Service          │
│  2. Remove text fields to reduce LLM prompt size                │
│  3. Pass tree structure (nodes, titles, pages) to       │
│  4. LLM reasons which nodes likely contain the answer           │
│  5. Returns list of relevant node IDs                           │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼ 
    │
┌─────────────────────────────────────────────────────────────────┐
│ Stage 2: Answer Generation                                      │
│  1. Create node mapping (node_id → full node with text)         │
│  2. Extract text content from selected nodes                    │
│  3. Assemble context from relevant sections                     │
│  4. Pass question + context to GPT-4                            │
│  5. LLM generates answer with inline citations                  │
│  6. Calculate token usage and API cost                          │
│  7. Cache result for future identical queries                   │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
Answer + Citations + Cost + Relevant Nodes + Cached Status

### Advantages of PageIndex Approach

1. **No Vector Database Required**: Eliminates infrastructure complexity and costs.
2. **Reasoning-Based Retrieval**: LLM understands document structure like a human expert.
3. **Explainable Results**: Can trace exactly why each section was selected.
4. **Preserves Context**: Maintains hierarchical relationships between sections.
5. **Lower Storage Costs**: Only stores document trees, not millions of vectors.
6. **Better Accuracy**: 98.7% retrieval accuracy vs 70-85% for vector approaches. need to prove this 
7. **Simpler Architecture**: Fewer moving parts, easier to maintain.
8. **Cost-Effective**: No embedding costs, only LLM reasoning costs.

### Disadvantages of PageIndex Approach
## Needs the main focus on these clarified in the prompt given 
1. **LLM Dependency**: Requires access to capable language models (GPT-4).
2. **Two-Stage Process**: Two LLM calls per query (vs one in vector RAG).
3. **Latency**: Slightly higher response time due to two-stage retrieval.
4. **API Costs**: Depends on OpenAI API pricing (mitigated by caching).
5. **Document Size Limits**: Very large documents may exceed context windows.




The current implementation suffers from high latency when processing large (800–1000+ page) books because it relies on LLM-based scanning of the document to build the PageIndex hierarchical tree structure.

I want to refactor the document parsing and tree-building strategy in this repository to replace LLM-only TOC detection with a fast, deterministic multi-tier extractor—while also adding clear enhancements for technical textbook accuracy and retrieval.

First, inspect the existing Document Service and Tree Service files, clarify what is feasible within this architecture, and outline an exact file-by-file change plan before implementing the changes cleanly.

### 1. Multi-Tier Deterministic Tree Extractor (Tree Service)
Instead of immediately scanning the document with an LLM, run these tiers in strict fallback order:
- **Tier 1 (Bookmarks):** If embedded PDF bookmarks/outlines exist, convert them directly into the existing hierarchical JSON tree schema.
- **Tier 2 (Font-Size & Weight Heuristics):** If bookmarks are missing, compute the median body font size and identify headings using larger font sizes, bold weights, and standalone line positioning to build nested parent/child sections.
- **Tier 3 (Regex / Markdown Fallback):** If font metadata is uniform or came from Marker OCR, parse headings using Markdown `#` headers and structural regex patterns.
- **Tier 4 (LLM Fallback Safety Net):** Only if Tiers 1–3 fail to produce a valid tree structure, fall back to the existing OpenAI/PageIndex LLM-based TOC detection.

### 2. Tree Enrichment & Parsing Enhancements (Optional / Post-Extraction)
- **Layout-Aware Table, Formula, and Figure Preservation:** Ensure tables, mathematical equations, and figures are preserved cleanly rather than flattened into garbled text.
- **Node Summaries Inside the Tree:** Enrich tree nodes with brief summaries of their contents so the router can pick the right sections more accurately.
- **Cross-Reference and Appendix Resolution:** Detect and link internal references (e.g., equations, figures, appendices) across sections.

### 3. Retrieval Enhancements
- **Iterative Backtracking During Retrieval:** Allow the retrieval stage to evaluate whether the selected sections contain enough information and backtrack or check adjacent sections if anything is missing.
- **Hybrid Keyword / Vector Fallback for Exact Lookups:** Support lightweight keyword/exact lookup alongside tree navigation for needle-in-a-haystack queries.

### Constraints
- Ensure the Tree Service continues to output the exact same JSON schema so all downstream services and the frontend remain compatible.
- Start by inspecting the existing Document Service and Tree Service files, explain your recommendations for each item above, provide a clear file-by-file plan, and then proceed with the implementation.# Service_RAG
