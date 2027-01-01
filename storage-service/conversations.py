from fastapi import APIRouter, HTTPException
import json
import time

from models import MessageCreate, ConversationCreate
from database import get_db_connection

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("")
async def create_conversation(conv: ConversationCreate):
    """Create a new conversation"""
    # Auto-generate conversation ID
    conv_id = str(int(time.time() * 1000))  # Timestamp-based ID

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute('''
        INSERT INTO conversations (id, owner_id, title, doc_id)
        VALUES (?, ?, ?, ?)
    ''', (conv_id, conv.owner_id, conv.title, conv.doc_id))

    conn.commit()

    # Get the created conversation
    result = cursor.execute('''
        SELECT id, title, doc_id, created_at, updated_at
        FROM conversations
        WHERE id = ?
    ''', (conv_id,)).fetchone()

    conn.close()

    return {
        "id": int(result[0]),
        "title": result[1],
        "doc_id": result[2],
        "created_at": result[3],
        "updated_at": result[4]
    }


@router.get("")
async def list_conversations(owner_id: int):
    """List one user's conversations that have messages, latest first"""
    conn = get_db_connection()
    cursor = conn.cursor()

    results = cursor.execute('''
        SELECT id, title, doc_id, created_at, updated_at
        FROM conversations
        WHERE owner_id = ? AND EXISTS (SELECT 1 FROM messages WHERE conversation_id = conversations.id)
        ORDER BY updated_at DESC, id DESC
    ''', (owner_id,)).fetchall()

    conn.close()

    conversations = []
    for row in results:
        conversations.append({
            "id": int(row[0]),
            "title": row[1],
            "doc_id": row[2],
            "created_at": row[3],
            "updated_at": row[4]
        })

    return {"conversations": conversations}


@router.get("/{conv_id}")
async def get_conversation(conv_id: str):
    """Get conversation with messages"""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get conversation
    conv = cursor.execute('''
        SELECT id, title, doc_id, created_at, updated_at, owner_id
        FROM conversations
        WHERE id = ?
    ''', (conv_id,)).fetchone()

    if not conv:
        conn.close()
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Get messages
    messages = cursor.execute('''
        SELECT id, role, content, tokens, cost, created_at, metadata
        FROM messages
        WHERE conversation_id = ?
        ORDER BY id
    ''', (conv_id,)).fetchall()

    conn.close()

    return {
        "id": int(conv[0]),
        "title": conv[1],
        "doc_id": conv[2],
        "created_at": conv[3],
        "updated_at": conv[4],
        "owner_id": conv[5],
        "messages": [
            {
                "id": msg[0],
                "role": msg[1],
                "content": msg[2],
                "tokens": msg[3],
                "cost": msg[4],
                "created_at": msg[5],
                "metadata": json.loads(msg[6]) if msg[6] else None
            }
            for msg in messages
        ]
    }


@router.post("/{conv_id}/messages")
async def add_message(conv_id: str, msg: MessageCreate):
    """Add a message to conversation"""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Move the conversation to the top and remember its latest document
    cursor.execute('''
        UPDATE conversations
        SET updated_at = CURRENT_TIMESTAMP, doc_id = COALESCE(?, doc_id)
        WHERE id = ?
    ''', (msg.doc_id, conv_id))
    if not cursor.rowcount:
        conn.close()
        raise HTTPException(status_code=404, detail="Conversation not found")

    cursor.execute('''
        INSERT INTO messages (conversation_id, role, content, tokens, cost, metadata)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (conv_id, msg.role, msg.content, msg.tokens, msg.cost,
          json.dumps(msg.metadata) if msg.metadata else None))

    msg_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return {"id": msg_id, "message": "Message added successfully"}


@router.delete("/{conv_id}")
async def delete_conversation(conv_id: str):
    """Delete conversation and messages"""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
    cursor.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))

    conn.commit()
    conn.close()

    return {"message": "Conversation deleted successfully"}
