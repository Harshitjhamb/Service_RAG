"""Query event handler with streaming support"""
import logging
import httpx
import asyncio
from config import QUERY_SERVICE, STORAGE_SERVICE
from session import current_user, owner_of

logger = logging.getLogger(__name__)


async def save_message(conversation_id, **message):
    """Add a message to the chat history. Returns its id, or None if that failed."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{STORAGE_SERVICE}/conversations/{conversation_id}/messages", json=message
            )
            response.raise_for_status()
            return response.json()["id"]
    except httpx.HTTPError as e:
        logger.error(f"Failed to save a message in conversation {conversation_id}: {e}")
        return None


async def handle_query(sio, sid, data):
    """
    Handle query requests with streaming responses
    data = {
        "question": "...",
        "document_id": 123,
        "conversation_id": 456,
        "use_cache": true,
        "include_citations": true
    }
    """
    logger.info(f"Query from {sid}")

    try:
        # A connection can outlive its login
        session = await sio.get_session(sid)
        user = await current_user(session.get("token", ""))
        if user is None:
            await sio.emit('auth:expired', {}, to=sid)
            await sio.disconnect(sid)
            return

        # Validate data
        if not data.get("question"):
            await sio.emit('error', {
                'message': 'Question is required'
            }, to=sid)
            return

        if not data.get("document_id"):
            await sio.emit('error', {
                'message': 'Document ID is required'
            }, to=sid)
            return

        if not data.get("conversation_id"):
            await sio.emit('error', {
                'message': 'Conversation ID is required'
            }, to=sid)
            return

        document_id, conversation_id = int(data["document_id"]), int(data["conversation_id"])
        for kind, item_id in (("documents", document_id), ("conversations", conversation_id)):
            if await owner_of(kind, item_id) != user["id"]:
                await sio.emit('query:error', {
                    'message': f'This {kind[:-1]} was not found.',
                    'conversation_id': conversation_id
                }, to=sid)
                return

        await save_message(
            conversation_id, role="user", content=data["question"], doc_id=document_id
        )

        # Emit query started
        await sio.emit('query:started', {
            'question': data["question"],
            'conversation_id': conversation_id
        }, to=sid)

        # Call query service
        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(
                f"{QUERY_SERVICE}/query",
                json={
                    "question": data["question"],
                    "document_id": document_id,
                    "user_id": user["id"],
                    "use_cache": data.get("use_cache", True),
                    "include_citations": data.get("include_citations", True)
                }
            )

            if response.status_code == 200:
                result = response.json()
                answer_text = result["answer"]

                # Save before streaming, so closing the page does not lose the answer
                metadata = {
                    'citations': result.get("citations", []),
                    'cached': result.get("cached", False),
                    'relevant_nodes': result.get("relevant_nodes", [])
                }
                message_id = await save_message(
                    conversation_id, role="assistant", content=answer_text,
                    tokens=result["tokens_used"], cost=result["cost"], metadata=metadata
                )

                # Stream thinking process character by character
                if result.get("thinking"):
                    thinking_text = result.get("thinking", "")
                    for i in range(0, len(thinking_text), 3):  # Stream 3 chars at a time
                        chunk = thinking_text[i:i+3]
                        await sio.emit('query:thinking_stream', {
                            'chunk': chunk,
                            'conversation_id': conversation_id
                        }, to=sid)
                        await asyncio.sleep(0.01)  # 10ms delay between chunks

                # Emit node list after thinking completes
                if result.get("relevant_nodes"):
                    await sio.emit('query:nodes', {
                        'node_list': result.get("relevant_nodes", []),
                        'conversation_id': conversation_id
                    }, to=sid)
                    await asyncio.sleep(0.3)  # Brief pause before answer

                # Stream answer character by character
                for i in range(0, len(answer_text), 3):  # Stream 3 chars at a time
                    chunk = answer_text[i:i+3]
                    await sio.emit('query:answer_stream', {
                        'chunk': chunk,
                        'conversation_id': conversation_id
                    }, to=sid)
                    await asyncio.sleep(0.01)  # 10ms delay between chunks

                # Emit completion with metadata
                await sio.emit('query:answer_complete', {
                    **metadata,
                    'message_id': message_id,  # None if it could not be saved
                    'answer': answer_text,
                    'question': result["question"],
                    'tokens_used': result["tokens_used"],
                    'cost': result["cost"],
                    'conversation_id': conversation_id
                }, to=sid)

                # Emit completion
                await sio.emit('query:completed', {
                    'conversation_id': conversation_id,
                    'tokens_used': result["tokens_used"],
                    'cost': result["cost"]
                }, to=sid)

            else:
                error_detail = response.json().get("detail", "Query failed")
                await sio.emit('query:error', {
                    'message': error_detail,
                    'conversation_id': conversation_id
                }, to=sid)

    except Exception as e:
        logger.error(f"Query handling error: {e}")
        await sio.emit('query:error', {
            'message': str(e),
            'conversation_id': data.get("conversation_id")
        }, to=sid)
