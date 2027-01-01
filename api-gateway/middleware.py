"""
Middleware for API Gateway
"""
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
import httpx
import logging
import time
from typing import Callable

from dependencies import ALLOWED_ORIGINS, current_user

logger = logging.getLogger(__name__)

PUBLIC_PATHS = ("/", "/health")
PUBLIC_PREFIX = "/api/auth/"


class AuthMiddleware(BaseHTTPMiddleware):
    """Everything needs a login unless it is listed above, so new routes are protected by default"""
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Other websites must not be able to act through the user's browser.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in ALLOWED_ORIGINS:
            return JSONResponse(status_code=403, content={"detail": "Requests from this site are not allowed."})

        path = request.url.path
        if path not in PUBLIC_PATHS and not path.startswith(PUBLIC_PREFIX):
            try:
                user = await current_user(request)
            except httpx.HTTPError as e:
                logger.error(f"Could not check the login session: {e}")
                return JSONResponse(status_code=503, content={"detail": "Login is unavailable right now. Try again in a moment."})
            if user is None:
                return JSONResponse(status_code=401, content={"detail": "Please log in."})
            request.state.user = user
        return await call_next(request)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log all requests and responses with timing information"""
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Generate request ID
        request_id = f"{int(time.time() * 1000)}"
        # Log request
        logger.info(
            f"[{request_id}] {request.method} {request.url.path} - "
            f"Client: {request.client.host if request.client else 'unknown'}"
        )

        # Time the request
        start_time = time.time()

        try:
            response = await call_next(request)
            process_time = time.time() - start_time

            # Log response
            logger.info(
                f"[{request_id}] Completed in {process_time:.3f}s - "
                f"Status: {response.status_code}"
            )

            # Add timing header
            response.headers["X-Process-Time"] = str(process_time)
            response.headers["X-Request-ID"] = request_id

            return response

        except Exception as e:
            process_time = time.time() - start_time
            logger.error(
                f"[{request_id}] Failed after {process_time:.3f}s - "
                f"Error: {str(e)}"
            )
            raise


class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    """Global error handling with graceful fallbacks"""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        try:
            return await call_next(request)
        except Exception as e:
            logger.error(f"Unhandled error: {str(e)}", exc_info=True)

            # Return graceful error response
            from fastapi.responses import JSONResponse
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "message": str(e),
                    "type": type(e).__name__
                }
            )
