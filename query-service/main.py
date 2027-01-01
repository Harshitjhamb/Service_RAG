from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import httpx
import os
import logging
from openai import AsyncOpenAI
import tiktoken
import json
import hashlib
import asyncio
from collections import Counter, OrderedDict

from retrieval import TreeIndex

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Query Service", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Service URLs
STORAGE_SERVICE = os.getenv("STORAGE_SERVICE_URL", "http://storage-service:8005")
CACHE_SERVICE = os.getenv("CACHE_SERVICE_URL", "http://cache-service:8006")
SETTINGS_SERVICE = os.getenv("SETTINGS_SERVICE_URL", "http://settings-service:8007")

# Retrieval limits
OUTLINE_MAX_TOKENS = int(os.getenv("OUTLINE_MAX_TOKENS", "30000"))
CONTEXT_MAX_TOKENS = int(os.getenv("CONTEXT_MAX_TOKENS", "60000"))
SHORT_DOCUMENT_PAGES = 5
MAX_BACKTRACKS = int(os.getenv("MAX_BACKTRACKS", "2"))  # 0 disables backtracking

# Models
class QueryRequest(BaseModel):
    question: str
    document_id: int
    use_cache: bool = True
    include_citations: bool = True

class QueryResponse(BaseModel):
    question: str
    answer: str
    citations: List[Dict[str, Any]] = []
    tokens_used: int
    cost: float
    cached: bool = False
    relevant_nodes: List[str] = []
    thinking: str = ""

# Keyword indexes of recently queried trees, keyed by tree id. Trees are never edited in
# place: regenerating one creates a new id.
_index_cache: "OrderedDict[int, TreeIndex]" = OrderedDict()
INDEX_CACHE_SIZE = 4

async def get_tree_index(tree_record: Dict[str, Any]) -> TreeIndex:
    """Build or reuse the keyword index for a stored tree"""
    tree_id = tree_record.get("id")
    index = _index_cache.get(tree_id)
    if index is None:
        index = await asyncio.to_thread(TreeIndex, tree_record["tree_data"])
        _index_cache[tree_id] = index
        while len(_index_cache) > INDEX_CACHE_SIZE:
            _index_cache.popitem(last=False)
    else:
        _index_cache.move_to_end(tree_id)
    return index

def parse_json_reply(reply: str) -> Dict[str, Any]:
    """Parse a JSON object from an LLM reply, with or without a code fence"""
    start, end = reply.find("{"), reply.rfind("}")
    parsed = json.loads(reply[start:end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Reply is not a JSON object")
    return parsed

def count_tokens(text: str, model: str = "gpt-4o-2024-11-20") -> int:
    """Count tokens in text"""
    try:
        # Use gpt-4o for encoding (tiktoken doesn't have dated versions)
        base_model = "gpt-4o" if "gpt-4o" in model else model
        encoding = tiktoken.encoding_for_model(base_model)
        return len(encoding.encode(text))
    except Exception as e:
        logger.warning(f"Token counting failed: {e}, using estimate")
        return len(text) // 4

def calculate_cost(tokens: Counter, model: str) -> float:
    """Calculate cost from input and output tokens (prices per million tokens)"""
    costs = {
        "gpt-4o": {"input": 2.50, "output": 10.00},
        "gpt5": {"input": 1.25, "output": 10.00},
        "gpt5-mini": {"input": 0.25, "output": 2.00},
        "gpt5-nano": {"input": 0.05, "output": 0.40},
    }

    base_model = model if model in costs else "gpt-4o"

    cost = sum(tokens[kind] / 1_000_000 * price for kind, price in costs[base_model].items())

    return round(cost, 6)

def generate_cache_key(*parts: Any) -> str:
    """Generate cache key from everything that affects the answer"""
    return hashlib.md5(json.dumps(parts).encode()).hexdigest()

async def call_llm(prompt: str, api_key: str, model: str, temperature: float = 0.3, max_tokens: int = 3000) -> tuple[str, Counter]:
    """Call OpenAI LLM and return response with its input and output token counts"""
    try:
        client = AsyncOpenAI(api_key=api_key)
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt}
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )

        content = response.choices[0].message.content.strip()
        tokens = Counter(
            input=response.usage.prompt_tokens,
            output=response.usage.completion_tokens
        )

        return content, tokens
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        raise HTTPException(status_code=500, detail=f"LLM call failed: {str(e)}")

