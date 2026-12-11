import io
import json
import pickle
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pandas as pd
import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from db import get_db
from ml import FEATURES, DatasetValidationError, read_csv


PASSWORD = "test-password-123"
SAMPLE = Path(__file__).resolve().parents[1] / "static" / "sample_diamonds.csv"
SPECIFICATIONS = {
    "carat": "1.0", "cut": "Ideal", "color": "G", "clarity": "VS2",
    "depth": "61.5", "table": "57", "x": "6.4", "y": "6.4", "z": "3.9",
}


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.sqlite"),
        "SECRET_KEY": "test-only-key",
        "WTF_CSRF_ENABLED": False,
    })
    with application.app_context():
        connection = get_db()
        connection.execute(
            "INSERT INTO users (username, email, password_hash, is_admin) "
            "VALUES (?, ?, ?, 1)",
            ("admin", "admin@example.com", generate_password_hash(PASSWORD, method="pbkdf2:sha256")),
        )
        connection.commit()
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, username):
    return client.post("/register", data={
        "username": username, "password": PASSWORD, "confirm_password": PASSWORD,
        "is_admin": "1",
    })


def login(client, username="admin"):
    return client.post("/login", data={"username": username, "password": PASSWORD})


def upload(client, mode="replace", content=None):
    return client.post(
        "/admin",
        data={"mode": mode, "csv_file": (io.BytesIO(content or SAMPLE.read_bytes()), "data.csv")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def model_state(app):
    with app.app_context():
        row = get_db().execute("SELECT * FROM active_model").fetchone()
        count = get_db().execute("SELECT COUNT(*) FROM diamonds").fetchone()[0]
        return dict(row) if row else None, count


def test_admin_setup_token_required_when_configured(tmp_path):
    application = create_app({
        "TESTING": True,
        "DATABASE_URL": None,
        "DATABASE": str(tmp_path / "setup.sqlite"),
        "SECRET_KEY": "test-key",
        "ADMIN_SETUP_TOKEN": "private-token",
        "WTF_CSRF_ENABLED": False,
    })
    client = application.test_client()
    data = {"username": "admin", "password": PASSWORD, "confirm_password": PASSWORD}
    assert b"Invalid administrator setup token" in client.post(
        "/setup-admin", data={**data, "setup_token": "wrong"}
    ).data
    with application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert client.post("/setup-admin", data={**data, "setup_token": "private-token"}).status_code == 302
    assert client.get("/setup-admin").status_code == 404


def test_vercel_requires_database_url():
    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        create_app({"VERCEL": True, "DATABASE_URL": None})


def test_registration_login_and_admin_authorization(app, client):
    assert client.get("/predict").status_code == 302
    assert client.get("/admin").status_code == 302
    assert register(client, "buyer").status_code == 302
    duplicate = register(client, "BUYER")
    assert b"already taken" in duplicate.data
    with app.app_context():
        row = get_db().execute("SELECT * FROM users WHERE username = 'buyer'").fetchone()
        assert row["is_admin"] == 0
        assert row["password_hash"] != PASSWORD
    wrong = client.post("/login", data={"username": "buyer", "password": "wrong"})
    assert b"Invalid username or password" in wrong.data
    assert login(client, "buyer").status_code == 302
    assert client.get("/admin").status_code == 403
    assert upload(client).status_code == 403
    assert client.post("/logout").status_code == 302
    assert client.get("/predict").status_code == 302


def test_full_email_and_long_password_registration_and_login(app, client):
    email = "diamond.buyer.with.a.long.address@example.com"
    password = "long-test-password-" * 5
    response = client.post("/register", data={
        "username": email, "password": password, "confirm_password": password,
    })
    assert response.status_code == 302
    with app.app_context():
        row = get_db().execute("SELECT * FROM users WHERE username = ?", (email,)).fetchone()
        assert row is not None
        assert row["username"] == email
        assert row["is_admin"] == 0
    response = client.post("/login", data={"username": email.upper(), "password": password})
    assert response.status_code == 302
    assert response.location.endswith("/predict")
    assert email.encode() in client.get("/predict").data


@pytest.mark.parametrize("route", ["/register", "/setup-admin", "/admin/create-admin"])
@pytest.mark.parametrize("username,email", [
    ("new_buyer", "CLAIMED@example.com"),
    ("OWNER@example.com", "new@example.com"),
])
def test_account_creation_rejects_cross_identifier_collisions(app, client, route, username, email):
    with app.app_context():
        connection = get_db()
        if route == "/setup-admin":
            connection.execute("DELETE FROM users")
        connection.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("claimed@example.com", "owner@example.com",
             generate_password_hash(PASSWORD, method="pbkdf2:sha256")),
        )
        connection.commit()
        count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if route == "/admin/create-admin":
        login(client)
    response = client.post(route, data={
        "username": username, "email": email,
        "password": PASSWORD, "confirm_password": PASSWORD,
    })
    assert response.status_code == 200
    assert b"already taken" in response.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == count


@pytest.mark.parametrize("same_password", [False, True])
def test_existing_cross_identifier_collisions_do_not_select_wrong_account(app, client, same_password):
    second_password = PASSWORD if same_password else "different-test-password-456"
    with app.app_context():
        connection = get_db()
        connection.executemany(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            [
                ("alias@example.com", "first@example.com",
                 generate_password_hash(PASSWORD, method="pbkdf2:sha256")),
                ("buyer", "alias@example.com",
                 generate_password_hash(second_password, method="pbkdf2:sha256")),
            ],
        )
        buyer_id = connection.execute(
            "SELECT id FROM users WHERE username = 'buyer'"
        ).fetchone()[0]
        connection.commit()
    response = client.post("/login", data={
        "username": "ALIAS@example.com", "password": second_password,
    })
    if same_password:
        assert response.status_code == 200
        assert b"matches multiple accounts" in response.data
        with client.session_transaction() as session:
            assert "_user_id" not in session
        response = client.post("/login", data={
            "username": "buyer", "password": second_password,
        })
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["_user_id"] == str(buyer_id)


def test_account_fields_do_not_truncate_email(client):
    for route in ("/register", "/login"):
        page = client.get(route).data
        input_tag = re.search(rb'<input[^>]*id="username"[^>]*>', page).group()
        assert b'maxlength="254"' in input_tag
        assert b'autocomplete="username"' in input_tag
    assert b'autocomplete="current-password"' in client.get("/login").data
    assert b'autocomplete="new-password"' in client.get("/register").data


def test_registration_and_admin_forms_use_separate_username_labels(app, client):
    registration = client.get("/register").data
    assert b'<label for="username">Username</label>' in registration
    assert b'<label for="email">Email address</label>' in registration

    with app.app_context():
        get_db().execute("DELETE FROM users")
        get_db().commit()
    setup = client.get("/setup-admin").data
    assert b'<label for="username">Username</label>' in setup

    login = client.get("/login").data
    assert b'<label for="username">Username or email</label>' in login


@pytest.mark.parametrize("account", ["buyer@", "buyer@@example.com", "buyer example.com", "buyer@example"])
def test_invalid_account_identifier_is_rejected(app, client, account):
    response = register(client, account)
    assert response.status_code == 200
    assert b'role="alert"' in response.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_admin_replace_append_and_prediction_privacy(app, client):
    login(client)
    response = upload(client)
    assert response.status_code == 200
    assert b"Model v1 trained on 30 diamonds" in response.data
    assert model_state(app)[1] == 30
    assert b"Model v2 trained on 30 diamonds" in upload(client, "append").data
    assert model_state(app)[1] == 30
    assert json.loads(model_state(app)[0]["metrics"])["cleaning"]["existing_duplicates"] == 30
    client.post("/logout")
    register(client, "buyer")
    login(client, "buyer")
    response = client.post("/predict", data=SPECIFICATIONS, follow_redirects=True)
    assert b"Your latest estimate" in response.data
    with app.app_context():
        saved = dict(get_db().execute("SELECT * FROM predictions").fetchone())
        assert saved["price"] > 0
        assert saved["model_version"] == 2
        assert set(json.loads(saved["specifications"])) == set(FEATURES)
    client.post("/logout")
    register(client, "other_buyer")
    login(client, "other_buyer")
    assert b"No estimates yet" in client.get("/predict").data
    client.post("/logout")
    login(client)
    assert b"No estimates yet" in client.get("/predict").data
    assert b"Model v3 trained on 30 diamonds" in upload(client).data
    client.post("/logout")
    login(client, "buyer")
    assert b"v2" in client.get("/predict").data
    with app.app_context():
        after = dict(get_db().execute("SELECT * FROM predictions").fetchone())
        assert after == saved


@pytest.mark.parametrize("invalid_csv", [
    b"carat,price\n1,2000\n",
    b"carat,cut,color,clarity,depth,table,price,x,y,z\n1,Unknown,G,VS2,61,57,5000,6,6,4\n",
    b"\xff\xfeinvalid",
    b"\n",
])
def test_invalid_upload_keeps_existing_dataset_and_model(app, client, invalid_csv):
    login(client)
    upload(client)
    before = model_state(app)
    response = upload(client, content=invalid_csv)
    assert response.status_code == 200
    assert b'class="notice error"' in response.data
    assert model_state(app) == before


def test_training_failure_rolls_back(app, client, monkeypatch):
    login(client)
    upload(client)
    before = model_state(app)

    def fail_training(frame):
        raise ValueError("simulated training failure")

    monkeypatch.setattr("app.train_model", fail_training)
    response = upload(client, "append")
    assert response.status_code == 503
    assert b"previous dataset and model" in response.data
    assert model_state(app) == before
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM dataset_updates").fetchone()[0] == 1


def test_upload_cleans_rows_and_persists_summary(app, client):
    login(client)
    frame = pd.read_csv(SAMPLE)
    frame.loc[0, "cut"] = " ideal "
    frame.loc[1, "color"] = " e "
    frame.loc[2, "clarity"] = " vvs2 "
    frame.loc[3, "x"] = 0
    frame.loc[3, "z"] = 0
    frame.loc[4, "y"] = 58.9
    frame.loc[5, "z"] = 31.8
    frame.loc[6, "price"] = float("nan")
    frame.loc[7, "carat"] = float("inf")
    frame.loc[8, "cut"] = "Unknown"
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    frame["Unnamed: 0"] = range(len(frame))
    response = upload(client, content=frame.to_csv(index=False).encode())
    assert response.status_code == 200
    assert b"Model v1 trained on 24 diamonds" in response.data
    assert b"Last upload cleaning summary" in response.data
    assert b"6 invalid rows" in response.data
    assert b"1 duplicate rows" in response.data
    state, count = model_state(app)
    assert count == 24
    report = json.loads(state["metrics"])["cleaning"]
    assert report["uploaded_rows"] == 31
    assert report["valid_rows"] == 24
    assert report["invalid_rows"] == 6
    assert report["duplicate_rows"] == 1
    assert report["normalized_values"] == 4
    assert report["invalid_counts"]["x"] == 1
    assert report["invalid_counts"]["z"] == 2
    assert report["ignored_columns"] == ["unnamed: 0"]
    assert b"Last upload cleaning summary" in client.get("/admin").data
    assert client.post("/predict", data=SPECIFICATIONS).status_code == 302


def test_cleaning_too_few_rows_preserves_previous_model(app, client):
    login(client)
    upload(client)
    before = model_state(app)
    frame = pd.read_csv(SAMPLE)
    frame.loc[:10, "x"] = 0
    response = upload(client, content=frame.to_csv(index=False).encode())
    assert b"20 to 100,000 rows" in response.data
    assert model_state(app) == before


def test_cleaning_normalizes_headers_and_keeps_high_prices():
    frame = pd.read_csv(SAMPLE)
    frame.loc[0, "cut"] = " very   GOOD "
    frame.loc[0, "price"] = 1_000_000
    frame.columns = [" " + name.upper() + " " for name in frame.columns]
    cleaned, report = read_csv(io.BytesIO(frame.to_csv(index=False).encode()))
    assert cleaned.iloc[0]["cut"] == "Very Good"
    assert cleaned.iloc[0]["price"] == 1_000_000
    assert report["normalized_values"] == 1
    assert report["invalid_rows"] == 0


def test_row_id_is_excluded_and_model_survives_restart(app, client):
    login(client)
    frame = pd.read_csv(SAMPLE)
    frame["Unnamed: 0"] = range(len(frame))
    upload(client, content=frame.to_csv(index=False).encode())
    state, _ = model_state(app)
    model = pickle.loads(state["model"])
    assert list(model.feature_names_in_) == FEATURES
    restarted = create_app(dict(app.config))
    fresh_client = restarted.test_client()
    login(fresh_client)
    assert fresh_client.post("/predict", data=SPECIFICATIONS).status_code == 302
    assert b"Your latest estimate" in fresh_client.get("/predict").data


@pytest.mark.parametrize("field,value", [
    ("carat", "nan"), ("x", "0"), ("depth", "inf"), ("cut", "Unknown"),
    ("color", "Z"), ("clarity", "Unknown"), ("table", ""),
])
def test_invalid_prediction_is_not_saved(app, client, field, value):
    login(client)
    upload(client)
    response = client.post("/predict", data={**SPECIFICATIONS, field: value})
    assert response.status_code == 200
    assert b'role="alert"' in response.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0


def test_predictions_without_dataset_are_not_saved(app, client):
    login(client)
    response = client.post("/predict", data=SPECIFICATIONS)
    assert b"must upload a training dataset first" in response.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0


def test_csv_row_count_limits(app, client):
    login(client)
    short = b"\n".join(SAMPLE.read_bytes().splitlines()[:3]) + b"\n"
    assert b"20 to 100,000 rows" in upload(client, content=short).data
    assert model_state(app) == (None, 0)
    response = upload(client, content=b"\n".join(SAMPLE.read_bytes().splitlines()[:2]) + b"\n")
    assert b"20 to 100,000 rows" in response.data


def test_single_row_append_and_combined_limit(app, client, monkeypatch):
    login(client)
    assert b"Model v1 trained on 30 diamonds" in upload(client, "append").data
    single_row = (b"\n".join(SAMPLE.read_bytes().splitlines()[:2]) + b"\n").replace(b",850,", b",851,")
    assert b"Model v2 trained on 31 diamonds" in upload(client, "append", single_row).data
    before = model_state(app)
    monkeypatch.setattr("ml.MAX_ROWS", 31)
    response = upload(client, "append", single_row.replace(b",851,", b",852,"))
    assert b"20 to 31 rows" in response.data
    assert model_state(app) == before


@pytest.mark.parametrize("content, message", [
    (SAMPLE.read_bytes().replace(b"carat,cut", b"carat,carat", 1), "unique"),
    (SAMPLE.read_bytes().replace(b"carat,cut", b"carat, carat ", 1), "unique"),
    (SAMPLE.read_bytes().replace(b"2.65\n", b"2.65,extra\n", 1), "must have 10 columns"),
    (SAMPLE.read_bytes().replace(b"4.32,2.65\n", b"4.32\n", 1), "must have 10 columns"),
])
def test_malformed_csv_is_rejected(content, message):
    with pytest.raises(DatasetValidationError, match=message):
        read_csv(io.BytesIO(content))


def test_csrf_required_and_valid_registration(app):
    app.config["WTF_CSRF_ENABLED"] = True
    browser = app.test_client()
    assert browser.post("/register", data={"username": "buyer"}).status_code == 400
    response = browser.get("/register")
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', response.data).group(1).decode()
    response = browser.post("/register", data={
        "username": "buyer", "password": PASSWORD, "confirm_password": PASSWORD, "csrf_token": token,
    })
    assert response.status_code == 302


def test_upload_limit(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 100
    login(client)
    response = upload(client)
    assert response.status_code == 413


def test_cli_admin_creation(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin", "--username", "new_admin"], input=f"{PASSWORD}\n{PASSWORD}\n")
    assert result.exit_code == 0
    with app.app_context():
        assert get_db().execute(
            "SELECT is_admin FROM users WHERE username = 'new_admin'"
        ).fetchone()[0] == 1
    duplicate = runner.invoke(
        args=["create-admin", "--username", "new_admin"], input=f"{PASSWORD}\n{PASSWORD}\n"
    )
    assert duplicate.exit_code != 0


def test_cli_admin_rejects_cross_identifier_collision(app):
    with app.app_context():
        connection = get_db()
        connection.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("new_admin@admin.local", "holder@example.com",
             generate_password_hash(PASSWORD, method="pbkdf2:sha256")),
        )
        connection.commit()
    result = app.test_cli_runner().invoke(
        args=["create-admin", "--username", "new_admin"], input=f"{PASSWORD}\n{PASSWORD}\n"
    )
    assert result.exit_code != 0
    assert "already taken" in result.output
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2


def admin_form(username="new_admin"):
    return {"username": username, "password": PASSWORD, "confirm_password": PASSWORD}


def test_first_admin_ui_setup_and_disable(app, client):
    with app.app_context():
        get_db().execute("DELETE FROM users")
        get_db().commit()
    assert b"Set up administrator" in client.get("/").data
    assert b"Create the first administrator" in client.get("/setup-admin").data
    response = client.post("/setup-admin", data=admin_form("first_admin"))
    assert response.status_code == 302
    assert response.location.endswith("/login")
    with app.app_context():
        row = get_db().execute("SELECT * FROM users").fetchone()
        assert row["username"] == "first_admin"
        assert row["is_admin"] == 1
        assert row["password_hash"] != PASSWORD
    assert b"Set up administrator" not in client.get("/").data
    assert client.get("/setup-admin").status_code == 404
    assert client.post("/setup-admin", data=admin_form("second_admin")).status_code == 404
    assert login(client, "first_admin").location.endswith("/admin")


def test_first_admin_setup_preserves_existing_user(app, client):
    with app.app_context():
        get_db().execute("DELETE FROM users")
        get_db().commit()
    register(client, "buyer")
    response = client.post("/setup-admin", data=admin_form("BUYER"))
    assert b"already taken" in response.data
    with app.app_context():
        assert get_db().execute("SELECT is_admin FROM users").fetchone()[0] == 0
    assert client.post("/setup-admin", data=admin_form("first_admin")).status_code == 302
    assert login(client, "buyer").location.endswith("/predict")


def test_simultaneous_first_admin_setup_creates_only_one_admin(app, monkeypatch):
    with app.app_context():
        get_db().execute("DELETE FROM users")
        get_db().commit()
    barrier = Barrier(2)

    def synchronized_hash(password, **kwargs):
        barrier.wait(timeout=10)
        return generate_password_hash(password, method="pbkdf2:sha256")

    monkeypatch.setattr("app.generate_password_hash", synchronized_hash)

    def setup(username):
        with app.test_client() as browser:
            return browser.post("/setup-admin", data=admin_form(username)).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(setup, ("first_admin", "competing_admin")))
    assert sorted(statuses) == [302, 404]
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users WHERE is_admin = 1").fetchone()[0] == 1


def test_admin_only_creation_preserves_creator_session(app, client):
    assert client.get("/admin/create-admin").status_code == 302
    assert client.post("/admin/create-admin", data=admin_form()).status_code == 302
    register(client, "buyer")
    login(client, "buyer")
    assert client.get("/admin/create-admin").status_code == 403
    assert client.post("/admin/create-admin", data=admin_form()).status_code == 403
    client.post("/logout")
    login(client)
    assert b"Create admin" in client.get("/admin").data
    response = client.post("/admin/create-admin", data=admin_form("additional.admin@example.com"))
    assert response.status_code == 302
    assert client.get("/admin").status_code == 200
    with app.app_context():
        assert get_db().execute(
            "SELECT is_admin FROM users WHERE username = 'additional.admin@example.com'"
        ).fetchone()[0] == 1
    client.post("/logout")
    assert login(client, "additional.admin@example.com").location.endswith("/admin")


def test_admin_creation_rejects_duplicates_and_invalid_password(app, client):
    login(client)
    response = client.post("/admin/create-admin", data=admin_form("ADMIN"))
    assert b"already taken" in response.data
    response = client.post("/admin/create-admin", data={**admin_form(), "password": "short"})
    assert b'role="alert"' in response.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_admin_creation_requires_csrf(app, client):
    login(client)
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post("/admin/create-admin", data=admin_form()).status_code == 400
    page = client.get("/admin/create-admin").data
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', page).group(1).decode()
    assert client.post(
        "/admin/create-admin", data={**admin_form(), "csrf_token": token}
    ).status_code == 302
    with app.app_context():
        get_db().execute("DELETE FROM users")
        get_db().commit()
    client.post("/logout")
    assert client.post("/setup-admin", data=admin_form("first_admin")).status_code == 400
    page = client.get("/setup-admin").data
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', page).group(1).decode()
    assert client.post(
        "/setup-admin", data={**admin_form("first_admin"), "csrf_token": token}
    ).status_code == 302


def test_csv_numeric_boundaries_and_missing_values():
    frame = pd.read_csv(SAMPLE)
    frame.loc[0, "x"] = 0.01
    cleaned, report = read_csv(io.BytesIO(frame.to_csv(index=False).encode()))
    assert cleaned.iloc[0]["x"] == 0.01
    assert report["invalid_rows"] == 0
    frame.loc[0, "clarity"] = None
    cleaned, report = read_csv(io.BytesIO(frame.to_csv(index=False).encode()))
    assert len(cleaned) == 29
    assert report["invalid_counts"]["clarity"] == 1


def test_dashboard_is_admin_only_and_excludes_passwords(app, client):
    assert client.get("/admin/database").status_code == 302
    register(client, "buyer")
    login(client, "buyer")
    for view in ("users", "diamonds", "updates", "logins", "predictions"):
        assert client.get(f"/admin/database?view={view}").status_code == 403
    client.post("/logout")
    login(client)
    with app.app_context():
        hashes = [row[0].encode() for row in get_db().execute("SELECT password_hash FROM users")]
    for view in ("users", "diamonds", "updates", "logins", "predictions"):
        response = client.get(f"/admin/database?view={view}")
        assert response.status_code == 200
        assert PASSWORD.encode() not in response.data
        assert all(value not in response.data for value in hashes)
    assert b"Database dashboard" in client.get("/admin").data


def test_dashboard_data_updates_and_all_predictions(app, client):
    login(client)
    upload(client)
    upload(client, "append")
    with app.app_context():
        audits = get_db().execute("SELECT * FROM dataset_updates ORDER BY model_version").fetchall()
        assert len(audits) == 2
        assert audits[0]["mode"] == "replace"
        assert audits[0]["previous_rows"] == 0
        assert audits[1]["mode"] == "append"
        assert audits[1]["previous_rows"] == 30
        assert audits[1]["training_rows"] == 30
        assert audits[1]["duplicate_rows"] == 30
        assert audits[1]["administrator"] == "admin"
        assert audits[1]["filename"] == "data.csv"
        model = get_db().execute("SELECT * FROM active_model").fetchone()
        assert audits[1]["metrics"] == model["metrics"]
        assert audits[1]["created_at"] == model["updated_at"]
    assert b"data.csv" in client.get("/admin/database?view=updates").data
    assert b"850.00" in client.get("/admin/database?view=diamonds").data
    client.post("/logout")
    register(client, "buyer_one")
    login(client, "buyer_one")
    client.post("/predict", data=SPECIFICATIONS)
    client.post("/logout")
    register(client, "buyer_two")
    login(client, "buyer_two")
    assert b"No estimates yet" in client.get("/predict").data
    client.post("/predict", data={**SPECIFICATIONS, "carat": "1.5"})
    client.post("/logout")
    login(client)
    response = client.get("/admin/database?view=predictions")
    assert b"buyer_one" in response.data
    assert b"buyer_two" in response.data
    assert b"1.5" in response.data


def test_login_audit_records_credentials_checks_not_passwords(app, client):
    client.post("/login", data={"username": "admin", "password": "wrong-password"})
    client.post("/login", data={"username": "unknown_account", "password": "wrong-password"})
    login(client)
    client.post("/logout")
    with app.app_context():
        events = get_db().execute("SELECT * FROM login_events ORDER BY id").fetchall()
        assert [row["event"] for row in events] == ["failure", "failure", "success", "logout"]
        assert events[0]["user_id"] == 1
        assert events[1]["user_id"] is None
        assert events[1]["account"] == "unknown_account"
        assert all("password" not in row.keys() for row in events)
    restarted = create_app(dict(app.config))
    browser = restarted.test_client()
    login(browser)
    page = browser.get("/admin/database?view=logins").data
    assert b"unknown_account" in page
    assert b"failure" in page
    assert b"logout" in page
    assert b"wrong-password" not in page


def test_users_table_displays_latest_successful_login_not_registration_date(app, client):
    login(client)
    with app.app_context():
        connection = get_db()
        connection.execute("UPDATE users SET created_at = '2001-01-01 00:00:00'")
        connection.execute("UPDATE login_events SET login_time = '2026-12-09 10:00:00'")
        connection.executemany(
            "INSERT INTO login_events (user_id, account, event, login_time) VALUES (1, 'admin', ?, ?)",
            [
                ("success", "2026-12-10 11:00:00"),
                ("failure", "2026-12-11 12:00:00"),
            ],
        )
        connection.commit()
    response = client.get("/admin/database?view=users")
    assert response.status_code == 200
    assert b"2026-12-10 11:00:00" in response.data
    assert b"2001-01-01" not in response.data
    assert b"2026-12-11 12:00:00" not in response.data


def test_dashboard_pagination_and_query_validation(app, client):
    with app.app_context():
        connection = get_db()
        password_hash = generate_password_hash(PASSWORD, method="pbkdf2:sha256")
        connection.executemany(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            [
                (f"buyer_{index:03}", f"buyer_{index:03}@example.com", password_hash)
                for index in range(55)
            ],
        )
        connection.commit()
    login(client)
    first = client.get("/admin/database?view=users").data
    second = client.get("/admin/database?view=users&page=2").data
    assert b"buyer_054" in first and b"buyer_000" not in first
    assert b"buyer_000" in second and b"buyer_054" not in second
    assert b"Page 2 of 2" in second
    assert client.get("/admin/database?page=3").status_code == 404
    for query in ("view=unknown", "page=0", "page=-1", "page=abc", "page=999999999999", "page="):
        assert client.get("/admin/database?" + query).status_code == 400


def test_user_dashboard_is_paginated(app, client):
    register(client, "buyer")
    login(client, "buyer")
    with app.app_context():
        connection = get_db()
        user_id = connection.execute(
            "SELECT id FROM users WHERE username = 'buyer'"
        ).fetchone()[0]
        connection.executemany(
            "INSERT INTO predictions "
            "(user_id, specifications, price, model_version) VALUES (?, ?, ?, ?)",
            [
                (
                    user_id,
                    json.dumps({**SPECIFICATIONS, "carat": str(index)}),
                    1000 + index,
                    1,
                )
                for index in range(51)
            ],
        )
        connection.commit()

    first = client.get("/dashboard")
    assert first.status_code == 200
    assert b"Page 1 of 2" in first.data
    assert b"Previous" not in first.data
    assert b"Next" in first.data
    second = client.get("/dashboard?page=2")
    assert second.status_code == 200
    assert b"Page 2 of 2" in second.data
    assert b"Previous" in second.data
    assert client.get("/dashboard?page=3").status_code == 404
    assert client.get("/dashboard?page=invalid").status_code == 400


@pytest.mark.parametrize("timestamp", [
    "2026-12-04 15:00:00", "2026-12-04T15:00:00Z", "2026-12-04T20:30:00+05:30",
])
def test_dashboard_chart_timestamps_have_explicit_utc_timezone(app, client, timestamp):
    login(client)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "INSERT INTO predictions (user_id, specifications, price, model_version, created_at) "
            "VALUES (1, ?, 2000, 1, ?)",
            (json.dumps(SPECIFICATIONS), timestamp),
        )
        connection.commit()
    response = client.get("/dashboard")
    payload = re.search(rb'id="predictions-data">(.*?)</script>', response.data).group(1)
    predictions = json.loads(payload)
    assert predictions[0]["created_at"] == "2026-12-04T15:00:00+00:00"


