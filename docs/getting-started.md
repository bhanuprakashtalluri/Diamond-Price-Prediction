# Getting started

[Documentation index](README.md) | [Project README](../README.md)

## Getting Started

### Prerequisites
- Python 3.10 or newer
- pip package manager
- Sufficient disk space for dependencies, the SQLite database, and database backups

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
python -m flask --app app:create_app run --port 3005
```

The application will be available at **http://localhost:3005**

### Initial Setup

1. **Create Administrator Account**
   - Navigate to http://localhost:3005/setup-admin
   - Enter a Username and, optionally, a separate Email address
   - Set and confirm a password (12-128 characters required)
   - Click "Create administrator", then sign in
   - This page returns 404 after the first administrator exists

2. **Create Regular User Accounts**
   - Regular users self-register via the registration page; no admin session is required
   - Signed-in administrators can create additional admins using "Create admin"

3. **Upload Diamond Dataset**
   - Sign in as administrator
   - Navigate to "Manage dataset"
   - Upload a CSV file using the [required format](datasets.md#required-schema)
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

For an HTTPS deployment, configure `SESSION_COOKIE_SECURE=True` through the app
factory configuration. Flask's default sessions are signed client-side cookies,
not encrypted or server-side session storage. Do not put secrets in session data.
