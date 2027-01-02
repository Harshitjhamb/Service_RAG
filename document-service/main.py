from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Optional
import asyncio
import pymupdf
import httpx
import os
import shutil
import threading
import uuid

from pages import find_passages, release_memory, render_page

app = FastAPI(title="Document Service", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STORAGE_SERVICE_URL = os.getenv("STORAGE_SERVICE_URL", "http://storage-service:8005")
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# MuPDF is not thread-safe, and extraction runs in worker threads
_mupdf_lock = threading.Lock()

@contextmanager
def open_pdf(file_path: str) -> Iterator[pymupdf.Document]:
    with _mupdf_lock:
        try:
            with pymupdf.open(file_path, filetype="pdf") as doc:
                yield doc
        finally:
            release_memory()

def extract_page_texts(file_path: str) -> list[str]:
    """Extract the plain text of every page"""
    with open_pdf(file_path) as doc:
        return [page.get_text() for page in doc]

def extract_single_page(file_path: str, page_num: int) -> Optional[str]:
    """Extract one page (1-based), or None if it does not exist"""
    with open_pdf(file_path) as doc:
        return doc[page_num - 1].get_text() if 1 <= page_num <= len(doc) else None

class ProcessedDocument(BaseModel):
    filename: str
    page_count: int
    total_chars: int
    estimated_tokens: int
    pages: list[dict]

class PassageSearch(BaseModel):
    text: str
    start: int
    end: int

@app.get("/")
async def root():
    return {"service": "Document Service", "status": "running"}

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "document-service",
        "port": 8001,
        "version": "1.0.0"
    }

@app.post("/upload")
async def upload_document(owner_id: int, file: UploadFile = File(...)):
    """Upload and process a user's PDF document"""
    if not file.filename.endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    # Save file
    file_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{file_id}.pdf")

    with open(file_path, "wb") as f:
        await asyncio.to_thread(shutil.copyfileobj, file.file, f)

    try:
        # Extract text from PDF, off the event loop so other requests keep flowing
        texts = await asyncio.to_thread(extract_page_texts, file_path)
        page_count = len(texts)
        total_chars = sum(len(text) for text in texts)

        # Estimate total tokens
        estimated_tokens = int(total_chars / 4)

        # Store document metadata in storage service
        async with httpx.AsyncClient() as client:
            storage_response = await client.post(
                f"{STORAGE_SERVICE_URL}/documents",
                json={
                    "owner_id": owner_id,
                    "filename": file.filename,
                    "file_path": file_path,
                    "size": os.path.getsize(file_path),
                    "page_count": page_count,
                    "status": "uploaded"
                }
            )

            if storage_response.status_code != 200:
                raise HTTPException(status_code=500, detail="Failed to store document metadata")

            doc_data = storage_response.json()
            doc_id = doc_data["id"]

        return {
            "doc_id": doc_id,
            "filename": file.filename,
            "page_count": page_count,
            "total_chars": total_chars,
            "estimated_tokens": estimated_tokens,
            "status": "processed",
            "message": "Document uploaded and processed successfully"
        }

    except Exception as e:
        # Clean up file on error
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Error processing PDF: {str(e)}")

async def find_pdf(doc_id: int) -> dict:
    """The stored details of a document, once its file is known to exist"""
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{STORAGE_SERVICE_URL}/documents/{doc_id}")

    if response.status_code != 200:
        raise HTTPException(status_code=404, detail="Document not found")

    doc_data = response.json()
    if not os.path.exists(doc_data["file_path"]):
        raise HTTPException(status_code=404, detail="PDF file not found")
    return doc_data

@app.get("/documents/{doc_id}/extract")
async def extract_document_text(doc_id: int):
    """Extract full text from document"""
    doc_data = await find_pdf(doc_id)
    texts = await asyncio.to_thread(extract_page_texts, doc_data["file_path"])
    pages = [
        {"page_number": i + 1, "text": text, "char_count": len(text)}
        for i, text in enumerate(texts)
    ]

    return {
        "doc_id": doc_id,
        "filename": doc_data["filename"],
        "page_count": len(pages),
        "pages": pages
    }

@app.get("/documents/{doc_id}/pages/{page_num}")
async def get_page_text(doc_id: int, page_num: int):
    """Get text from specific page"""
    doc_data = await find_pdf(doc_id)
    text = await asyncio.to_thread(extract_single_page, doc_data["file_path"], page_num)

    if text is None:
        raise HTTPException(status_code=400, detail="Invalid page number")

    return {
        "doc_id": doc_id,
        "page_number": page_num,
        "text": text,
        "char_count": len(text)
    }

async def read_pdf(doc_id: int, read: Callable[[pymupdf.Document], Any]) -> Any:
    """Opens the PDF of a document in a thread, and returns what read() makes of it"""
    def run(file_path: str) -> Any:
        with open_pdf(file_path) as doc:
            return read(doc)

    file_path = (await find_pdf(doc_id))["file_path"]
    try:
        return await asyncio.to_thread(run, file_path)
    except (pymupdf.FileDataError, pymupdf.mupdf.FzErrorBase):
        # Not a 500, which the gateway would take for an outage of this service
        raise HTTPException(status_code=422, detail="This part of the PDF is damaged")

@app.get("/documents/{doc_id}/pages/{page_num}/image")
async def get_page_image(doc_id: int, page_num: int, width: int = Query(1200, ge=100)):
    """A page as it looks in the PDF"""
    image = await read_pdf(doc_id, lambda pdf: render_page(pdf, page_num, width) if 1 <= page_num <= len(pdf) else None)
    if image is None:
        raise HTTPException(status_code=404, detail="This document has no such page")
    return Response(image, media_type="image/jpeg")

@app.post("/documents/{doc_id}/passages")
async def get_passages(doc_id: int, search: PassageSearch):
    """The lines on these pages that are closest to a text, such as an answer"""
    return {"passages": await read_pdf(doc_id, lambda pdf: find_passages(pdf, search.text, search.start, search.end))}
