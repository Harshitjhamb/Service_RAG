"""Values from .env"""
import os

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
SIGNUP_CODE = os.getenv("SIGNUP_CODE", "").strip()  # when set, only people who know it can sign up
# Daily limits. Without a value, or with 0, there is no limit.
DAILY_QUESTIONS = int(os.getenv("DAILY_QUESTIONS") or 0)  # for each user
DAILY_BUDGET = float(os.getenv("DAILY_BUDGET") or 0)  # for everyone together, in dollars
