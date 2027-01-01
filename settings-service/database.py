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
        CREATE TABLE IF NOT EXISTS usage (
            day TEXT,
            user_id INTEGER,
            questions INTEGER NOT NULL,
            cost REAL NOT NULL,
            PRIMARY KEY (day, user_id)
        )
    ''')
    conn.commit()
    conn.close()
