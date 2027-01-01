"""Values from .env"""
import os

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
SIGNUP_CODE = os.getenv("SIGNUP_CODE", "").strip()  # when set, only people who know it can sign up