async def get_api_key() -> str:
    """Get OpenAI API key from Settings Service"""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{SETTINGS_SERVICE}/get-key")
            if response.status_code == 200:
                data = response.json()
                return data.get("key", "")
            if response.status_code == 404:
                raise HTTPException(status_code=400, detail="No OpenAI API key. Add OPENAI_API_KEY to the .env file, then run: docker compose up -d")
            raise HTTPException(status_code=500, detail="Failed to get API key")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting API key: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get API key: {str(e)}")

async def get_model_config() -> Dict[str, Any]:
    """Get model configuration from Settings Service"""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{SETTINGS_SERVICE}/settings/model")
            if response.status_code == 200:
                return response.json()
            else:
                return {
                    "model": "gpt-4o-2024-11-20",
                    "temperature": 0.7,
                    "max_tokens": 1000,
                }
    except Exception as e:
        logger.warning(f"Failed to get model config: {e}, using defaults")
        return {
            "model": "gpt-4o-2024-11-20",
            "temperature": 0.7,
            "max_tokens": 1000,
        }

async def get_query_settings() -> Dict[str, Any]:
    """Get query settings from Settings Service"""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{SETTINGS_SERVICE}/settings/query")
            if response.status_code == 200:
                return response.json()
            else:
                return {
                    "max_context_nodes": 5,
                    "citation_style": "inline",
                    "cache_ttl_hours": 24,
                }
    except Exception as e:
        logger.warning(f"Failed to get query settings: {e}, using defaults")
        return {
            "max_context_nodes": 5,
            "citation_style": "inline",
            "cache_ttl_hours": 24,
        }

async def get_tree_from_storage(document_id: int) -> Dict[str, Any]:
    """Get tree structure from Storage Service"""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{STORAGE_SERVICE}/trees/document/{document_id}")
            if response.status_code == 200:
                return response.json()
            else:
                raise HTTPException(status_code=404, detail="Tree not found for document")
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=404, detail="Tree not found for document")
    except Exception as e:
        logger.error(f"Error getting tree: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get tree: {str(e)}")

async def check_cache(cache_key: str) -> Optional[Dict[str, Any]]:
    """Check if query result is cached"""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{CACHE_SERVICE}/cache/{cache_key}")
            response.raise_for_status()
            data = response.json()
            if data.get("found"):
                return data.get("value")
    except Exception as e:
        logger.warning(f"Cache check failed: {e}")
    return None

async def store_in_cache(cache_key: str, value: Dict[str, Any], ttl: int = 86400):
    """Store query result in cache"""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{CACHE_SERVICE}/cache",
                json={"key": cache_key, "value": value, "ttl_seconds": ttl}
            )
            response.raise_for_status()
    except Exception as e:
        logger.warning(f"Cache store failed: {e}")

