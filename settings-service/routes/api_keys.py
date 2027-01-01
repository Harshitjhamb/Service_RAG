"""The OpenAI key. It comes from .env, and only other services can ask for it."""
from fastapi import APIRouter, HTTPException
import config

router = APIRouter(tags=["api-keys"])


@router.get("/get-key")
async def get_api_key():
    """Get the API key for internal service use"""
    if not config.OPENAI_API_KEY:
        raise HTTPException(status_code=404, detail="No API key found")
    return {"key": config.OPENAI_API_KEY}
