# Testing, performance, and deployment limits

[Documentation index](README.md) | [Project README](../README.md)

## Testing

### Running Tests

```bash
# Run all tests
python -m pytest tests/ -v

# Run specific test
python -m pytest tests/test_app.py::test_name -v
```

### Test Coverage

The current test suite contains **69 tests**, last verified passing during the
functional review. Run it again after changing code. It covers:

- **Authentication**: Registration, login, password validation
- **Admin Setup**: First-run setup, role management
- **Account Management**: Admin account creation, role verification
- **Security**: CSRF protection, password hashing
- **CSV Processing**: Data cleaning, validation, deduplication
- **Dataset Operations**: Append mode, replace mode, transaction rollback
- **Machine Learning**: Model training, predictions, metrics
- **Data Integrity**: Row ID exclusion, duplicate handling
- **Persistence**: Database transactions, model storage
- **Authorization**: Route protection, role-based access
- **Dashboard**: Pagination, aggregate/category counts, and explicit UTC chart timestamps
- **Audit Trail**: Login events, prediction history
- **Account identifiers**: Cross-field collisions in registration, setup, admin UI, and CLI; safe handling of pre-existing overlaps
- **Migration**: Legacy data and ID preservation, repeated startup, new writes after upgrade, and rollback on failure
- **Charts/CSP**: Per-request initialization nonces and authorized script sources
- **CSV export**: Response headers, stored values, and user isolation

Browser click-through validation additionally exercised setup/sign-in,
CSV training upload, database tabs, repeated chart filters, profile, currency
switching, and 51-record pagination (50 + 1). These checks are not a persistent
automated end-to-end browser suite. CSV response content and headers were verified;
browser-managed download completion could not be confirmed by the browser tool.

If urllib3 reports `NotOpenSSLWarning` under the macOS system Python using
LibreSSL, use a Python environment linked against a supported OpenSSL version.
The warning occurred in the review environment; it was not a test failure.

## Performance Considerations

### Vercel and Neon

Connect a fresh Neon PostgreSQL database to the Vercel project. Set these
environment variables for the target deployment environment:

- `DATABASE_URL`: the PostgreSQL connection string supplied by the integration.
- `SECRET_KEY`: a long, random, stable secret for signing sessions.
- `ADMIN_SETUP_TOKEN`: a separate long, random secret required to create the
  first administrator at `/setup-admin`. Keep it configured after setup.

Generate secrets privately and never commit or share them. The database starts
empty; existing SQLite accounts and data are not imported. Create the first
administrator promptly. This app still lacks production features such as login
throttling and account recovery.

On Vercel, the complete upload request must be below 4,000,000 bytes. Training
still runs synchronously and may exceed function duration or memory limits,
even for smaller files. Large exports may also exceed Vercel response limits.
The deployment uses HTTPS-only session cookies.

To run the PostgreSQL integration test, use a **disposable test database or
branch**, not production. Set `TEST_DATABASE_URL` privately in the shell and run
`python -m pytest -q tests/test_postgres.py`. The test creates and removes its
own schema and requires permission to create schemas. Use a direct connection if
the provider's pooler does not support connection options.

### Synchronous Training

⚠️ **Important**: Model training runs synchronously inside the upload request and
holds a SQLite write lock or PostgreSQL advisory lock until publication completes or rolls back.

- The upload request waits for cleaning, training, and publication.
- SQLite writes (including saved predictions and login audits) may wait or fail on lock timeout.
- PostgreSQL account creation and other dataset uploads wait on the advisory lock.
- Read availability depends on the database lock state and server worker configuration.
- Training time depends on hardware and dataset shape; no timing guarantees are provided.

### Scaling Recommendations

For production use, consider:

1. **Background Training**
   - Implement task queue (Celery, RQ)
   - Train models asynchronously
   - Notify admins when training completes

2. **Database Upgrade**
   - SQLite serializes writes; assess lock contention before increasing concurrent write traffic
   - Migrate to PostgreSQL, MySQL, or other server database
   - Implement connection pooling

3. **Performance Optimization**
   - Add caching layer for predictions
   - Implement model versioning and selection
   - Use read replicas for dashboard queries

4. **Security Hardening**
   - Add HTTPS/TLS encryption
   - Implement login throttling and account lockout
   - Add account recovery mechanisms
   - Deploy behind reverse proxy (Nginx, Apache)
   - Use production WSGI server (Gunicorn, uWSGI)

5. **Monitoring & Logging**
   - Add application logging
   - Monitor database size
   - Track training performance
   - Alert on errors

### Local Development Limitations

This application is optimized for local development and small-scale use:

- **Not suitable** as an internet-facing production service without additional hardening
- **SQLite concurrency** limited to single writer
- **Synchronous training** ties up the upload request and can block other database writers
- **No horizontal scaling** support
- **Privacy enforcement** via application code, not encryption
- **Chart dependency** on the pinned jsDelivr script; offline/CDN failures can prevent chart rendering
- **Currency conversion** uses an hourly in-process USD/INR cache; lookup failures fall back to 83 INR per USD for the cache interval. INR displays are approximate; exports remain USD
- **Accepted legacy-upgrade edge case** for conflicting generated emails, described under [Existing Database Upgrades](database.md#existing-database-upgrades)

---

See [architecture](architecture.md) and [features](features.md) for additional context.