# PageIndex-style two-stage retrieval, with keyword search alongside
async def stage1_tree_search(
    question: str,
    index: TreeIndex,
    api_key: str,
    model: str
) -> tuple[List[str], str, Counter]:
    """
    Stage 1: Tree Search
    The LLM picks sections from the document outline, helped by keyword matches.
    Exact matches (labels, codes, quoted phrases) are always included.
    Returns: (list of node_ids, thinking_process, tokens_used)
    """
    hits = index.search(question)
    logger.info(f"Stage 1: {len(hits)} keyword hits, {sum(h.exact for h in hits)} exact")

    keyword_section = ""
    if hits:
        rows = "\n".join(
            f"[{h.node_id}] {index.nodes[h.node_id].get('title', 'Untitled')} - "
            f"{'exact match' if h.exact else 'contains'}: {h.match}"
            for h in hits
        )
        keyword_section = f"""
Keyword search found these sections. They contain the words, which does not always mean they answer the question:
{rows}
"""

    search_prompt = f"""You are given a question and the outline of a document.
Each line has a node id in brackets, the section title, its pages and, where available, a summary.
Your task is to find all nodes that are likely to contain the answer to the question.
Prefer the most specific sections. A parent section only holds its introduction, not its subsections.

Question: {question}

Document outline:
{index.outline(hits, OUTLINE_MAX_TOKENS)}
{keyword_section}
Please reply in the following JSON format:
{{
    "thinking": "<Your thinking process on which nodes are relevant to the question>",
    "node_list": ["node_id_1", "node_id_2", ..., "node_id_n"]
}}

Directly return the final JSON structure. Do not output anything else."""

    result, tokens = await call_llm(search_prompt, api_key, model, temperature=0.3, max_tokens=2000)

    exact = [h.node_id for h in hits if h.exact][:3]
    try:
        result_json = parse_json_reply(result)
        selected = [str(n).strip("[]") for n in result_json.get("node_list", [])]
        thinking = str(result_json.get("thinking", ""))
    except (ValueError, TypeError) as e:
        logger.error(f"Failed to parse tree search result: {e}")
        logger.error(f"Raw result: {result}")
        selected, thinking = [], "Section selection failed, so keyword matches were used."

    node_list = [n for n in dict.fromkeys(exact + selected) if n in index.nodes]
    if not node_list:
        node_list = [h.node_id for h in hits[:3]]
    if not node_list and len(index.pages) <= SHORT_DOCUMENT_PAGES:
        node_list = list(index.order)  # cheaper to read it all than to miss the answer

    logger.info(f"LLM thinking: {thinking}")
    logger.info(f"Selected {len(node_list)} nodes: {node_list}")
    return node_list, thinking, tokens

def read_backtrack_request(reply: str) -> Optional[Dict[str, Any]]:
    """Return the request if the LLM asked for more context instead of answering"""
    marker = reply.rfind('"insufficient"')
    start = reply.rfind("{", 0, marker) if marker >= 0 else -1
    if start < 0:
        return None
    try:
        request = parse_json_reply(reply[start:])
    except ValueError:
        # Cut off or malformed: still a request, just without usable suggestions
        return {"insufficient": True} if reply[:start].strip() in ("", "```json", "```") else None
    return request if request.get("insufficient") is True else None

def expand_selection(
    request: Dict[str, Any],
    node_list: List[str],
    index: TreeIndex,
    limit: int
) -> List[str]:
    """Choose sections to add: the ones asked for, then keyword hits, then neighbours"""
    def as_strings(value):
        return [str(v) for v in value] if isinstance(value, list) else []

    wanted = [n.strip("[]") for n in as_strings(request.get("node_ids"))]
    for term in as_strings(request.get("search_terms"))[:5]:
        wanted += [h.node_id for h in index.search(term, limit=2)]
    new = [n for n in dict.fromkeys(wanted) if n in index.nodes and n not in node_list]
    if not new:
        new = [n for n, _ in index.related(node_list)][:3]
    return new[:limit]

