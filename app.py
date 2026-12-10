import json
import math
import os
import pickle
import secrets
import sqlite3
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import click
import pandas as pd
import requests
from flask import Flask, abort, flash, redirect, render_template, request, url_for, session
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from db import close_db, get_db, init_db
from forms import LoginForm, PredictionForm, RegisterForm, UploadForm
from ml import COLUMNS, FEATURES, DatasetValidationError, read_csv, train_model


class User(UserMixin):
    def __init__(self, row):
        self.id = row["id"]
        self.username = row["username"]
        self.is_admin = bool(row["is_admin"])


def get_usd_to_inr_rate():
    """Fetch current USD to INR exchange rate from API, with fallback to default."""
    try:
        # Fetch from public exchange rate API (free tier available)
        response = requests.get(
            "https://api.exchangerate-api.com/v4/latest/USD",
            timeout=5
        )
        if response.status_code == 200:
            data = response.json()
            rate = data.get('rates', {}).get('INR')
            if rate and isinstance(rate, (int, float)) and rate > 0:
                return float(rate)
    except Exception:
        pass
    # Fallback to approximate rate if API fails
    return 83.0


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def local_secret(instance_path):
    path = Path(instance_path) / "secret.key"
    if not path.exists():
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, "w") as file:
                file.write(secrets.token_hex(32))
    return path.read_text().strip()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "diamonds.sqlite"),
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = local_secret(app.instance_path)

    CSRFProtect(app)
    login_manager = LoginManager(app)
    login_manager.login_view = "login"
    login_manager.login_message_category = "warning"
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    @login_manager.user_loader
    def load_user(user_id):
        if not user_id.isdecimal():
            return None
        row = get_db().execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        return User(row) if row else None

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'; object-src 'none'"
        )
        return response

    @app.route("/")
    def index():
        return render_template("index.html")

    def admin_exists():
        return bool(get_db().execute(
            "SELECT EXISTS(SELECT 1 FROM users WHERE is_admin = 1)"
        ).fetchone()[0])

    @app.context_processor
    def setup_status():
        return {"admin_setup_available": not admin_exists()}

    def save_admin(form, first_run=False):
        connection = get_db()
        password_hash = generate_password_hash(form.password.data, method="pbkdf2:sha256")
        try:
            if first_run:
                # Check again under a write lock so simultaneous setup requests cannot both win.
                connection.execute("BEGIN IMMEDIATE")
                if admin_exists():
                    connection.rollback()
                    abort(404)
            connection.execute(
                "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
                (form.username.data, password_hash),
            )
            connection.commit()
        except sqlite3.IntegrityError:
            connection.rollback()
            form.username.errors.append("That username or email is already taken.")
            return False
        return True

    @app.route("/setup-admin", methods=["GET", "POST"])
    def setup_admin():
        if admin_exists():
            abort(404)
        form = RegisterForm()
        if form.validate_on_submit() and save_admin(form, first_run=True):
            flash("First administrator created. Sign in with your new admin account.", "success")
            if current_user.is_authenticated:
                logout_user()
            return redirect(url_for("login"))
        return render_template("admin_account.html", form=form, first_run=True)

    @app.route("/admin/create-admin", methods=["GET", "POST"])
    @admin_required
    def create_admin_account():
        form = RegisterForm()
        if form.validate_on_submit() and save_admin(form):
            flash("Administrator account created. They can now sign in.", "success")
            return redirect(url_for("create_admin_account"))
        return render_template("admin_account.html", form=form, first_run=False)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            return redirect(url_for("predict"))
        form = RegisterForm()
        if form.validate_on_submit():
            connection = get_db()
            try:
                connection.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (form.username.data, generate_password_hash(form.password.data, method="pbkdf2:sha256")),
                )
                connection.commit()
            except sqlite3.IntegrityError:
                connection.rollback()
                form.username.errors.append("That username is already taken.")
            else:
                flash("Account created. Please sign in.", "success")
                return redirect(url_for("login"))
        return render_template("auth.html", form=form, registering=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("predict"))
        form = LoginForm()
        if form.validate_on_submit():
            row = get_db().execute(
                "SELECT * FROM users WHERE username = ?", (form.username.data,)
            ).fetchone()
            success = bool(row and check_password_hash(row["password_hash"], form.password.data))
            record_login(form.username.data, "success" if success else "failure", row["id"] if row else None)
            if success:
                login_user(User(row))
                return redirect(url_for("admin" if row["is_admin"] else "predict"))
            flash("Invalid username or password.", "error")
        return render_template("auth.html", form=form, registering=False)

    def record_login(account, event, user_id):
        connection = get_db()
        connection.execute(
            "INSERT INTO login_events (user_id, account, event) VALUES (?, ?, ?)",
            (user_id, account, event),
        )
        connection.commit()

    @app.post("/logout")
    @login_required
    def logout():
        record_login(current_user.username, "logout", current_user.id)
        logout_user()
        return redirect(url_for("index"))

    @app.route("/admin", methods=["GET", "POST"])
    @admin_required
    def admin():
        form = UploadForm()
        if form.validate_on_submit():
            connection = get_db()
            try:
                uploaded, cleaning = read_csv(form.csv_file.data.stream)
                # Serialize dataset changes so two uploads cannot overwrite an append.
                connection.execute("BEGIN IMMEDIATE")
                previous_rows = connection.execute("SELECT COUNT(*) FROM diamonds").fetchone()[0]
                if form.mode.data == "append":
                    existing = pd.read_sql_query(
                        'SELECT carat, cut, color, clarity, depth, "table", price, x, y, z '
                        "FROM diamonds",
                        connection,
                    )
                    combined = (
                        uploaded if existing.empty
                        else pd.concat([existing, uploaded], ignore_index=True)
                    )
                else:
                    combined = uploaded
                unique = combined.drop_duplicates().reset_index(drop=True)
                cleaning["existing_duplicates"] = len(combined) - len(unique)
                combined = unique
                model, metrics = train_model(combined)
                metrics["cleaning"] = cleaning
                previous = connection.execute(
                    "SELECT version FROM active_model WHERE id = 1"
                ).fetchone()
                version = previous["version"] + 1 if previous else 1
                updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                metrics_json = json.dumps(metrics, allow_nan=False)
                connection.execute("DELETE FROM diamonds")
                connection.executemany(
                    'INSERT INTO diamonds (carat, cut, color, clarity, depth, "table", '
                    "price, x, y, z) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    combined[COLUMNS].itertuples(index=False, name=None),
                )
                connection.execute(
                    "INSERT OR REPLACE INTO active_model "
                    "(id, version, model, row_count, metrics, updated_at) "
                    "VALUES (1, ?, ?, ?, ?, ?)",
                    (
                        version,
                        model,
                        len(combined),
                        metrics_json,
                        updated_at,
                    ),
                )
                connection.execute(
                    "INSERT INTO dataset_updates (user_id, administrator, model_version, mode, "
                    "filename, uploaded_rows, invalid_rows, duplicate_rows, previous_rows, "
                    "training_rows, metrics, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        current_user.id,
                        current_user.username,
                        version,
                        form.mode.data,
                        secure_filename(form.csv_file.data.filename)[:255],
                        cleaning["uploaded_rows"],
                        cleaning["invalid_rows"],
                        cleaning["duplicate_rows"] + cleaning["existing_duplicates"],
                        previous_rows,
                        len(combined),
                        metrics_json,
                        updated_at,
                    ),
                )
                connection.commit()
            except DatasetValidationError as error:
                connection.rollback()
                flash(str(error), "error")
            except (ValueError, sqlite3.Error, pd.errors.DatabaseError):
                connection.rollback()
                app.logger.exception("Dataset update or training failed")
                return render_template(
                    "error.html",
                    message="Dataset update failed. The previous dataset and model "
                    "are unchanged. Please retry or check the server logs.",
                ), 503
            else:
                flash(
                    f"Model v{version} trained on {len(combined):,} diamonds. "
                    f"{cleaning['uploaded_rows']:,} rows uploaded; "
                    f"{cleaning['invalid_rows']:,} invalid rows and "
                    f"{cleaning['duplicate_rows'] + cleaning['existing_duplicates']:,} "
                    "duplicate rows removed.",
                    "success",
                )
                if cleaning["invalid_rows"]:
                    flash("Some uploaded rows were excluded. Review the cleaning summary below.", "warning")
                return redirect(url_for("admin"))
        metadata = get_db().execute(
            "SELECT version, row_count, metrics, updated_at FROM active_model WHERE id = 1"
        ).fetchone()
        metrics = json.loads(metadata["metrics"]) if metadata else None
        return render_template("admin.html", form=form, model=metadata, metrics=metrics)

    @app.get("/admin/database")
    @admin_required
    def database_dashboard():
        views = {
            "metrics": {
                "label": "Model evaluation metrics",
                "table": "active_model",
                "columns": ["Metric", "Value"],
                "query": None,  # Handled specially below
                "special": True,
            },
            "users": {
                "label": "Users",
                "table": "users",
                "columns": ["ID", "Username or email", "Role", "Predictions", "Last successful login (UTC)"],
                "query": "SELECT u.id, u.username, CASE WHEN u.is_admin = 1 THEN 'Admin' ELSE 'User' END, "
                         "(SELECT COUNT(*) FROM predictions p WHERE p.user_id = u.id), "
                         "(SELECT created_at FROM login_events l WHERE l.user_id = u.id "
                         "AND l.event = 'success' ORDER BY l.id DESC LIMIT 1) "
                         "FROM users u ORDER BY u.id DESC",
            },
            "diamonds": {
                "label": "Current diamond data",
                "table": "diamonds",
                "columns": ["ID", "Carat", "Cut", "Color", "Clarity", "Depth (%)", "Table (%)",
                            "Price (USD)", "x (mm)", "y (mm)", "z (mm)"],
                "query": 'SELECT id, carat, cut, color, clarity, depth, "table", price, x, y, z '
                         "FROM diamonds ORDER BY id",
            },
            "updates": {
                "label": "Dataset updates",
                "table": "dataset_updates",
                "columns": ["Version", "Admin", "Action", "CSV filename", "Uploaded", "Invalid removed",
                            "Duplicates removed", "Previous rows", "Training rows", "Metrics & cleaning", "Date (UTC)"],
                "query": "SELECT model_version, administrator, mode, filename, uploaded_rows, "
                         "invalid_rows, duplicate_rows, previous_rows, training_rows, metrics, created_at "
                         "FROM dataset_updates ORDER BY id DESC",
            },
            "logins": {
                "label": "Login activity",
                "table": "login_events",
                "columns": ["ID", "Account entered", "User ID", "Event", "Date (UTC)"],
                "query": "SELECT id, account, user_id, event, created_at FROM login_events ORDER BY id DESC",
            },
            "predictions": {
                "label": "All user predictions",
                "table": "predictions",
                "columns": ["ID", "User", "Specifications", "Estimate (USD)", "Model version", "Date (UTC)"],
                "query": "SELECT p.id, u.username, p.specifications, p.price, p.model_version, p.created_at "
                         "FROM predictions p JOIN users u ON u.id = p.user_id ORDER BY p.id DESC",
            },
        }
        view = request.args.get("view", "metrics")
        if view not in views:
            abort(400, description="Unknown dashboard view.")
        raw_page = request.args.get("page", "1")
        if not raw_page.isascii() or not raw_page.isdecimal() or len(raw_page) > 9:
            abort(400, description="Page must be a positive integer.")
        page = int(raw_page)
        if page < 1:
            abort(400, description="Page must be a positive integer.")
        connection = get_db()
        
        # Always build all counts for the tab navigation
        counts = {"metrics": 1}
        for key, view_config in views.items():
            if key != "metrics":
                counts[key] = connection.execute(f"SELECT COUNT(*) FROM {view_config['table']}").fetchone()[0]
        
        # Special handling for metrics view
        if view == "metrics":
            config = views[view]
            pages = 1
            if page > pages:
                abort(404)
            model = connection.execute(
                "SELECT version, row_count, metrics, updated_at FROM active_model WHERE id = 1"
            ).fetchone()
            
            if model is None:
                rows = []
            else:
                metrics_dict = json.loads(model["metrics"])
                
                # Calculate training set size (80% of total)
                total_rows = model['row_count']
                test_rows = metrics_dict.get('test_rows', 0)
                training_rows = total_rows - test_rows if test_rows > 0 else int(total_rows * 0.8)
                
                # Get average price for percentage calculation
                avg_price = metrics_dict.get('avg_price', 1.0)  # Default to 1.0 to avoid division by zero
                mae_pct = (metrics_dict.get('mae', 0) / avg_price * 100) if avg_price > 0 else 0
                rmse_pct = (metrics_dict.get('rmse', 0) / avg_price * 100) if avg_price > 0 else 0
                
                rows = [
                    (
                        "Model version",
                        f"v{model['version']}",
                        None
                    ),
                    (
                        "Training set size",
                        f"{training_rows:,} diamonds",
                        None
                    ),
                    (
                        "Test set size",
                        f"{test_rows:,} diamonds" if test_rows > 0 else "N/A",
                        None
                    ),
                    (
                        "Mean Absolute Error (MAE)",
                        f"{mae_pct:.2f}%",
                        None
                    ),
                    (
                        "Root Mean Squared Error (RMSE)",
                        f"{rmse_pct:.2f}%",
                        None
                    ),
                    (
                        "R² Score",
                        f"{metrics_dict['r2']:.4f}" if metrics_dict.get('r2') is not None else "N/A",
                        None
                    ),
                    (
                        "Model updated at (UTC)",
                        model["updated_at"],
                        None
                    ),
                ]
        else:
            config = views[view]
            page_size = 50
            pages = max(1, math.ceil(counts[view] / page_size))
            if page > pages:
                abort(404)
            rows = connection.execute(
                config["query"] + " LIMIT ? OFFSET ?", (page_size, (page - 1) * page_size)
            ).fetchall()
        
        model = connection.execute(
            "SELECT version, row_count, updated_at FROM active_model WHERE id = 1"
        ).fetchone()
        return render_template(
            "database.html", views=views, view=view, config=config, counts=counts, rows=rows,
            page=page, pages=pages, model=model,
        )

    @app.route("/predict", methods=["GET", "POST"])
    @login_required
    def predict():
        form = PredictionForm()
        connection = get_db()
        metadata = connection.execute(
            "SELECT version, row_count FROM active_model WHERE id = 1"
        ).fetchone()
        
        # Currency parameter for predictions display
        currency = request.args.get("currency", "USD")
        if currency not in ("USD", "INR"):
            currency = "USD"
        exchange_rate = get_usd_to_inr_rate()  # Fetch real exchange rate from API
        
        if form.validate_on_submit():
            if metadata is None:
                flash("An administrator must upload a training dataset first.", "warning")
            else:
                specifications = {name: form[name].data for name in FEATURES}
                # Store form values in session for persistence after redirect
                session['last_prediction'] = specifications
                
                active = connection.execute(
                    "SELECT version, model FROM active_model WHERE id = 1"
                ).fetchone()
                # Only locally generated model blobs are accepted; uploads are CSV, never pickle.
                model = pickle.loads(active["model"])
                price = float(model.predict(pd.DataFrame([specifications], columns=FEATURES))[0])
                if not math.isfinite(price) or price <= 0:
                    app.logger.error("Model v%s produced an invalid price", active["version"])
                    abort(500)
                connection.execute(
                    "INSERT INTO predictions (user_id, specifications, price, model_version) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        current_user.id,
                        json.dumps(specifications, allow_nan=False),
                        price,
                        active["version"],
                    ),
                )
                connection.commit()
                flash("Price estimate saved to your history. Administrators can review predictions.", "success")
                # Keep form values by redirecting with currency param
                currency_param = f"?currency={currency}" if currency != "USD" else ""
                return redirect(url_for("predict") + currency_param)
        
        # Pre-fill form from session if available
        if 'last_prediction' in session and not form.is_submitted():
            last_pred = session['last_prediction']
            for field_name in FEATURES:
                if field_name in last_pred:
                    form[field_name].data = last_pred[field_name]
        
        rows = connection.execute(
            "SELECT specifications, price, model_version, created_at FROM predictions "
            "WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (current_user.id,),
        ).fetchall()
        history = [
            {**dict(row), "specifications": json.loads(row["specifications"])} for row in rows
        ]
        return render_template(
            "predict.html", form=form, model=metadata, history=history,
            currency=currency, exchange_rate=exchange_rate
        )

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return render_template(
            "error.html", message="The form expired or its security token is missing. Reload and try again."
        ), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html", message="This page is for administrators only."), 403

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", message=error.description), 400

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", message="That page does not exist."), 404

    @app.errorhandler(413)
    def too_large(error):
        return render_template("error.html", message="CSV uploads must be smaller than 16 MiB."), 413

    @app.errorhandler(500)
    def server_error(error):
        return render_template(
            "error.html", message="Something went wrong. Please retry or ask the administrator to check the server logs."
        ), 500

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.password_option(confirmation_prompt=True)
    def create_admin(username, password):
        """Create an administrator without exposing admin registration on the web."""
        form = RegisterForm(
            data={"username": username, "password": password, "confirm_password": password},
            meta={"csrf": False},
        )
        if not form.validate():
            raise click.ClickException(
                "; ".join(f"{name}: {', '.join(errors)}" for name, errors in form.errors.items())
            )
        connection = get_db()
        try:
            connection.execute(
                "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
                (username, generate_password_hash(password, method="pbkdf2:sha256")),
            )
            connection.commit()
        except sqlite3.IntegrityError as error:
            connection.rollback()
            raise click.ClickException("That username already exists.") from error
        click.echo("Administrator created.")

    return app

app = create_app()
