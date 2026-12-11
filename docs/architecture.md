# Application architecture

[Documentation index](README.md) | [Project README](../README.md)

## Architecture

### Technology Stack
- **Backend**: Flask 3.1+ (Python 3.10+)
- **Database**: SQLite (local development)
- **ML Framework**: scikit-learn 1.5+
- **Data Processing**: pandas 2.2+
- **Frontend**: HTML5, CSS3, Vanilla JavaScript
- **Form Handling**: Flask-WTF 1.2+ with WTForms
- **Authentication**: Flask-Login 0.6+
- **Security**: Flask-WTF (CSRF), Werkzeug (password hashing)

### Database Schema
The application initializes 7 SQLite tables:

1. **users** - User accounts and authentication
2. **diamonds** - Processed training dataset records
3. **predictions** - User price predictions and specifications
4. **dataset_updates** - Dataset modification audit trail
5. **login_events** - Authentication event log
6. **active_model** - Current serialized pipeline, integer version, row count, metrics JSON, and update time
7. **model_metrics** - Retained legacy table; current training writes metrics to `active_model` and `dataset_updates`

Database connections use the configured `DATABASE` path, are reused through Flask
`g` within an application context, and close on teardown. Prediction specifications
are stored as JSON; the scalar prediction columns remain for compatibility.

### Application Structure
```
Diamond-Price-Prediction/
├── app.py                 # Flask application and routes
├── db.py                  # Database initialization and schema
├── forms.py               # WTForms validation
├── ml.py                  # ML pipeline and data processing
├── requirements.txt       # Python dependencies
├── .flaskenv              # Flask configuration
├── templates/             # HTML templates
├── static/                # CSS, JavaScript, and assets
├── tests/                 # pytest regression tests
└── docs/                  # Topic-based documentation and interview guide
```
