"""Settings for adding documents from Google Drive"""
import os

from fastapi import APIRouter

router = APIRouter(prefix="/api/drive", tags=["drive"])

# Google lets every visitor see both, and accepts them only from the sites listed in the Google Cloud project
CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
API_KEY = os.getenv("GOOGLE_API_KEY", "").strip()


@router.get("/config")
async def drive_config():
    """What the browser needs to open Google's file picker. Null when it is not set up."""
    return {"client_id": CLIENT_ID, "api_key": API_KEY} if CLIENT_ID and API_KEY else None
