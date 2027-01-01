"""Keeps OpenAI costs within the daily limits. query-service/ and tree-service/ have the same copy of this file."""
from collections import Counter
from contextlib import asynccontextmanager
from contextvars import ContextVar
import logging
import os

from fastapi import HTTPException
import httpx

logger = logging.getLogger(__name__)

SETTINGS_SERVICE = os.getenv("SETTINGS_SERVICE_URL", "http://settings-service:8007")

# Dollars per million tokens
PRICES = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt5": {"input": 1.25, "output": 10.00},
    "gpt5-mini": {"input": 0.25, "output": 2.00},
    "gpt5-nano": {"input": 0.05, "output": 0.40},
}

user_id: ContextVar[int] = ContextVar("user_id")  # whose request this is


def calculate_cost(tokens: Counter, model: str) -> float:
    """Calculate cost from input and output tokens"""
    prices = PRICES.get(model, PRICES["gpt-4o"])
    return round(sum(tokens[kind] / 1_000_000 * price for kind, price in prices.items()), 6)


async def report(event: str, **details) -> None:
    """Tell the settings service, which refuses what goes over a limit"""
    async with httpx.AsyncClient(timeout=10.0) as client:
        reply = await client.post(f"{SETTINGS_SERVICE}/usage/{event}", json={"user_id": user_id.get(), **details})
    if reply.status_code == 429:
        raise HTTPException(status_code=429, detail=reply.json()["detail"])
    reply.raise_for_status()


@asynccontextmanager
async def paid_call(prompt: str, model: str):
    """
    Goes around every OpenAI call. Add the tokens it used to the counter you get.
    The prompt counts from the start, so that many calls at once cannot slip past the budget.
    """
    expected = calculate_cost(Counter(input=len(prompt) // 4), model)
    await report("start", cost=expected)
    tokens = Counter()
    try:
        yield tokens
    finally:
        try:
            await report("finish", cost=calculate_cost(tokens, model) - expected)
        except httpx.HTTPError as e:
            logger.error(f"Could not record what a call cost: {e}")