async def retrieve_and_answer(
    question: str,
    node_list: List[str],
    index: TreeIndex,
    api_key: str,
    model: str,
    temperature: float,
    max_tokens: int,
    citation_style: str,
    max_added_nodes: int
) -> tuple[str, List[Dict[str, Any]], Counter, List[str], str]:
    """
    Stage 2 with backtracking. The LLM either answers or says what is missing, in which
    case sections are added and it tries again. The last round must answer, so a question
    that needs no backtracking costs no extra call.
    Returns: (answer, citations, tokens_used, final node_list, notes on backtracking)
    """
    total_tokens, notes = Counter(), ""
    for attempt in range(MAX_BACKTRACKS + 1):
        answer, citations, tokens = await stage2_answer_generation(
            question, node_list, index, api_key, model, temperature, max_tokens,
            citation_style, can_backtrack=attempt < MAX_BACKTRACKS
        )
        total_tokens += tokens
        request = read_backtrack_request(answer) if attempt < MAX_BACKTRACKS else None
        if request is None:
            return answer, citations, total_tokens, node_list, notes

        added = expand_selection(request, node_list, index, max_added_nodes)
        missing = str(request.get("missing") or "more detail")
        titles = ", ".join(index.nodes[n].get("title", n) for n in added) or "nothing new"
        logger.info(f"Backtrack {attempt + 1}: missing {missing!r}, adding {added}")
        notes += f"\n\nMissing: {missing}. Also checking: {titles}."
        # Put new sections first so they win if the context has to be trimmed.
        node_list = added + node_list
        if not added:
            break

    answer, citations, tokens = await stage2_answer_generation(
        question, node_list, index, api_key, model, temperature, max_tokens,
        citation_style, can_backtrack=False
    )
    return answer, citations, total_tokens + tokens, node_list, notes

async def stage2_answer_generation(
    question: str,
    node_list: List[str],
    index: TreeIndex,
    api_key: str,
    model: str,
    temperature: float,
    max_tokens: int,
    citation_style: str,
    can_backtrack: bool = False
) -> tuple[str, List[Dict[str, Any]], Counter]:
    """
    Stage 2: Answer Generation (PageIndex approach)
    Retrieve text from selected nodes and generate answer
    Returns: (answer, citations, tokens_used)
    """
    logger.info(f"Stage 2: Answer generation from {len(node_list)} nodes")

    relevant_content, used_nodes = index.context(node_list, question, CONTEXT_MAX_TOKENS)

    if not relevant_content:
        logger.warning("No text content found in selected nodes")
        return "I couldn't find relevant content to answer this question.", [], Counter()

    citations = []
    for node_id in used_nodes:
        node = index.nodes[node_id]
        citations.append({
            "node_id": node_id,
            "section": node.get("title", "Untitled"),
            "start_page": node.get("start_index") or node.get("start_page", "?"),
            "end_page": node.get("end_index") or node.get("end_page", "?")
        })

    if can_backtrack:
        nearby = "\n".join(
            f"[{n}] {index.nodes[n].get('title', 'Untitled')} ({why})"
            for n, why in index.related(node_list)
        )
        missing_instruction = f"""If the context lacks information needed to answer, do not answer. Reply with only this JSON:
  {{"insufficient": true, "missing": "<what is missing>", "node_ids": ["<sections to read next>"], "search_terms": ["<exact words to look up in the document>"]}}
  Related sections you can ask for:
{nearby}"""
    else:
        missing_instruction = "If the context doesn't contain enough information to answer, say so clearly"

    # Create answer prompt (PageIndex approach)
    if citation_style == "inline":
        citation_instruction = """When referencing information, cite the specific pages where it appears.
- The context contains <physical_index_X> tags marking each page
- Cite as: (pages X-Y) or (page X) based on which physical_index tags contain the information
- Example: "Risk factors include obesity and age over 55 (pages 7-9)"
- Use the most specific page range possible"""
    elif citation_style == "footnote":
        citation_instruction = """When referencing information, add footnote citations with specific page numbers.
- The context contains <physical_index_X> tags marking each page
- Add footnotes like [1], [2] at the end of sentences
- List sources at the end with specific pages based on physical_index tags"""
    else:
        citation_instruction = "Provide a clear answer based on the context."

    answer_prompt = f"""Answer the question based on the context provided below.

Question: {question}

Context:
{relevant_content}

Instructions:
- Answer the question based ONLY on the provided context
- Use markdown formatting for structure:
  * Use numbered lists (1. 2. 3.) or bullet points (-, *) for multiple items
  * Use **bold** for important terms or headings
  * Use proper line breaks between sections
  * Use indentation for sub-items
- Keep your answer well-structured and easy to scan
- {citation_instruction}
- {missing_instruction}

Example format:
[For lists] The types include:

1. **First Type**: Description here (page X)
   - Sub-point A
   - Sub-point B

2. **Second Type**: Description here (page Y)

[For explanations] [Topic] is [definition]. Key points include:

- **Point 1**: Details (page X)
- **Point 2**: Details (page Y)

Answer:"""

    # Call LLM
    answer, tokens = await call_llm(answer_prompt, api_key, model, temperature=temperature, max_tokens=max_tokens)

    logger.info(f"Generated answer ({tokens.total()} tokens)")
    return answer, citations, tokens

