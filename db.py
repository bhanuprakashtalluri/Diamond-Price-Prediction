"""SQLite database initialization and management for local development."""

import sqlite3
from pathlib import Path
from flask import current_app, g

from postgres_db import PostgresConnection, init_postgres

DEFAULT_DATABASE_PATH = Path(__file__).parent / "instance" / "diamonds.sqlite"


def get_db():
    """Get database connection."""
    if "db" not in g:
        database_url = current_app.config.get("DATABASE_URL")
        if database_url:
            g.db = PostgresConnection(database_url)
        else:
            database = current_app.config.get("DATABASE") if current_app else str(DEFAULT_DATABASE_PATH)
            g.db = sqlite3.connect(str(database))
            g.db.row_factory = sqlite3.Row
    return g.db


def close_db(e=None):
    """Close database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Initialize SQLite database with schema."""
    if current_app.config.get("DATABASE_URL"):
        init_postgres(get_db())
        return
    database = current_app.config.get("DATABASE") if current_app else str(DEFAULT_DATABASE_PATH)
    Path(database).parent.mkdir(parents=True, exist_ok=True)

    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        _init_schema(db)


def begin_write(db):
    if isinstance(db, PostgresConnection):
        db.execute("SELECT pg_advisory_xact_lock(1297108302)")
    else:
        db.execute("BEGIN IMMEDIATE")


def json_value(name):
    if name not in ("carat", "cut", "color", "clarity"):
        raise ValueError(f"Unsupported JSON field: {name}")
    if current_app.config.get("DATABASE_URL"):
        value = f"(specifications::jsonb ->> '{name}')"
        return f"CAST({value} AS DOUBLE PRECISION)" if name == "carat" else value
    return f"json_extract(specifications, '$.{name}')"


def utc_date():
    if current_app.config.get("DATABASE_URL"):
        return "to_char(created_at::timestamptz AT TIME ZONE 'UTC', 'YYYY-MM-DD')"
    return "date(created_at)"


def _ensure_table(db, name, schema, legacy_values, nullable=()):
    """Rebuild legacy tables to retain current defaults and nullable constraints."""
    db.execute(schema)
    columns = {row["name"]: row for row in db.execute(f'PRAGMA table_info("{name}")')}
    if all(column in columns for column in legacy_values) and not any(
        columns[column]["notnull"] for column in nullable
    ):
        return

    replacement = f"{name}_upgrade"
    db.execute(schema.replace(
        f"CREATE TABLE IF NOT EXISTS {name}", f'CREATE TABLE "{replacement}"', 1
    ))
    new_columns = [
        row["name"] for row in db.execute(f'PRAGMA table_info("{replacement}")')
    ]
    destinations = ", ".join(f'"{column}"' for column in new_columns)
    sources = ", ".join(
        f'"{column}"' if column in columns else legacy_values.get(column, "NULL")
        for column in new_columns
    )
    sequence = db.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
    db.execute(
        f'INSERT INTO "{replacement}" ({destinations}) SELECT {sources} FROM "{name}"'
    )
    db.execute(f'DROP TABLE "{name}"')
    db.execute(f'ALTER TABLE "{replacement}" RENAME TO "{name}"')
    if sequence:
        db.execute(
            "UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = ?",
            (sequence["seq"], name),
        )


def _init_schema(db):
    cursor = db.cursor()

    for table_name in ("diamonds", "predictions"):
        columns = {
            row["name"] for row in cursor.execute(f'PRAGMA table_info("{table_name}")')
        }
        if "table_pct" in columns and "table" not in columns:
            cursor.execute(f'ALTER TABLE "{table_name}" RENAME COLUMN table_pct TO "table"')

    # Create users table
    _ensure_table(db, "users", """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """, {
        "password_hash": "password",
        "email": (
            "CASE WHEN instr(username, '@') > 0 THEN lower(username) "
            "ELSE lower(username) || '@local.example' END"
        ),
    })
    cursor.execute(
        """
        UPDATE users
        SET email = CASE
            WHEN instr(username, '@') > 0 THEN lower(username)
            ELSE lower(username) || '@local.example'
        END
        WHERE email IS NULL OR email = ''
        """
    )

    # Create diamonds table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS diamonds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_by INTEGER,
            carat REAL,
            cut TEXT,
            color TEXT,
            clarity TEXT,
            depth REAL,
            "table" REAL,
            price REAL,
            x REAL,
            y REAL,
            z REAL,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (uploaded_by) REFERENCES users(id)
        )
    """)

    # Create predictions table
    _ensure_table(db, "predictions", """
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            carat REAL,
            cut TEXT,
            color TEXT,
            clarity TEXT,
            depth REAL,
            "table" REAL,
            x REAL,
            y REAL,
            z REAL,
            predicted_price REAL,
            specifications TEXT,
            price REAL,
            model_version INTEGER,
            predicted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """, {
        "specifications": (
            "json_object('carat', carat, 'cut', cut, 'color', color, 'clarity', clarity, "
            "'depth', depth, 'table', \"table\", 'x', x, 'y', y, 'z', z)"
        ),
        "price": "predicted_price",
        "model_version": "NULL",
        "created_at": "predicted_at",
    })

    # Create dataset_updates table (audit log for uploads)
    _ensure_table(db, "dataset_updates", """
        CREATE TABLE IF NOT EXISTS dataset_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            uploaded_by INTEGER,
            administrator TEXT,
            model_version TEXT,
            mode TEXT,
            filename TEXT,
            uploaded_rows INTEGER,
            invalid_rows INTEGER,
            duplicate_rows INTEGER,
            previous_rows INTEGER,
            training_rows INTEGER,
            original_rows INTEGER,
            cleaned_rows INTEGER,
            duplicates_removed INTEGER,
            invalid_rows_removed INTEGER,
            categories_normalized INTEGER,
            metrics TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (uploaded_by) REFERENCES users(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """, {
        "user_id": "uploaded_by",
        "administrator": "(SELECT username FROM users WHERE users.id = dataset_updates.uploaded_by)",
        "model_version": "NULL",
        "mode": "NULL",
        "filename": "NULL",
        "uploaded_rows": "original_rows",
        "invalid_rows": "invalid_rows_removed",
        "duplicate_rows": "duplicates_removed",
        "previous_rows": "NULL",
        "training_rows": "cleaned_rows",
        "metrics": "NULL",
        "created_at": "uploaded_at",
    })

    # Create login_events table (audit log for logins)
    _ensure_table(db, "login_events", """
        CREATE TABLE IF NOT EXISTS login_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            account TEXT,
            event TEXT,
            login_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ip_address TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """, {
        "account": "(SELECT username FROM users WHERE users.id = login_events.user_id)",
        "event": "'legacy'",
        "ip_address": "NULL",
    }, nullable=("user_id",))

    # Create model_metrics table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS model_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_name TEXT,
            metric_value REAL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Create active_model table (stores current trained model)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS active_model (
            id INTEGER PRIMARY KEY,
            version INTEGER,
            model BLOB,
            row_count INTEGER,
            metrics TEXT,
            updated_at TIMESTAMP
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_user_id ON predictions(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_created_at ON predictions(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_model_version ON predictions(model_version)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_diamonds_uploaded_at ON diamonds(uploaded_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_login_events_user_id ON login_events(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_login_events_login_time ON login_events(login_time)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_dataset_updates_created_at ON dataset_updates(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_dataset_updates_model_version ON dataset_updates(model_version)")
