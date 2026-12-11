# Database operations and upgrades

[Documentation index](README.md) | [Project README](../README.md)

## Existing Database Upgrades

Back up `instance/diamonds.sqlite` before starting a newer application version.
Startup migrations run in a transaction, before index creation. They preserve
supported legacy account password hashes, prediction specifications/prices/dates,
dataset audits, authentication records, and auto-increment sequences.

- Legacy `password` values are treated as existing password hashes, not plaintext.
- Legacy `table_pct` columns are renamed to `"table"`.
- Predictions without a recorded model version display `Unknown`; no version is invented.
- Old login records retain their dates and are marked `legacy`, not assumed to be successful logins.
- Missing emails receive generated fallback identifiers; these are not verified or deliverable contact addresses.

**Accepted legacy limitation:** an older users table without emails can contain
case-distinct usernames such as `BUYER` and `buyer`. Their generated lowercase
emails collide, so the upgrade fails and rolls back, preventing startup until the
legacy data is reconciled. This does not arise from new account creation through
the current registration or admin flows.

## Database Management

### Database Location

Local SQLite database stored at: `instance/diamonds.sqlite`. When `DATABASE_URL`
is configured, the application instead connects to PostgreSQL. Its PostgreSQL
schema is initialized for a fresh database; existing SQLite data is not migrated.

This directory is excluded from Git and should be:
- **Backed up regularly** to preserve accounts, training data, and history
- **Kept private** - contains sensitive user and business data
- **Encrypted at rest** if stored on untrusted systems

### Admin Dashboard Access

Sign in as administrator and access the database dashboard at:
**http://localhost:3005/admin/database**

### Dashboard Views

#### 1. **Metrics Tab**
- Current model performance (MAE/RMSE normalized percentages and a raw R² score)
- Dataset size statistics
- Training completion timestamp

#### 2. **Users Tab**
- Account ID and username/email identifier
- Admin status (Admin / Regular user)
- Prediction count per user
- Latest recorded successful login time, not the registration date

#### 3. **Diamonds Tab**
- Current training dataset records
- All 10 dataset columns displayed (9 input features plus the target price)
- Ordered by record ID; interactive column sorting is not implemented
- Shows exactly what the model was trained on

#### 4. **Updates Tab**
- Complete dataset modification history
- Administrator who made the change
- Upload mode (Append/Replace)
- Original and cleaned row counts
- Duplicate count
- Training metrics at time of update
- Timestamp

#### 5. **Login Events Tab**
- Authentication event log
- Username
- Login timestamp
- Failed login attempts are also tracked
- No passwords or hashes stored in audit trail

#### 6. **Predictions Tab**
- All user predictions
- User account name
- Input specifications (all 9 feature values)
- Predicted price (in USD)
- Model version used
- Prediction timestamp

### Direct Database Access

For advanced queries, open the SQLite file directly:

```bash
sqlite3 instance/diamonds.sqlite
```

#### Useful Queries

```sql
-- View all tables
.tables

-- User management
SELECT id, username, email, is_admin FROM users;
SELECT username, COUNT(p.id) AS prediction_count FROM users u
  LEFT JOIN predictions p ON u.id = p.user_id
  GROUP BY u.id;

-- Dataset information
SELECT COUNT(*) as total_rows FROM diamonds;
SELECT carat, cut, color, clarity, price FROM diamonds LIMIT 20;

-- Dataset history
SELECT administrator, mode, uploaded_rows, invalid_rows, duplicate_rows,
       training_rows, created_at
  FROM dataset_updates ORDER BY id DESC;

-- Audit trail
SELECT u.username, COUNT(*) as login_count FROM login_events le
  JOIN users u ON le.user_id = u.id
  WHERE le.event = 'success'
  GROUP BY u.id;
```

### Important Notes

- **Modify only via UI**: Use the admin dashboard to manage datasets, not direct SQL edits
- **Do not edit**: Password hashes or model blobs (binary data)
- **Backup regularly**: SQLite file is single point of data storage
- **Privacy**: Filesystem access to SQLite can expose sensitive data
- **Never share**: Database file or upload to untrusted locations
- **Model management**: Retraining overwrites previous model
