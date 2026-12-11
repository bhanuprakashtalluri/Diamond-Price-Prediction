# Source code reading guide

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## CODE WALKTHROUGHS

### Reading the real authentication implementation

Follow [app.py](../../app.py), [forms.py](../../forms.py), and
[db.py](../../db.py) rather than copying an abbreviated route implementation.

1. `RegisterForm` trims identifiers, validates optional email, and checks password
   length/confirmation. The posted role is not used to grant admin access.
2. `register()` computes a `pbkdf2:sha256` hash and acquires `BEGIN IMMEDIATE`.
3. `account_identifier_taken()` checks both proposed fields against both stored
   identifier fields with lowercase comparison.
4. The handler inserts `users.password_hash` and commits, or rolls back and
   displays an error. Successful registration redirects to sign-in.
5. `login()` retrieves username/email candidates and checks their password hashes.
   Exactly one match may authenticate; multiple matches are rejected explicitly.
6. `record_login()` stores the attempted account identifier, event, and known
   user ID, never the supplied password.
7. `login_user(User(row))` writes authentication markers into the signed cookie
   session. Admins redirect to `/admin`; regular users redirect to `/predict`.
8. POST `/logout` requires CSRF, records a logout event, and removes Flask-Login
   authentication markers.

### Following a prediction

1. `PredictionForm` validates finite numeric ranges and allowed categories.
2. `predict()` loads the fitted pipeline from `active_model` and predicts from
   the nine inputs in `FEATURES` order.
3. It rejects non-finite/non-positive model output, stores an immutable
   specification/price/version/time snapshot, and redirects to GET `/predict`.
4. History queries use the current user's ID; currency switching affects display
   only. CSV export includes all of that user's records with stored USD prices.
5. `dashboard()` normalizes chart timestamps to explicit UTC and sends at most
   50 predictions; summary statistics are computed over the user's full history.
