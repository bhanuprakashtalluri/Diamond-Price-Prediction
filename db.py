"""SQLite database initialization and management for local development."""

import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).parent / "instance" / "diamonds.sqlite"


def get_db():
    """Get database connection."""
    db = sqlite3.connect(str(DATABASE_PATH))
    db.row_factory = sqlite3.Row
    return db


def close_db(e=None):
    """Close database connection."""
    pass


def init_db():
    """Initialize SQLite database with schema."""
    DATABASE_PATH.parent.mkdir(exist_ok=True)
    
    db = get_db()
    cursor = db.cursor()
    
    # Create users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Create diamonds table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS diamonds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_by INTEGER NOT NULL,
            carat REAL,
            cut TEXT,
            color TEXT,
            clarity TEXT,
            depth REAL,
            table_pct REAL,
            price REAL,
            x REAL,
            y REAL,
            z REAL,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (uploaded_by) REFERENCES users(id)
        )
    """)
    
    # Create predictions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            carat REAL,
            cut TEXT,
            color TEXT,
            clarity TEXT,
            depth REAL,
            table_pct REAL,
            x REAL,
            y REAL,
            z REAL,
            predicted_price REAL,
            predicted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    
    # Create dataset_updates table (audit log for uploads)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dataset_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_by INTEGER NOT NULL,
            original_rows INTEGER,
            cleaned_rows INTEGER,
            duplicates_removed INTEGER,
            invalid_rows_removed INTEGER,
            categories_normalized INTEGER,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (uploaded_by) REFERENCES users(id)
        )
    """)
    
    # Create login_events table (audit log for logins)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS login_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            login_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ip_address TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    
    # Create model_metrics table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS model_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_name TEXT,
            metric_value REAL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    db.commit()
    db.close()