def test_admin_insights_reports_actual_top_color(app, client):
    login(client)
    upload(client)
    with app.app_context():
        connection = get_db()
        user_id = connection.execute(
            "SELECT id FROM users WHERE username = 'admin'"
        ).fetchone()[0]
        for color, cut, clarity in (
            ("G", "Ideal", "VS2"),
            ("G", "Ideal", "VS2"),
            ("D", "Premium", "IF"),
        ):
            specifications = {**SPECIFICATIONS, "color": color, "cut": cut, "clarity": clarity}
            connection.execute(
                "INSERT INTO predictions "
                "(user_id, specifications, price, model_version) VALUES (?, ?, ?, ?)",
                (user_id, json.dumps(specifications), 2000, 1),
            )
        connection.commit()

    response = client.get("/admin/insights")
    assert response.status_code == 200
    assert b"Favorite Color" in response.data
    assert b">G<" in response.data
    color_section = response.data.split(b"Favorite Color", 1)[1].split(b"</div>", 1)[0]
    assert b"2 searches" in color_section
    cut_section = response.data.split(b"Favorite Cut", 1)[1].split(b"</div>", 1)[0]
    assert b">Ideal<" in cut_section
    assert b"2 searches" in cut_section
    clarity_section = response.data.split(b"Favorite Clarity", 1)[1].split(b"</div>", 1)[0]
    assert b">VS2<" in clarity_section
    assert b"2 searches" in clarity_section

    analytics = client.get("/admin/analytics")
    for data_id, expected in (
        ("analytics-colors-data", {"G": 2, "D": 1}),
        ("analytics-cuts-data", {"Ideal": 2, "Premium": 1}),
    ):
        payload = re.search(
            rb'id="' + data_id.encode() + rb'">(.*?)</script>', analytics.data
        ).group(1)
        assert json.loads(payload) == expected


