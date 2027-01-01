"""What everyone asks and costs per day, and the daily limits from .env"""
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3

from fastapi import APIRouter, HTTPException

import config
from models import Question, Spending

router = APIRouter(prefix="/usage", tags=["usage"])


@contextmanager
def today():
    """Today's usage. Only one request at a time can use it, so two cannot both take the last question."""
    conn = sqlite3.connect('data/settings.db', isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn, datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn.execute("COMMIT")
    finally:
        conn.close()


def add(conn, day, user_id, questions=0, cost=0.0):
    conn.execute('''
        INSERT INTO usage (day, user_id, questions, cost) VALUES (?, ?, ?, ?)
        ON CONFLICT (day, user_id) DO UPDATE SET questions = questions + excluded.questions, cost = cost + excluded.cost
    ''', (day, user_id, questions, cost))


@router.post("/question")
def count_question(question: Question):
    """Count a question, or refuse it if the user has reached the daily limit"""
    with today() as (conn, day):
        row = conn.execute("SELECT questions FROM usage WHERE day = ? AND user_id = ?", (day, question.user_id)).fetchone()
        if config.DAILY_QUESTIONS and row and row[0] >= config.DAILY_QUESTIONS:
            limit = "1 question" if config.DAILY_QUESTIONS == 1 else f"{config.DAILY_QUESTIONS} questions"
            raise HTTPException(
                status_code=429, detail=f"You have reached today's limit of {limit}. You can ask more tomorrow."
            )
        add(conn, day, question.user_id, questions=1)


@router.post("/start")
def start_paid_call(spending: Spending):
    """Add the expected cost of an OpenAI call, or refuse the call if today's budget is used up"""
    with today() as (conn, day):
        spent = conn.execute("SELECT TOTAL(cost) FROM usage WHERE day = ?", (day,)).fetchone()[0]
        if config.DAILY_BUDGET and spent >= config.DAILY_BUDGET:
            raise HTTPException(status_code=429, detail="This site has used up its AI budget for today. Please try again tomorrow.")
        add(conn, day, spending.user_id, cost=spending.cost)


@router.post("/finish")
def finish_paid_call(spending: Spending):
    """Add the difference between the real cost of a call and the expected one"""
    with today() as (conn, day):
        add(conn, day, spending.user_id, cost=spending.cost)


@router.get("/current-month")
def get_current_month_usage():
    with today() as (conn, day):
        questions, cost = conn.execute(
            "SELECT TOTAL(questions), TOTAL(cost) FROM usage WHERE day LIKE ?", (f"{day[:7]}%",)
        ).fetchone()
    return {"total_queries": int(questions), "total_cost": round(cost, 2)}
