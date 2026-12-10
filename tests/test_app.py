import io
import json
import pickle
import re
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
            "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
            ("admin", generate_password_hash(PASSWORD)),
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


def test_account_fields_do_not_truncate_email(client):
    for route in ("/register", "/login"):
        page = client.get(route).data
        input_tag = re.search(rb'<input[^>]*id="username"[^>]*>', page).group()
        assert b'maxlength="254"' in input_tag
        assert b'autocomplete="username"' in input_tag
    assert b'autocomplete="current-password"' in client.get("/login").data
    assert b'autocomplete="new-password"' in client.get("/register").data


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

    def synchronized_hash(password):
        barrier.wait(timeout=10)
        return generate_password_hash(password)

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


def test_dashboard_pagination_and_query_validation(app, client):
    with app.app_context():
        connection = get_db()
        password_hash = generate_password_hash(PASSWORD)
        connection.executemany(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            [(f"buyer_{index:03}", password_hash) for index in range(55)],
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