def test_chart_scripts_use_request_nonces(client):
    login(client)
    for route in ("/dashboard", "/admin/analytics", "/admin/insights"):
        response = client.get(route)
        policy = response.headers["Content-Security-Policy"]
        script_policy = next(part for part in policy.split(";") if "script-src " in part)
        assert "'unsafe-inline'" not in script_policy
        nonce = re.search(r"'nonce-([^']+)'", script_policy).group(1)
        assert re.search(rb'<script nonce="' + nonce.encode() + rb'">', response.data)
        assert "'self'" in script_policy
        assert "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.js" in script_policy
        assert b"onclick=" not in response.data
        next_response = client.get(route)
        assert nonce not in next_response.headers["Content-Security-Policy"]


def test_prediction_csv_export_is_private(app, client):
    with app.app_context():
        connection = get_db()
        connection.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            ("buyer", "buyer@example.com", generate_password_hash(PASSWORD, method="pbkdf2:sha256")),
        )
        buyer_id = connection.execute(
            "SELECT id FROM users WHERE username = 'buyer'"
        ).fetchone()[0]
        admin_id = connection.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
        connection.executemany(
            "INSERT INTO predictions (user_id, specifications, price, model_version) VALUES (?, ?, ?, ?)",
            [
                (buyer_id, json.dumps(SPECIFICATIONS), 5432.10, 2),
                (admin_id, json.dumps(SPECIFICATIONS), 9876.54, 1),
            ],
        )
        connection.commit()
    login(client, "buyer")
    response = client.get("/export-predictions")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert "attachment;" in response.headers["Content-Disposition"]
    exported = pd.read_csv(io.BytesIO(response.data))
    assert len(exported) == 1
    assert exported.iloc[0]["Predicted Price ($)"] == 5432.10
    assert exported.iloc[0]["Model Version"] == 2


