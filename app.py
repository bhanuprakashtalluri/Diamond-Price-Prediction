import io
import json
import math
import os
import pickle
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

import click
import pandas as pd
import psycopg2
import requests
from flask import Flask, abort, flash, g, redirect, render_template, request, url_for, session, send_file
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

from db import begin_write, close_db, get_db, init_db, json_value, utc_date
from forms import LoginForm, PredictionForm, RegisterForm, UploadForm
from ml import COLUMNS, FEATURES, DatasetValidationError, read_csv, train_model


class User(UserMixin):
    def __init__(self, row):
        self.id = row["id"]
        self.username = row["username"]
        self.is_admin = bool(row["is_admin"])


_exchange_rate_cache = {"rate": None, "expires_at": 0.0}


def get_usd_to_inr_rate():
    """Fetch current USD to INR exchange rate from API, with fallback to default."""
    now = time.monotonic()
    if _exchange_rate_cache["rate"] is not None and now < _exchange_rate_cache["expires_at"]:
        return _exchange_rate_cache["rate"]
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
                rate = float(rate)
                _exchange_rate_cache.update(rate=rate, expires_at=now + 3600)
                return rate
    except Exception:
        pass
    # Fallback to approximate rate if API fails
    _exchange_rate_cache.update(rate=83.0, expires_at=now + 3600)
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
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        ADMIN_SETUP_TOKEN=os.environ.get("ADMIN_SETUP_TOKEN"),
        VERCEL=bool(os.environ.get("VERCEL")),
        MAX_CONTENT_LENGTH=4_000_000 if os.environ.get("VERCEL") else 16 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")),
    )
    if test_config:
        app.config.update(test_config)
    if app.config["VERCEL"] and not app.config["DATABASE_URL"]:
        raise RuntimeError("DATABASE_URL is required on Vercel.")
    if app.config["DATABASE_URL"]:
        if not app.config["SECRET_KEY"]:
            raise RuntimeError("SECRET_KEY is required with PostgreSQL.")
        if app.config["VERCEL"] and not app.config["ADMIN_SETUP_TOKEN"]:
            raise RuntimeError("ADMIN_SETUP_TOKEN is required on Vercel.")
    else:
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        if not app.config["SECRET_KEY"]:
            app.config["SECRET_KEY"] = local_secret(app.instance_path)

    @app.before_request
    def set_csp_nonce():
        g.csp_nonce = secrets.token_urlsafe(24)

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
            "frame-ancestors 'none'; object-src 'none'; "
            f"script-src 'self' 'nonce-{g.csp_nonce}' "
            "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.js; "
            "style-src 'self' 'unsafe-inline'"
        )
        return response

    @app.route("/")
    def index():
        return render_template("index.html")

    def admin_exists():
        return bool(get_db().execute(
            "SELECT EXISTS(SELECT 1 FROM users WHERE is_admin = 1)"
        ).fetchone()[0])

    def account_identifier_taken(connection, username, email):
        return connection.execute(
            "SELECT 1 FROM users "
            "WHERE lower(username) IN (lower(?), lower(?)) "
            "OR lower(email) IN (lower(?), lower(?))",
            (username, email, username, email),
        ).fetchone() is not None

    @app.context_processor
    def setup_status():
        return {"admin_setup_available": not admin_exists(), "csp_nonce": g.csp_nonce}

    def save_admin(form, first_run=False):
        connection = get_db()
        password_hash = generate_password_hash(form.password.data, method="pbkdf2:sha256")
        email = form.email.data
        if not email:
            email = (
                form.username.data
                if "@" in form.username.data
                else f"{form.username.data}@admin.local"
            )
        try:
            begin_write(connection)
            if first_run:
                # Check again under a write lock so simultaneous setup requests cannot both win.
                if admin_exists():
                    connection.rollback()
                    abort(404)
            if account_identifier_taken(connection, form.username.data, email):
                connection.rollback()
                form.username.errors.append("That username or email is already taken.")
                return False
            connection.execute(
                "INSERT INTO users (username, email, password_hash, is_admin) VALUES (?, ?, ?, 1)",
                (form.username.data, email, password_hash),
            )
            connection.commit()
        except (sqlite3.IntegrityError, psycopg2.IntegrityError):
            connection.rollback()
            form.username.errors.append("That username or email is already taken.")
            return False
        return True

    @app.route("/setup-admin", methods=["GET", "POST"])
    def setup_admin():
        if admin_exists():
            abort(404)
        form = RegisterForm()
        form.username.label.text = "Username"
        setup_token = app.config["ADMIN_SETUP_TOKEN"]
        valid_token = not setup_token or secrets.compare_digest(
            request.form.get("setup_token", "").encode(), setup_token.encode()
        )
        if form.validate_on_submit() and not valid_token:
            flash("Invalid administrator setup token.", "error")
        elif form.is_submitted() and not form.errors and valid_token and save_admin(form, first_run=True):
            flash("First administrator created. Sign in with your new admin account.", "success")
            if current_user.is_authenticated:
                logout_user()
            return redirect(url_for("login"))
        return render_template(
            "admin_account.html", form=form, first_run=True, setup_token_required=bool(setup_token)
        )

    @app.route("/admin/create-admin", methods=["GET", "POST"])
    @admin_required
    def create_admin_account():
        form = RegisterForm()
        form.username.label.text = "Username"
        if form.validate_on_submit() and save_admin(form):
            flash("Administrator account created. They can now sign in.", "success")
            return redirect(url_for("create_admin_account"))
        return render_template("admin_account.html", form=form, first_run=False)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            return redirect(url_for("predict"))
        form = RegisterForm()
        form.username.label.text = "Username"
        if form.validate_on_submit():
            connection = get_db()
            email = form.email.data
            if not email:
                email = (
                    form.username.data
                    if "@" in form.username.data
                    else f"{form.username.data}@local.example"
                )
            password_hash = generate_password_hash(form.password.data, method="pbkdf2:sha256")
            try:
                begin_write(connection)
                if account_identifier_taken(connection, form.username.data, email):
                    connection.rollback()
                    form.username.errors.append("That username or email is already taken.")
                    return render_template("auth.html", form=form, registering=True)
                connection.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                    (form.username.data, email, password_hash),
                )
                connection.commit()
            except (sqlite3.IntegrityError, psycopg2.IntegrityError):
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
            rows = get_db().execute(
                """
                SELECT * FROM users
                WHERE lower(username) = lower(?)
                   OR lower(email) = lower(?)
                """,
                (form.username.data, form.username.data),
            ).fetchall()
            matches = [
                row for row in rows
                if check_password_hash(row["password_hash"], form.password.data)
            ]
            row = matches[0] if len(matches) == 1 else None
            success = row is not None
            audit_user = row if success else (rows[0] if len(rows) == 1 else None)
            record_login(
                form.username.data, "success" if success else "failure",
                audit_user["id"] if audit_user else None,
            )
            if row is not None:
                login_user(User(row))
                return redirect(url_for("admin" if row["is_admin"] else "predict"))
            if len(matches) > 1:
                flash(
                    "That sign-in identifier matches multiple accounts. "
                    "Use a unique username or email, or contact an administrator.",
                    "error",
                )
            else:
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

    def get_user_stats(user_id):
        """Get prediction statistics for a user"""
        connection = get_db()
        carat = json_value("carat")
        cut = json_value("cut")
        color = json_value("color")
        month_start = datetime.now(timezone.utc).strftime("%Y-%m-01")
        row = connection.execute(
            f"""
            WITH filtered AS (
                SELECT specifications, price, created_at
                FROM predictions
                WHERE user_id = ?
            )
            SELECT
                COUNT(*) AS total,
                AVG(price) AS avg_price,
                MIN(price) AS min_price,
                MAX(price) AS max_price,
                AVG({carat}) AS avg_carat,
                SUM(CASE WHEN {utc_date()} >= ? THEN 1 ELSE 0 END)
                    AS predictions_this_month,
                (SELECT {cut} FROM filtered
                 GROUP BY {cut} ORDER BY COUNT(*) DESC, {cut} LIMIT 1) AS favorite_cut,
                (SELECT {color} FROM filtered
                 GROUP BY {color} ORDER BY COUNT(*) DESC, {color} LIMIT 1) AS favorite_color
            FROM filtered
            """,
            (user_id, month_start),
        ).fetchone()

        return {
            "total_predictions": row["total"],
            "avg_price": round(float(row["avg_price"] or 0), 2),
            "min_price": round(float(row["min_price"] or 0), 2),
            "max_price": round(float(row["max_price"] or 0), 2),
            "favorite_cut": row["favorite_cut"] or "N/A",
            "favorite_color": row["favorite_color"] or "N/A",
            "avg_carat": round(float(row["avg_carat"] or 0), 3),
            "predictions_this_month": row["predictions_this_month"] or 0,
        }

    @app.route("/profile")
    @login_required
    def profile():
        connection = get_db()
        user = connection.execute(
            "SELECT username, email, created_at FROM users WHERE id = ?", (current_user.id,)
        ).fetchone()
        stats = get_user_stats(current_user.id)

        return render_template("profile.html", user=user, stats=stats)

    @app.route("/dashboard")
    @login_required
    def dashboard():
        connection = get_db()
        raw_page = request.args.get("page", "1")
        if not raw_page.isascii() or not raw_page.isdecimal() or len(raw_page) > 9:
            abort(400, description="Page must be a positive integer.")
        page = int(raw_page)
        if page < 1:
            abort(400, description="Page must be a positive integer.")
        page_size = 50
        total_predictions = connection.execute(
            "SELECT COUNT(*) FROM predictions WHERE user_id = ?",
            (current_user.id,),
        ).fetchone()[0]
        pages = max(1, math.ceil(total_predictions / page_size))
        if page > pages:
            abort(404)

        rows = connection.execute(
            "SELECT specifications, price, model_version, created_at FROM predictions "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (current_user.id, page_size, (page - 1) * page_size),
        ).fetchall()

        predictions = []
        for row in rows:
            timestamp = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            predictions.append({
                **dict(row),
                "specifications": json.loads(row["specifications"]),
                "created_at": timestamp.astimezone(timezone.utc).isoformat(),
            })

        # Get unique cuts and colors for filters
        cuts = connection.execute(
            f"SELECT DISTINCT {json_value('cut')} FROM predictions WHERE user_id = ? ORDER BY 1",
            (current_user.id,)
        ).fetchall()
        cuts = [c[0] for c in cuts if c[0]]

        colors = connection.execute(
            f"SELECT DISTINCT {json_value('color')} FROM predictions WHERE user_id = ? ORDER BY 1",
            (current_user.id,)
        ).fetchall()
        colors = [c[0] for c in colors if c[0]]

        stats = get_user_stats(current_user.id)

        return render_template(
            "dashboard.html",
            predictions_json=predictions,
            cuts_json=cuts,
            colors_json=colors,
            stats=stats,
            cuts=cuts,
            colors=colors,
            page=page,
            pages=pages,
        )

    @app.route("/admin/insights")
    @admin_required
    def admin_insights():
        connection = get_db()
        today = datetime.now(timezone.utc).date()
        date_expr = utc_date()

        # Total users
        total_users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]

        # Total predictions
        total_predictions = connection.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]

        # Average prediction price
        avg_price = connection.execute("SELECT AVG(price) FROM predictions").fetchone()[0] or 0

        # Active users (made prediction in last 30 days)
        active_users = connection.execute(
            f"SELECT COUNT(DISTINCT user_id) FROM predictions WHERE {date_expr} >= ?",
            ((today - timedelta(days=30)).isoformat(),),
        ).fetchone()[0]

        # Predictions by day (last 60 days)
        predictions_by_day = {}
        rows = connection.execute(
            f"SELECT {date_expr} as date, COUNT(*) FROM predictions "
            f"WHERE {date_expr} >= ? GROUP BY date ORDER BY date",
            ((today - timedelta(days=60)).isoformat(),),
        ).fetchall()
        for date, count in rows:
            predictions_by_day[date] = count

        # Users by day (last 60 days)
        users_by_day = {}
        rows = connection.execute(
            f"SELECT {date_expr} as date, COUNT(*) FROM users "
            f"WHERE {date_expr} >= ? GROUP BY date ORDER BY date",
            ((today - timedelta(days=60)).isoformat(),),
        ).fetchall()
        for date, count in rows:
            users_by_day[date] = count

        # Top cuts
        cuts_dist = {}
        rows = connection.execute(
            f"SELECT {json_value('cut')} AS prediction_cut, COUNT(*) "
            "FROM predictions GROUP BY prediction_cut ORDER BY COUNT(*) DESC, prediction_cut"
        ).fetchall()
        for cut, count in rows:
            if cut:
                cuts_dist[cut] = count

        # Top colors
        colors_dist = {}
        rows = connection.execute(
            f"SELECT {json_value('color')} AS prediction_color, COUNT(*) "
            "FROM predictions GROUP BY prediction_color ORDER BY COUNT(*) DESC, prediction_color"
        ).fetchall()
        for color, count in rows:
            if color:
                colors_dist[color] = count

        # Top clarity
        clarity_rows = connection.execute(
            f"SELECT {json_value('clarity')} AS prediction_clarity, COUNT(*) "
            "FROM predictions GROUP BY prediction_clarity "
            "ORDER BY COUNT(*) DESC, prediction_clarity LIMIT 1"
        ).fetchone()

        # Average carat
        avg_carat = connection.execute(
            f"SELECT AVG({json_value('carat')}) FROM predictions"
        ).fetchone()[0] or 0

        # Model info
        model_info = connection.execute("SELECT version, row_count, updated_at FROM active_model WHERE id = 1").fetchone()

        insights = {
            "total_users": total_users,
            "total_predictions": total_predictions,
            "avg_prediction_price": float(avg_price),
            "active_users_30d": active_users,
            "top_color": (
                max(colors_dist, key=colors_dist.get) if colors_dist else "N/A",
                max(colors_dist.values()) if colors_dist else 0,
            ),
            "top_cut": max(cuts_dist.items(), key=lambda item: item[1]) if cuts_dist else ("N/A", 0),
            "top_clarity": (clarity_rows[0] if clarity_rows else "N/A", clarity_rows[1] if clarity_rows else 0),
            "avg_carat": round(float(avg_carat), 2),
            "training_rows": model_info[1] if model_info else 0,
            "model_version": model_info[0] if model_info else "N/A",
            "model_updated": (
                model_info[2][:10] if model_info and model_info[2] else "N/A"
            ),
        }

        return render_template(
            "admin_insights.html",
            insights=insights,
            predictions_by_day=predictions_by_day,
            users_by_day=users_by_day,
            cuts_distribution=cuts_dist,
            colors_distribution=colors_dist,
        )

    @app.route("/admin/analytics")
    @admin_required
    def admin_analytics():
        connection = get_db()
        today = datetime.now(timezone.utc).date()
        date_expr = utc_date()

        # Total users
        total_users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]

        # Total predictions
        total_predictions = connection.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]

        # Average prediction price
        avg_price = connection.execute("SELECT AVG(price) FROM predictions").fetchone()[0] or 0

        # Active users (made prediction in last 30 days)
        active_users = connection.execute(
            f"SELECT COUNT(DISTINCT user_id) FROM predictions WHERE {date_expr} >= ?",
            ((today - timedelta(days=30)).isoformat(),),
        ).fetchone()[0]

        # Predictions by day (last 90 days)
        predictions_by_day = {}
        rows = connection.execute(
            f"SELECT {date_expr} as date, COUNT(*) FROM predictions "
            f"WHERE {date_expr} >= ? GROUP BY date ORDER BY date",
            ((today - timedelta(days=90)).isoformat(),),
        ).fetchall()
        for date, count in rows:
            predictions_by_day[date] = count

        # Users by day (last 90 days)
        users_by_day = {}
        rows = connection.execute(
            f"SELECT {date_expr} as date, COUNT(*) FROM users "
            f"WHERE {date_expr} >= ? GROUP BY date ORDER BY date",
            ((today - timedelta(days=90)).isoformat(),),
        ).fetchall()
        for date, count in rows:
            users_by_day[date] = count

        # Price buckets
        price_buckets = [
            connection.execute("SELECT COUNT(*) FROM predictions WHERE price < 2000").fetchone()[0],
            connection.execute("SELECT COUNT(*) FROM predictions WHERE price >= 2000 AND price < 5000").fetchone()[0],
            connection.execute("SELECT COUNT(*) FROM predictions WHERE price >= 5000 AND price < 10000").fetchone()[0],
            connection.execute("SELECT COUNT(*) FROM predictions WHERE price >= 10000").fetchone()[0],
        ]

        # Carat buckets
        carat = json_value("carat")
        carat_buckets = [
            connection.execute(f"SELECT COUNT(*) FROM predictions WHERE {carat} < 0.5").fetchone()[0],
            connection.execute(f"SELECT COUNT(*) FROM predictions WHERE {carat} >= 0.5 AND {carat} < 1").fetchone()[0],
            connection.execute(f"SELECT COUNT(*) FROM predictions WHERE {carat} >= 1 AND {carat} < 2").fetchone()[0],
            connection.execute(f"SELECT COUNT(*) FROM predictions WHERE {carat} >= 2 AND {carat} < 5").fetchone()[0],
            connection.execute(f"SELECT COUNT(*) FROM predictions WHERE {carat} >= 5").fetchone()[0],
        ]

        # Top cuts
        cuts_dist = {}
        rows = connection.execute(
            f"SELECT {json_value('cut')} AS prediction_cut, COUNT(*) "
            "FROM predictions GROUP BY prediction_cut ORDER BY COUNT(*) DESC, prediction_cut"
        ).fetchall()
        for cut, count in rows:
            if cut:
                cuts_dist[cut] = count

        # Top colors
        colors_dist = {}
        rows = connection.execute(
            f"SELECT {json_value('color')} AS prediction_color, COUNT(*) "
            "FROM predictions GROUP BY prediction_color ORDER BY COUNT(*) DESC, prediction_color"
        ).fetchall()
        for color, count in rows:
            if color:
                colors_dist[color] = count

        # Model info
        model_info = connection.execute("SELECT version, row_count FROM active_model WHERE id = 1").fetchone()

        insights = {
            "total_users": total_users,
            "total_predictions": total_predictions,
            "avg_prediction_price": float(avg_price),
            "active_users_30d": active_users,
            "training_rows": model_info[1] if model_info else 0,
            "model_version": model_info[0] if model_info else "N/A",
        }

        return render_template(
            "admin_analytics.html",
            insights=insights,
            predictions_by_day=predictions_by_day,
            users_by_day=users_by_day,
            price_buckets=price_buckets,
            carat_buckets=carat_buckets,
            cuts_distribution=cuts_dist,
            colors_distribution=colors_dist,
        )

    @app.route("/admin", methods=["GET", "POST"])
    @admin_required
    def admin():
        form = UploadForm()
        if form.validate_on_submit():
            connection = get_db()
            try:
                uploaded, cleaning = read_csv(form.csv_file.data.stream)
                # Serialize dataset changes so two uploads cannot overwrite an append.
                begin_write(connection)
                previous_rows = connection.execute("SELECT COUNT(*) FROM diamonds").fetchone()[0]
                if form.mode.data == "append":
                    existing_rows = connection.execute(
                        'SELECT carat, cut, color, clarity, depth, "table", price, x, y, z '
                        "FROM diamonds",
                    ).fetchall()
                    existing = pd.DataFrame([tuple(row) for row in existing_rows], columns=COLUMNS)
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
                version = int(previous["version"]) + 1 if previous else 1
                updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                metrics_json = json.dumps(metrics, allow_nan=False)
                connection.execute("DELETE FROM diamonds")
                connection.executemany(
                    'INSERT INTO diamonds (uploaded_by, carat, cut, color, clarity, depth, "table", '
                    "price, x, y, z) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (current_user.id,) + tuple(row)
                        for row in combined[COLUMNS].itertuples(index=False, name=None)
                    ],
                )
                connection.execute(
                    "INSERT INTO active_model "
                    "(id, version, model, row_count, metrics, updated_at) "
                    "VALUES (1, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                    "version = excluded.version, model = excluded.model, "
                    "row_count = excluded.row_count, metrics = excluded.metrics, "
                    "updated_at = excluded.updated_at",
                    (
                        version,
                        model,
                        len(combined),
                        metrics_json,
                        updated_at,
                    ),
                )
                connection.execute(
                    "INSERT INTO dataset_updates (user_id, uploaded_by, administrator, model_version, mode, "
                    "filename, uploaded_rows, invalid_rows, duplicate_rows, previous_rows, "
                    "training_rows, metrics, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        current_user.id,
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
            except (ValueError, sqlite3.Error, psycopg2.Error, pd.errors.DatabaseError):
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
                         "(SELECT l.login_time FROM login_events l WHERE l.user_id = u.id "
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
                "query": "SELECT id, account, user_id, event, login_time FROM login_events ORDER BY id DESC",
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
                        int(active["version"]),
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

    @app.route("/export-predictions")
    @login_required
    def export_predictions():
        connection = get_db()
        rows = connection.execute(
            "SELECT specifications, price, model_version, created_at FROM predictions "
            "WHERE user_id = ? ORDER BY id DESC",
            (current_user.id,),
        ).fetchall()

        if not rows:
            flash("No predictions to export.", "warning")
            return redirect(url_for("predict"))

        data = []
        for row in rows:
            specs = json.loads(row["specifications"])
            data.append({
                "Date": row["created_at"],
                "Carat": specs.get("carat"),
                "Cut": specs.get("cut"),
                "Color": specs.get("color"),
                "Clarity": specs.get("clarity"),
                "Depth (%)": specs.get("depth"),
                "Table (%)": specs.get("table"),
                "Length x (mm)": specs.get("x"),
                "Width y (mm)": specs.get("y"),
                "Height z (mm)": specs.get("z"),
                "Predicted Price ($)": row["price"],
                "Model Version": row["model_version"],
            })

        df = pd.DataFrame(data)
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        csv_buffer.seek(0)

        return send_file(
            io.BytesIO(csv_buffer.getvalue().encode()),
            mimetype="text/csv",
            as_attachment=True,
            download_name=f"predictions_{datetime.now().strftime('%Y-%m-%d')}.csv"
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
        message = (
            "The complete upload request must be smaller than 4 MB."
            if app.config["VERCEL"] else "CSV uploads must be smaller than 16 MiB."
        )
        return render_template("error.html", message=message), 413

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
            data={"username": username, "email": f"{username}@admin.local", "password": password, "confirm_password": password},
            meta={"csrf": False},
        )
        if not form.validate():
            raise click.ClickException(
                "; ".join(f"{name}: {', '.join(errors)}" for name, errors in form.errors.items())
            )
        connection = get_db()
        password_hash = generate_password_hash(password, method="pbkdf2:sha256")
        try:
            begin_write(connection)
            if account_identifier_taken(connection, username, form.email.data):
                connection.rollback()
                raise click.ClickException("That username or email is already taken.")
            connection.execute(
                "INSERT INTO users (username, email, password_hash, is_admin) VALUES (?, ?, ?, 1)",
                (username, form.email.data, password_hash),
            )
            connection.commit()
        except (sqlite3.IntegrityError, psycopg2.IntegrityError) as error:
            connection.rollback()
            raise click.ClickException("That username already exists.") from error
        click.echo("Administrator created.")

    return app

app = create_app()
