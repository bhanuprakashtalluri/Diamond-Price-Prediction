import io
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import psycopg2
import pytest
from psycopg2 import sql
from psycopg2.extensions import make_dsn

from app import create_app
from db import get_db


PASSWORD = "test-password-123"
SETUP_TOKEN = "private-setup-token"
SAMPLE = Path(__file__).resolve().parents[1] / "static" / "sample_diamonds.csv"


@pytest.fixture
def postgres_app(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database.")
    schema = "test_" + uuid.uuid4().hex
    with psycopg2.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        database_dsn = make_dsn(database_url, options=f"-csearch_path={schema}")
        application = create_app({
            "TESTING": True,
            "DATABASE_URL": database_dsn,
            "SECRET_KEY": "test-only-secret",
            "ADMIN_SETUP_TOKEN": SETUP_TOKEN,
            "VERCEL": True,
            "MAX_CONTENT_LENGTH": 4_000_000,
            "WTF_CSRF_ENABLED": False,
        })
        monkeypatch.setattr("app.get_usd_to_inr_rate", lambda: 83.0)
        yield application
    finally:
        with psycopg2.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_postgres_setup_training_predictions_and_restart(postgres_app):
    client = postgres_app.test_client()
    admin = {
        "username": "admin", "email": "admin@example.com",
        "password": PASSWORD, "confirm_password": PASSWORD,
    }
    response = client.post("/setup-admin", data={**admin, "setup_token": "wrong"})
    assert b"Invalid administrator setup token" in response.data
    with postgres_app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert client.post("/setup-admin", data={**admin, "setup_token": SETUP_TOKEN}).status_code == 302
    assert client.get("/setup-admin").status_code == 404
    assert client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code == 302
    response = client.post(
        "/admin",
        data={"mode": "replace", "csv_file": (io.BytesIO(SAMPLE.read_bytes()), "data.csv")},
        content_type="multipart/form-data", follow_redirects=True,
    )
    assert b"Model v1 trained" in response.data
    response = client.post(
        "/admin",
        data={"mode": "replace", "csv_file": (io.BytesIO(b"bad\n"), "bad.csv")},
        content_type="multipart/form-data", follow_redirects=True,
    )
    assert b"Missing CSV columns" in response.data
    with postgres_app.app_context():
        assert get_db().execute("SELECT version FROM active_model WHERE id = 1").fetchone()[0] == 1
    single_row = (b"\n".join(SAMPLE.read_bytes().splitlines()[:2]) + b"\n").replace(b",850,", b",851,")
    response = client.post(
        "/admin",
        data={"mode": "append", "csv_file": (io.BytesIO(single_row), "append.csv")},
        content_type="multipart/form-data", follow_redirects=True,
    )
    assert b"Model v2 trained" in response.data
    response = client.post("/predict", data={
        "carat": "1.0", "cut": "Ideal", "color": "G", "clarity": "VS2",
        "depth": "61.5", "table": "57", "x": "6.4", "y": "6.4", "z": "3.9",
    })
    assert response.status_code == 302
    for path in ("/dashboard", "/profile", "/admin/insights", "/admin/analytics", "/admin/database",
                 "/admin/database?view=updates", "/export-predictions"):
        assert client.get(path).status_code == 200
    restarted = create_app(dict(postgres_app.config))
    with restarted.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 1
        assert get_db().execute("SELECT version FROM active_model WHERE id = 1").fetchone()[0] == 2


def test_postgres_concurrent_first_admin(postgres_app):
    barrier = Barrier(2)

    def create_admin(username):
        client = postgres_app.test_client()
        barrier.wait()
        return client.post("/setup-admin", data={
            "username": username, "password": PASSWORD,
            "confirm_password": PASSWORD, "setup_token": SETUP_TOKEN,
        }).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(create_admin, ("first-admin", "second-admin")))
    assert sorted(statuses) == [302, 404]
    with postgres_app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users WHERE is_admin = 1").fetchone()[0] == 1