def test_existing_users_table_gets_email_backfill(app):
    with app.app_context():
        connection = get_db()
        connection.executescript(
            """
            DROP TABLE IF EXISTS users;
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO users (username, password_hash) VALUES ('legacy', 'hash');
            """
        )
        connection.commit()

    create_app(dict(app.config))
    with app.app_context():
        row = get_db().execute(
            "SELECT email FROM users WHERE username = 'legacy'"
        ).fetchone()
        assert row["email"] == "legacy@local.example"


def test_legacy_database_upgrade_preserves_data_and_supports_new_writes(tmp_path, monkeypatch):
    database = tmp_path / "legacy.sqlite"
    password_hash = generate_password_hash(PASSWORD, method="pbkdf2:sha256")
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, is_admin INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE diamonds (
                id INTEGER PRIMARY KEY AUTOINCREMENT, uploaded_by INTEGER NOT NULL,
                carat REAL, cut TEXT, color TEXT, clarity TEXT, depth REAL, table_pct REAL,
                price REAL, x REAL, y REAL, z REAL, uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                carat REAL, cut TEXT, color TEXT, clarity TEXT, depth REAL, table_pct REAL,
                x REAL, y REAL, z REAL, predicted_price REAL,
                predicted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE dataset_updates (
                id INTEGER PRIMARY KEY AUTOINCREMENT, uploaded_by INTEGER NOT NULL,
                original_rows INTEGER, cleaned_rows INTEGER, duplicates_removed INTEGER,
                invalid_rows_removed INTEGER, categories_normalized INTEGER,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE login_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                login_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP, ip_address TEXT
            );
        """)
        connection.execute(
            "INSERT INTO users VALUES (7, 'legacy', 'legacy@example.com', ?, 1, '2020-01-01 00:00:00')",
            (password_hash,),
        )
        connection.execute(
            "INSERT INTO diamonds VALUES "
            "(11, 7, 1.0, 'Ideal', 'G', 'VS2', 61.5, 57, 2000, 6.4, 6.4, 3.9, '2020-02-01 00:00:00')"
        )
        connection.execute(
            "INSERT INTO predictions VALUES "
            "(13, 7, 1.0, 'Ideal', 'G', 'VS2', 61.5, 57, 6.4, 6.4, 3.9, 2500, '2020-03-01 00:00:00')"
        )
        connection.execute("UPDATE sqlite_sequence SET seq = 100 WHERE name = 'predictions'")
        connection.execute(
            "INSERT INTO dataset_updates VALUES (17, 7, 30, 25, 3, 2, 1, '2020-02-01 00:00:00')"
        )
        connection.execute(
            "INSERT INTO login_events VALUES (19, 7, '2020-03-01 00:00:00', '127.0.0.1')"
        )
    configuration = {
        "TESTING": True, "DATABASE": str(database), "SECRET_KEY": "test-only-key",
        "WTF_CSRF_ENABLED": False,
    }
    create_app(configuration)
    application = create_app(configuration)
    monkeypatch.setattr("app.get_usd_to_inr_rate", lambda: 83.0)
    browser = application.test_client()
    assert b"Invalid username or password" in login(browser, "unknown_account").data
    assert login(browser, "legacy").status_code == 302
    with application.app_context():
        connection = get_db()
        user = connection.execute("SELECT * FROM users WHERE id = 7").fetchone()
        assert user["password_hash"] == password_hash
        assert user["created_at"] == "2020-01-01 00:00:00"
        prediction = connection.execute("SELECT * FROM predictions WHERE id = 13").fetchone()
        assert json.loads(prediction["specifications"]) == {
            name: float(value) if name not in ("cut", "color", "clarity") else value
            for name, value in SPECIFICATIONS.items()
        }
        assert prediction["price"] == 2500
        assert prediction["created_at"] == "2020-03-01 00:00:00"
        assert prediction["model_version"] is None
        assert connection.execute('SELECT "table" FROM diamonds WHERE id = 11').fetchone()[0] == 57
        audit = connection.execute("SELECT * FROM dataset_updates WHERE id = 17").fetchone()
        assert (audit["administrator"], audit["uploaded_rows"], audit["training_rows"]) == ("legacy", 30, 25)
        assert (audit["duplicate_rows"], audit["invalid_rows"]) == (3, 2)
        event = connection.execute("SELECT * FROM login_events WHERE id = 19").fetchone()
        assert event["ip_address"] == "127.0.0.1"
        assert event["event"] == "legacy"
        assert event["account"] == "legacy"
        assert event["login_time"] == "2020-03-01 00:00:00"
    for route in ("/predict", "/dashboard", "/profile", "/admin/analytics", "/admin/insights",
                  "/admin/database?view=updates", "/export-predictions"):
        assert browser.get(route).status_code == 200
    assert b"Unknown" in browser.get("/predict").data
    assert b"Model v1 trained on 30 diamonds" in upload(browser).data
    assert browser.post("/predict", data=SPECIFICATIONS).status_code == 302
    with application.app_context():
        latest = get_db().execute("SELECT * FROM predictions ORDER BY id DESC LIMIT 1").fetchone()
        assert latest["id"] > 100 and latest["created_at"] is not None
        assert get_db().execute("SELECT price FROM predictions WHERE id = 13").fetchone()[0] == 2500
    browser.post("/logout")
    assert register(browser, "new_buyer").status_code == 302
    assert login(browser, "new_buyer").status_code == 302


def test_failed_legacy_upgrade_rolls_back_schema_and_data(app):
    with app.app_context():
        connection = get_db()
        connection.executescript("""
            DROP TABLE users;
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL, is_admin INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO users (username, password_hash) VALUES ('BUYER', 'first-hash'), ('buyer', 'second-hash');
            ALTER TABLE diamonds RENAME COLUMN "table" TO table_pct;
        """)
        connection.commit()
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        create_app(dict(app.config))
    with app.app_context():
        connection = get_db()
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
        assert "email" not in {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
        assert "table_pct" in {row["name"] for row in connection.execute("PRAGMA table_info(diamonds)")}
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'users_upgrade'"
        ).fetchone() is None


def test_model_metrics_dashboard_view(app, client):
    """Test that the metrics view displays model evaluation metrics correctly."""
    login(client)
    # Initially no model, should show "no model trained" message
    response = client.get('/admin/database?view=metrics')
    assert response.status_code == 200
    assert b"No model has been trained yet" in response.data
    # Upload dataset to train model
    upload(client)
    # Now metrics should display
    response = client.get('/admin/database?view=metrics')
    assert response.status_code == 200
    assert b"Model Evaluation Metrics" in response.data
    assert b"Model version" in response.data
    assert b"v1" in response.data
    assert b"Training set size" in response.data
    assert b"24 diamonds" in response.data  # Sample has 30, test set is 20% = 6, train is 24
    assert b"Mean Absolute Error" in response.data
    assert b"Root Mean Squared Error" in response.data
    assert b"Test set size" in response.data
    # Test pagination on metrics view (should have only 1 page)
    assert client.get('/admin/database?view=metrics&page=2').status_code == 404
    assert client.get('/admin/database?view=metrics&page=1').status_code == 200


def test_dataset_audit_failure_rolls_back_model_and_rows(app, client):
    login(client)
    upload(client)
    before = model_state(app)
    with app.app_context():
        get_db().executescript(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON dataset_updates "
            "BEGIN SELECT RAISE(ABORT, 'simulated audit failure'); END;"
        )
    response = upload(client)
    assert response.status_code == 503
    assert model_state(app) == before
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM dataset_updates").fetchone()[0] == 1


def test_existing_database_upgrade_preserves_data_without_inventing_history(app, client):
    login(client)
    upload(client)
    client.post("/predict", data=SPECIFICATIONS)
    before = model_state(app)
    with app.app_context():
        get_db().executescript("DROP TABLE dataset_updates; DROP TABLE login_events;")
    upgraded = create_app(dict(app.config))
    assert model_state(upgraded) == before
    with upgraded.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert get_db().execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 1
        assert get_db().execute("SELECT COUNT(*) FROM dataset_updates").fetchone()[0] == 0
        assert get_db().execute("SELECT COUNT(*) FROM login_events").fetchone()[0] == 0
