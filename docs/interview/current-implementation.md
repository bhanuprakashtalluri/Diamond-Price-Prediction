# Current implementation reference

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## CURRENT IMPLEMENTATION REFERENCE

### Running the application

From the repository root, activate your virtual environment, install
`requirements.txt`, and run:

```bash
python -m flask --app app:create_app run --port 3005
```

`.flaskenv` also selects the factory and port 3005. `./run.sh start` is a local
development convenience; Flask's development server is not a production server.
The application targets local development and small-scale use, not an already
hardened public deployment.

### Accounts and routes

| Route | Access | Behavior |
|-------|--------|----------|
| `/setup-admin` | First run only | Creates the first admin; returns 404 once an admin exists |
| `/register` | Anonymous | Creates regular users, regardless of posted role fields |
| `/login` | Anonymous | Username or email sign-in; records credential-check success/failure |
| `/logout` | Authenticated POST | Requires CSRF and removes Flask-Login authentication markers |
| `/predict` | Authenticated | GET form/history; POST validates, predicts, saves, and redirects |
| `/dashboard` | Authenticated | Four charts over the current 50-record page; full-history summaries |
| `/profile` | Authenticated | Read-only account details and prediction statistics |
| `/export-predictions` | Authenticated | All of the current user's predictions as USD CSV |
| `/admin` | Admin | CSV append/replace and model training |
| `/admin/create-admin` | Admin | Creates another administrator |
| `/admin/database` | Admin | Six read-only views: metrics, users, diamonds, updates, logins, predictions |
| `/admin/insights` | Admin | Global statistics, category favorites, and 60-day trends |
| `/admin/analytics` | Admin | Six charts; date filters affect 90-day trends, not all-time distributions |

Creation forms label the fields **Username** and optional **Email address**.
Email-form usernames remain accepted for compatibility. Sign-in is case-insensitive.
Registration, admin setup, admin creation, and the CLI reject identifiers that
overlap another account's username or email under lowercase comparison.
Existing overlapping identifiers are checked against the supplied password; if
multiple accounts match, authentication fails explicitly and requests a unique
identifier. Passwords must be 12-128 characters; no composition rule is imposed.
Fallback emails are identifiers, not verified or necessarily deliverable addresses.

### Persistence, upgrades, and privacy

- [db.py](../../db.py) uses the factory's `DATABASE` setting (default
  `instance/diamonds.sqlite`), reuses a connection through Flask `g`, and closes it
  on teardown.
- Seven tables are initialized: `users`, `diamonds`, `predictions`,
  `dataset_updates`, `login_events`, `active_model`, and legacy `model_metrics`.
- Current training stores the serialized pipeline and metrics JSON in
  `active_model`, and copies metrics to the upload audit in `dataset_updates`.
  `model_metrics` is not the active model store.
- Predictions use `specifications` JSON, `price`, integer `model_version`, and
  `created_at`; scalar prediction columns remain for compatibility.
- Prediction history, profile, dashboard, and export queries are scoped to
  `current_user.id`. Admin views can inspect all users' predictions.
- Startup upgrades and table rebuilds run in a transaction before indexes are
  created. Existing IDs, sequences, hashes, prices, timestamps, and supported
  legacy records are preserved; failures roll back.
- Missing historical model versions remain unknown. Old login records are marked
  `legacy`, not guessed to be successful logins.

**Accepted legacy limitation:** when an old users table has no emails,
case-distinct usernames such as `BUYER` and `buyer` produce the same generated
lowercase email. The uniqueness violation blocks startup and rolls the upgrade
back. Back up and reconcile such legacy data before upgrading. New accounts
created through the current app cannot produce this case.

### Charts, currencies, and security boundaries

- Chart.js 4.4.0 loads from a pinned jsDelivr URL. Chart initialization scripts use
  per-request CSP nonces; arbitrary inline scripts and event handlers are blocked.
  Inline styles remain permitted for existing templates.
- JSON chart payloads use Jinja `tojson` and `application/json` blocks. Charts are
  destroyed before rerendering so repeated filters do not reuse occupied canvases.
- Dashboard payload timestamps include a UTC offset. Timeline labels and values
  are sorted together. Dashboard filters apply only to the current page; summary
  statistics cover full history.
- USD is stored and exported. INR is a display conversion using an hourly
  in-process exchange-rate cache, with a fallback of 83 INR per USD on lookup
  failure; this is approximate, not a financial quote.
- Password hashes use `pbkdf2:sha256`. Flask sessions are signed client-side
  cookies, not encrypted or server-side sessions. HttpOnly and SameSite=Lax are
  configured; HTTPS-only cookies require `SESSION_COOKIE_SECURE=True` for an
  HTTPS deployment.
- Login throttling, password recovery, background training, and a persistent
  automated browser test suite are not implemented.

### Verification

The latest review ran **69 passing pytest tests**, including legacy upgrade and
rollback, cross-field account collisions, latest successful login timestamps,
UTC chart payloads, CSV privacy/content, CSRF nonces, and pagination.
Run `python -m pytest -q` from the repository root after code changes.

Additional browser click-throughs covered setup, sign-in, training uploads, all
database tabs, repeated chart filters, profile, currency switching, and 51-record
pagination (50 + 1). CSV HTTP content and headers passed; browser-managed download
completion remained unverified because the browser tool timed out. These manual
checks do not imply automated end-to-end coverage.

The macOS system Python used during review emitted urllib3's LibreSSL
`NotOpenSSLWarning`. It did not fail the suite; use an OpenSSL-backed Python
environment to address the environment warning.
