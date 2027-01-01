"""Database initialization and helpers"""
import sqlite3

import config

def init_db():
    """Initialize database tables"""
    conn = sqlite3.connect('data/settings.db')
    # Earlier versions saved the OpenAI key here. Remove that copy once .env has one.
    if config.OPENAI_API_KEY:
        conn.execute("DROP TABLE IF EXISTS api_keys")
    conn.execute('''
        CREATE TABLE IF NOT EXISTS configurations (
            category TEXT PRIMARY KEY,
            settings TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS usage_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            queries_count INTEGER DEFAULT 0,
            tokens_used INTEGER DEFAULT 0,
            cost REAL DEFAULT 0.0,
            cache_hits INTEGER DEFAULT 0
        )
    ''')
    conn.commit()
    conn.close()
