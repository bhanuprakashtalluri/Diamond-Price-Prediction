# Features and user workflows

[Documentation index](README.md) | [Project README](../README.md)

## Features

### Authentication & Access Control
- **Self-service registration** with separate Username and optional Email address fields; email-form usernames remain supported for compatibility (up to 254 characters)
- **Username or email sign-in**, with case-insensitive identifier checks across both fields
- **Secure login system** with hashed passwords and CSRF protection
- **Role-based access control** (Admin vs Regular users)
- **Initial admin setup** via UI with one-time setup protection
- **Admin account management** for creating additional administrator accounts
- **Session management** with signed cookies, HttpOnly, SameSite=Lax, and CSRF-protected POST logout

### Dataset Management
- **CSV file upload** with drag-and-drop or file picker interface
- **Automatic data cleaning pipeline**:
  - Whitespace trimming and category normalization
  - Missing value detection and removal
  - Duplicate record elimination
  - Numeric validation and range checking
  - Zero-dimension detection and removal
  - Support for extra columns (safely ignored)
- **Append or Replace modes** for dataset updates
- **Transactional updates** - failed operations preserve previous dataset and model
- **Cleaning audit trail** with detailed per-column invalid row counts
- **Support for large datasets** (up to 100,000 rows)

### Machine Learning
- **Random Forest regression model** (80 trees)
- **Automatic model training** on dataset upload/replacement
- **One-hot categorical encoding** for feature preprocessing
- **Train/test validation** with 80/20 holdout split
- **Performance metrics**: MAE, RMSE, R² on test set
- **Model versioning** - tracks model creation date and training parameters
- **Persistent model storage** using scikit-learn pickle serialization

### User Predictions
- **Price estimation interface** for authenticated users
- **Input validation** for all diamond specifications
- **Real-time predictions** using the active model
- **Prediction history** - users can view their own prediction records
- **Recent estimates** - the latest 20 records appear on the prediction page
- **Personal dashboard and profile** - charts, summary statistics, and favorite categories
- **CSV export** - all of the signed-in user's predictions, with stored prices in USD
- **USD/INR display** - currency switching does not change stored historical prices
- **Admin prediction oversight** - admins can review all user predictions

### Administrative Dashboard
- **Dataset management panel** for uploading and monitoring training data
- **Database dashboard** with 6 views:
  - **Metrics**: MAE/RMSE as percentages of the holdout mean price, plus the raw R² score
  - **Users**: Read-only account roles, prediction counts, and last successful login
  - **Diamonds**: Current training dataset records
  - **Updates**: Dataset modification history
  - **Login Events**: Authentication audit trail
  - **Predictions**: All user predictions and specifications
- **Paginated data views** (50 records per page)
- **Tab-based navigation** for seamless dashboard browsing
- **System insights and analytics** with usage trends and global category distributions
- **Audit logging** for dataset updates, login attempts, and logouts

Charts load the pinned Chart.js 4.4.0 script from jsDelivr. The content security
policy permits that script and authorizes chart initialization with a fresh
per-request nonce; arbitrary inline scripts and event handlers remain blocked.
Inline styles are permitted for the current templates. The user dashboard charts
and filters apply to the current 50-record page, while summary statistics cover
the user's full history. Admin trend filters cover the available 90-day history;
distribution charts remain all-time.
Dashboard timestamps include an explicit UTC offset so date filters work
consistently across browser timezones.

New accounts cannot reuse another account's username or email as either sign-in
identifier (case-insensitive). Existing overlapping identifiers are checked against
the supplied password; if multiple accounts still match, sign-in requires a unique
username or email instead of silently choosing an account.

### Security
- **Password hashing** with PBKDF2-SHA256
- **CSRF token protection** on all forms
- **SQL injection prevention** via parameterized queries
- **Session cookies** signed with the configured secret, with HttpOnly and SameSite=Lax; HTTPS-only cookies require deployment configuration
- **Dataset and authentication audit trails**
- **Role-based route protection** - unauthorized access denied
- **Password requirements** (12-128 character range)