# API Endpoints
@app.get("/")
async def root():
    return {"service": "Query Service", "status": "running"}

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "query-service",
        "port": 8003,
        "version": "1.0.0"
    }

@app.post("/query", response_model=QueryResponse)
async def query_document(request: QueryRequest):
    """
    PageIndex-style two-stage retrieval:
    Stage 1: Tree search - LLM picks relevant nodes, combined with exact keyword matches
    Stage 2: Answer generation - answers from node text, or backtracks to more sections
    """
    logger.info(f"Processing query for document {request.document_id}: {request.question}")

    try:
        # Get configuration
        model_config = await get_model_config()
        query_settings = await get_query_settings()

        model = model_config.get("model", "gpt-4o-2024-11-20")
        temperature = model_config.get("temperature", 0.7)
        max_tokens = model_config.get("max_tokens", 3000)
        citation_style = query_settings.get("citation_style", "inline")
        max_added_nodes = query_settings.get("max_context_nodes", 5)

        # Get tree structure
        tree_data = await get_tree_from_storage(request.document_id)
        tree = tree_data.get("tree_data", {})

        if not tree:
            raise HTTPException(status_code=404, detail="No tree structure found for document")

        # Check cache. Re-indexing creates a new tree id, so old answers are not reused.
        if request.use_cache:
            cache_key = generate_cache_key(
                request.question, request.document_id, tree_data.get("id"), request.include_citations,
                model, temperature, max_tokens, citation_style, max_added_nodes
            )
            cached_result = await check_cache(cache_key)
            if cached_result:
                logger.info("Returning cached result")
                return QueryResponse(**{**cached_result, "cached": True, "tokens_used": 0, "cost": 0.0})

        api_key = await get_api_key()
        index = await get_tree_index(tree_data)

        # Stage 1: Tree search with keyword hints
        node_list, thinking, tokens_stage1 = await stage1_tree_search(
            question=request.question,
            index=index,
            api_key=api_key,
            model=model
        )

        # Stage 2: Answer generation, reading more sections if needed
        answer, citations, tokens_stage2, node_list, notes = await retrieve_and_answer(
            question=request.question,
            node_list=node_list,
            index=index,
            api_key=api_key,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            citation_style=citation_style if request.include_citations else "none",
            max_added_nodes=max_added_nodes
        )
        thinking += notes

        # Calculate total tokens and cost
        tokens = tokens_stage1 + tokens_stage2
        total_tokens = tokens.total()
        cost = calculate_cost(tokens, model)

        # Prepare response
        result = QueryResponse(
            question=request.question,
            answer=answer,
            citations=citations if request.include_citations else [],
            tokens_used=total_tokens,
            cost=cost,
            cached=False,
            relevant_nodes=node_list,
            thinking=thinking
        )

        # Cache the result
        if request.use_cache:
            cache_ttl = query_settings.get("cache_ttl_hours", 24) * 3600
            await store_in_cache(cache_key, result.model_dump(), ttl=cache_ttl)

        logger.info(f"Query completed: {total_tokens} tokens, ${cost}")
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Query processing failed: {e}")
        raise HTTPException(status_code=500, detail=f"Query processing failed: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
