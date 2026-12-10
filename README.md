# Diamond Price Prediction Application

A production-ready Flask web application for diamond price prediction using machine learning. The system provides comprehensive user authentication, dataset management, model training, and price prediction capabilities with detailed administrative oversight.

## Table of Contents

- [Features](#features)
- [Architecture](#architecture)
- [Getting Started](#getting-started)
- [CSV Data Format](#csv-data-format)
- [Data Processing](#data-processing)
- [Machine Learning Model](#machine-learning-model)
- [Database Management](#database-management)
- [API Routes](#api-routes)
- [Testing](#testing)
- [Performance Considerations](#performance-considerations)

## Features

### Authentication & Access Control
- **Self-service registration** with username or email (up to 254 characters)
- **Secure login system** with hashed passwords and CSRF protection
- **Role-based access control** (Admin vs Regular users)
- **Initial admin setup** via UI with one-time setup protection
- **Admin account management** for creating additional administrator accounts
- **Session management** with secure cookies and logout functionality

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
- **Admin prediction oversight** - admins can review all user predictions

### Administrative Dashboard
- **Dataset management panel** for uploading and monitoring training data
- **Database dashboard** with 6 views:
  - **Metrics**: Model performance (MAE, RMSE, R² percentages)
  - **Users**: Account management and activity summary
  - **Diamonds**: Current training dataset records
  - **Updates**: Dataset modification history
  - **Login Events**: Authentication audit trail
  - **Predictions**: All user predictions and specifications
- **Paginated data views** (50 records per page)
- **Tab-based navigation** for seamless dashboard browsing
- **Audit logging** for all administrative actions

### Security
- **Password hashing** with PBKDF2-SHA256
- **CSRF token protection** on all forms
- **SQL injection prevention** via parameterized queries
- **Session security** with secure cookies
- **Admin action audit trail** for compliance
- **Role-based route protection** - unauthorized access denied
- **Password requirements** (12-128 character range)

## Architecture

### Technology Stack
- **Backend**: Flask 3.1+ (Python 3.10+)
- **Database**: SQLite (local development)
- **ML Framework**: scikit-learn 1.5+
- **Data Processing**: pandas 2.2+
- **Frontend**: HTML5, CSS3, Vanilla JavaScript
- **Form Handling**: WTForms 1.2+
- **Authentication**: Flask-Login 0.6+
- **Security**: Flask-WTF (CSRF), Werkzeug (password hashing)

### Database Schema
The application uses 6 SQLite tables:

1. **users** - User accounts and authentication
2. **diamonds** - Processed training dataset records
3. **predictions** - User price predictions and specifications
4. **dataset_updates** - Dataset modification audit trail
5. **login_events** - Authentication event log
6. **model_metrics** - Model performance metrics

### Application Structure
```
Diamond-Price-Prediction/
├── app.py                 # Flask application and routes
├── db.py                  # Database initialization and schema
├── forms.py               # WTForms validation
├── ml.py                  # ML pipeline and data processing
├── requirements.txt       # Python dependencies
├── .flaskenv             # Flask configuration
├── templates/            # HTML templates
└── static/               # CSS, JavaScript, and assets
```

## Getting Started

### Prerequisites
- Python 3.10 or newer
- pip package manager
- ~50MB disk space for dependencies and database

### Installation
```bash
# Clone or navigate to the project directory
cd Diamond-Price-Prediction

# Create virtual environment
python3.10 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the application
./run.sh start
# OR manually:
FLASK_APP=app:create_app FLASK_ENV=development flask run
```

The application will be available at **http://localhost:3005**

### Initial Setup

1. **Create Administrator Account**
   - Navigate to http://localhost:3005/setup-admin
   - Enter a username or email address
   - Set a password (12-128 characters required)
   - Click "Set up administrator"

2. **Create Regular User Accounts**
   - Sign in as administrator
   - Regular users can self-register via the registration page
   - Admin users can also create additional admin accounts via the dashboard

3. **Upload Diamond Dataset**
   - Sign in as administrator
   - Navigate to "Manage dataset"
   - Upload a CSV file (see CSV schema below)
   - Choose "Append" (add to existing) or "Replace" (new dataset)
   - Review cleaning summary and training metrics

4. **Make Predictions**
   - Sign in as any user
   - Navigate to "Predictions"
   - Enter diamond specifications
   - Receive estimated price from the trained model
   - View prediction history

### Command-Line Admin Creation (Optional)

```bash
python -m flask create-admin --username myusername
```

This command securely prompts for password and confirmation.

### Configuration

The `.flaskenv` file sets the Flask application and default port:

```
FLASK_APP=app:create_app
FLASK_RUN_PORT=3005
```

Override the port: `flask run --port 3006`

Optionally set a stable `SECRET_KEY` environment variable for production use. Otherwise, the app generates a local secret file with restricted permissions.

## CSV Data Format

### Required Schema

The application expects CSV files with the following exact header names (case-sensitive):

```csv
carat,cut,color,clarity,depth,table,price,x,y,z
0.30,Ideal,D,IF,61.5,56,850,4.30,4.32,2.65
```

### Field Specifications

| Column | Type | Accepted Values | Range |
|--------|------|-----------------|-------|
| **carat** | Float | 0.01-10 | Diamond weight |
| **cut** | Category | Fair, Good, Very Good, Premium, Ideal | Quality rating |
| **color** | Category | D, E, F, G, H, I, J | Colorless to Light |
| **clarity** | Category | I1, SI2, SI1, VS2, VS1, VVS2, VVS1, IF | Included to Flawless |
| **depth** | Float | 1-100 | Percentage |
| **table** | Float | 1-100 | Percentage |
| **price** | Float | 1-10,000,000 | USD |
| **x** | Float | 0.01-30 | Millimeters |
| **y** | Float | 0.01-30 | Millimeters |
| **z** | Float | 0.01-30 | Millimeters |

### Upload Requirements

- **File format**: UTF-8 CSV
- **File size**: Up to 16 MB
- **Row limit**: Up to 100,000 source rows
- **Column order**: Any order (header names determine mapping)
- **Final dataset size**: 20-100,000 valid unique rows required for training
- **Column order does not matter** - the system maps by header name
- **Extra columns** are safely ignored
- **Row IDs** (if present) are excluded from training

## Data Processing

### Automatic Cleaning Pipeline

The system runs automatic data validation and cleaning on every upload:

#### 1. **Category Normalization**
   - Trims whitespace from category values
   - Collapses multiple spaces to single spaces
   - Normalizes capitalization to match accepted values
   - Examples: "IDEAL" → "Ideal", "d " → "D"

#### 2. **Numeric Conversion**
   - Converts string numbers to float values
   - Validates numeric formatting
   - Rejects non-numeric values in numeric columns

#### 3. **Missing Value Detection**
   - Identifies missing, empty, or null values
   - Removes rows with missing data
   - No imputation or guessing of values

#### 4. **Range Validation**
   - Validates all numeric values fall within accepted ranges
   - Rejects out-of-range values
   - Zero-dimension detection (x, y, z must be > 0)
   - Rejects values outside specification limits

#### 5. **Unknown Category Detection**
   - Validates category values against accepted list
   - Rejects unknown or misspelled categories
   - Case-insensitive matching after normalization

#### 6. **Duplicate Removal**
   - Identifies exact duplicates across all 10 columns
   - Removes duplicates from new upload
   - Removes duplicates when compared to existing dataset
   - Exact matching (price must also match for duplication)

#### 7. **Column Filtering**
   - Keeps only the 10 required columns
   - Safely ignores extra columns (e.g., row IDs)
   - Does not modify original source file

### Cleaning Report

After upload, the system displays a detailed report:
- **Original rows**: Count before processing
- **Valid rows**: Count after all cleaning
- **Rows removed**: Total invalid rows excluded
- **Duplicates**: Number of duplicate records removed
- **Per-column invalid counts**: Detailed invalid row counts for each column
- **Categories normalized**: Count of category value corrections

### Dataset Modes

**Append Mode**
- Combines new CSV rows with existing training data
- Deduplicates against existing dataset
- Retrains model with combined dataset
- Preserves user accounts and prediction history

**Replace Mode**
- Discards existing training data completely
- Trains model on new dataset only
- Preserves user accounts and prediction history
- Useful for retraining with new data sources

Both modes are **transactional** - if validation fails, the previous dataset and model remain unchanged.

## Machine Learning Model

### Algorithm Details

The application uses a **Random Forest Regression** model with the following configuration:

- **Algorithm**: Random Forest (Decision Tree Ensemble)
- **Number of Trees**: 80
- **Feature Encoding**: One-hot categorical encoding
- **Training Workers**: 2 (parallel processing)
- **Random State**: Fixed seed (reproducible results)
- **Depth Limits**: Applied for regularization
- **Categorical Features**: cut, color, clarity → binary features
- **Numeric Features**: carat, depth, table, x, y, z → standardized

### Training Process

1. **Data Preparation**
   - Clean and validate CSV data (see Data Processing section)
   - Apply one-hot encoding to categorical columns
   - Deduplicate before train/test split

2. **Train/Test Split**
   - 80% of data for training
   - 20% for validation metrics (holdout set)
   - Random seed for reproducibility

3. **Model Training**
   - Fit random forest on training data
   - Parallel training with 2 workers

4. **Model Evaluation**
   - Calculate MAE (Mean Absolute Error) on holdout set
   - Calculate RMSE (Root Mean Squared Error) on holdout set
   - Calculate R² (Coefficient of Determination) on holdout set
   - Store metrics in database

5. **Model Persistence**
   - Serialize trained model using pickle
   - Store in database as binary blob
   - Version model by creation timestamp

### Performance Metrics

**MAE (Mean Absolute Error)**
- Average prediction error in USD
- Example: MAE of 1,500 = average prediction off by $1,500
- Displayed as percentage of average training price

**RMSE (Root Mean Squared Error)**
- Penalizes larger errors more heavily
- Displayed as percentage of average training price
- More sensitive to outliers than MAE

**R² (Coefficient of Determination)**
- Proportion of variance explained by model
- Range: 0 to 1 (1.0 = perfect fit)
- Example: R² = 0.85 = model explains 85% of price variance

### Limitations & Considerations

- **Holdout metrics are indicative only** - especially with small datasets
- **Identical specifications, different prices** are retained as separate records
- **Predictions outside training range** may be unreliable
- **Model updates are destructive** - previous models are overwritten
- **Model versioning** is handled by training timestamp
- **Re-train after scikit-learn upgrades** - serialized models are version-sensitive
- **No hyperparameter tuning** applied
- **No grouped cross-validation** implemented
- **No uncertainty estimation** provided

## Database Management

### Database Location

SQLite database stored at: `instance/diamonds.sqlite`

This directory is excluded from Git and should be:
- **Backed up regularly** to preserve accounts, training data, and history
- **Kept private** - contains sensitive user and business data
- **Encrypted at rest** if stored on untrusted systems

### Admin Dashboard Access

Sign in as administrator and access the database dashboard at:
**http://localhost:3005/admin/database**

### Dashboard Views

#### 1. **Metrics Tab**
- Current model performance (MAE, RMSE, R² as percentages)
- Dataset size statistics
- Training completion timestamp
- Average diamond price

#### 2. **Users Tab**
- Username and email for each account
- Admin status (Admin / Regular user)
- Prediction count per user
- Last recorded login

#### 3. **Diamonds Tab**
- Current training dataset records
- All 10 features displayed
- Sortable by column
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
SELECT username, COUNT(*) as prediction_count FROM users u
  LEFT JOIN predictions p ON u.id = p.user_id
  GROUP BY u.id;

-- Dataset information
SELECT COUNT(*) as total_rows FROM diamonds;
SELECT carat, cut, color, clarity, price FROM diamonds LIMIT 20;

-- Dataset history
SELECT uploaded_by, cleaned_rows, duplicates_removed, uploaded_at 
  FROM dataset_updates ORDER BY uploaded_at DESC;

-- Audit trail
SELECT u.username, COUNT(*) as login_count FROM login_events le
  JOIN users u ON le.user_id = u.id
  GROUP BY u.id;
```

### Important Notes

- **Modify only via UI**: Use the admin dashboard to manage datasets, not direct SQL edits
- **Do not edit**: Password hashes or model blobs (binary data)
- **Backup regularly**: SQLite file is single point of data storage
- **Privacy**: Filesystem access to SQLite can expose sensitive data
- **Never share**: Database file or upload to untrusted locations
- **Model management**: Retraining overwrites previous model

## API Routes

### Authentication Routes

| Route | Method | Purpose |
|-------|--------|---------|
| `/` | GET | Home page |
| `/register` | GET/POST | User registration |
| `/login` | GET/POST | User login |
| `/logout` | GET | User logout |
| `/setup-admin` | GET/POST | Initial admin setup (one-time) |

### User Routes (Authenticated)

| Route | Method | Purpose |
|-------|--------|---------|
| `/predict` | GET/POST | Make diamond price predictions |

### Admin Routes (Admin Only)

| Route | Method | Purpose |
|-------|--------|---------|
| `/admin/create-admin` | GET/POST | Create additional admin accounts |
| `/admin` | GET/POST | Dataset management and upload |
| `/admin/database` | GET | Database dashboard |
| `/admin/database?view=metrics` | GET | Model metrics |
| `/admin/database?view=users` | GET | User management |
| `/admin/database?view=diamonds` | GET | Training dataset |
| `/admin/database?view=updates` | GET | Dataset history |
| `/admin/database?view=logins` | GET | Login audit log |
| `/admin/database?view=predictions` | GET | All predictions |

## Testing

### Running Tests

```bash
# Run all tests
python -m pytest tests/ -v

# Run specific test
python -m pytest tests/test_app.py::test_name -v

# Run with coverage
python -m pytest tests/ --cov=. -v
```

### Test Coverage

The test suite (48 tests) covers:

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
- **Dashboard**: Pagination, data display, filtering
- **Audit Trail**: Login events, prediction history

## Performance Considerations

### Synchronous Training

⚠️ **Important**: Model training is synchronous and blocks the application while running.

- **Small datasets (< 10,000 rows)**: < 1 second training
- **Medium datasets (10,000-100,000 rows)**: 10-60 seconds
- **Large files**: May hold database write lock during upload and training

### Scaling Recommendations

For production use, consider:

1. **Background Training**
   - Implement task queue (Celery, RQ)
   - Train models asynchronously
   - Notify admins when training completes

2. **Database Upgrade**
   - SQLite not suitable for concurrent users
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

- **Not suitable** as internet-facing service
- **SQLite concurrency** limited to single writer
- **Synchronous training** blocks all users
- **No horizontal scaling** support
- **Privacy enforcement** via application code, not encryption

---

For support, testing, or deployment guidance, refer to the architecture and feature documentation above.
