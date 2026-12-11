# Interview answers: project, authentication, and ML

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## Q1: Tell me about this project - what did you build?

**A: Structured Answer**

"I built a full-stack web application called Diamond Price Prediction that uses machine learning to estimate diamond prices.

**Technical Stack:**
- Backend: Python Flask (web framework)
- Database: SQLite (persistent storage)
- ML: scikit-learn Random Forest (price prediction)
- Frontend: HTML/CSS/JavaScript (user interface)
- Authentication: Flask-Login with password hashing

**Key Features:**
1. User authentication (registration, login, role-based access)
2. Admin can upload CSV datasets (with validation)
3. ML model trained on uploaded data
4. Users predict prices by entering diamond specs
5. Predictions saved with history tracking
6. Currency conversion (USD ↔ INR)

**Architecture:**
Three-tier: Presentation (browser) → Application (Flask) → Data (SQLite)

**Why I built it:**
To learn full-stack web development with ML integration, understanding how to take a notebook analysis and turn it into a locally runnable web application with explicit deployment limitations."

## Q2: Walk me through the authentication flow

**A: Step-by-Step**

```
REGISTRATION:
1. User enters: Username, optional Email address, password, and confirmation
2. Frontend sends POST /register
3. Forms.py validates identifier/email format and password length/confirmation
4. App.py hashes password with PBKDF2
5. Account creation checks both identifier fields under a write lock, then stores users.password_hash
6. User logs in with new credentials

LOGIN:
1. User enters: username or email, password
2. Frontend sends POST /login
3. App.py finds case-insensitive candidate rows across both fields
4. App.py checks password:
   - Retrieve stored hash from DB
   - Apply check_password_hash()
   - Exactly one matching account: Continue
   - No matches or multiple matching accounts: Reject explicitly
5. Create session cookie (Flask-Login)
6. Store user ID in session
7. Set HttpOnly + SameSite flags on cookie
8. Browser sends cookie with every request
9. App verifies session on @login_required routes

LOGOUT:
1. User clicks logout
2. App.py calls logout_user()
3. POST /logout requires CSRF and records a logout event
4. Flask-Login authentication markers are removed from the signed cookie session
5. Next request not authenticated
```

## Q3: How does the ML pipeline work?

**A: Detailed Walkthrough**

"The ML pipeline has 10 stages:

**Stage 1-2: Data Input & Parsing**
- Admin uploads CSV file
- File parsed from bytes to text
- Header validated (must have all columns)

**Stage 3-4: Normalization & Validation**
- Category normalization (cut, color, clarity)
  - Different cases standardized to canonical
  - Invalid values flagged
- Numeric validation
  - Convert strings to numbers
  - Check ranges (carat 0.01-10, etc.)
  - Flag out-of-range values

**Stage 5: Deduplication**
- Remove exact duplicates
- Keeps data quality high

**Stage 6: Train/Test Split**
- 80% training data
- 20% test data
- Reproducible split (random_state=42)

**Stage 7: Preprocessing**
- OneHotEncoding for categories
  - Input: cut='Ideal'
  - Output: [0,0,0,0,1] (5 binary features)
- Passthrough for numeric features
- Result: 9 features → 26 features

**Stage 8: Model Training**
- RandomForestRegressor with 80 trees
- Each tree trained on bootstrap sample
- Each split minimizes MSE
- Hyperparameters chosen to prevent overfitting

**Stage 9: Evaluation**
- Predict on test set
- Calculate MAE, RMSE, R²
- Report metrics to admin

**Stage 10: Persistence**
- Refit the pipeline on all cleaned rows after evaluation
- Pickle the fitted pipeline to bytes
- Publish active_model, dataset rows, and audit atomically with the next integer version
- Load when needed for predictions

**For Predictions:**
- User enters specs
- Same preprocessing applied
- Model.predict() averages 80 trees
- Returns price estimate"
