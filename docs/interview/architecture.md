# Architecture and request flow

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## ARCHITECTURE DEEP DIVE

### Three-Tier Architecture

This application uses **Three-Tier Architecture** (Presentation, Business Logic, Data):

```
┌─────────────────────────────────────────────────────────────┐
│                   PRESENTATION TIER                          │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  Browser (HTML, CSS, JavaScript)                       │ │
│  │  - Displays user interface                              │ │
│  │  - Handles form input                                   │ │
│  │  - Makes HTTP requests                                  │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP
                           ↓
┌─────────────────────────────────────────────────────────────┐
│                 APPLICATION TIER (Flask)                     │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  Route Handlers (app.py)                               │ │
│  │  - Receive HTTP requests                               │ │
│  │  - Validate input                                       │ │
│  │  - Call business logic                                  │ │
│  └────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  Business Logic (forms.py, ml.py)                      │ │
│  │  - Process data                                         │ │
│  │  - Run ML models                                        │ │
│  │  - Apply business rules                                 │ │
│  └────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  View Rendering (templates/)                           │ │
│  │  - Convert data to HTML                                │ │
│  │  - Return to browser                                    │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │ SQL
                           ↓
┌─────────────────────────────────────────────────────────────┐
│                     DATA TIER (SQLite)                       │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  Database (instance/diamonds.sqlite)                   │ │
│  │  - Stores all persistent data                           │ │
│  │  - Executes SQL queries                                 │ │
│  │  - Manages transactions                                 │ │
│  └────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

**Benefits of Three-Tier:**
- **Separation of Concerns** - Each layer has specific responsibility
- **Scalability** - Can scale each tier independently
- **Maintainability** - Easy to update one layer without affecting others
- **Testability** - Can test each layer separately
- **Reusability** - Business logic can be used by multiple interfaces

### Request-Response Cycle (Complete Flow)

```
1. USER ACTION
   └─ Fills form & clicks "Predict Diamond Price"

2. BROWSER PREPARES REQUEST
   └─ Collects form data (carat=1.5, cut=Ideal, etc.)
   └─ Creates HTTP POST request to /predict
   └─ Includes CSRF token for security

3. NETWORK TRANSMISSION
   └─ Sends request over HTTP to localhost:3005

4. FLASK SERVER RECEIVES REQUEST
   └─ Routes to predict() function in app.py
   └─ Verifies CSRF token
   └─ Checks user is logged in (@login_required)

5. VALIDATION LAYER
   └─ forms.py validates input
   └─ Checks all required fields present
   └─ Verifies data types

6. BUSINESS LOGIC (app.py with the fitted pipeline created by ml.py)
   └─ Loads the serialized pipeline from active_model
   └─ Pipeline preprocesses input (OneHotEncoding and numeric passthrough)
   └─ Runs inference through RandomForest
   └─ Returns predicted price

7. DATABASE INTERACTION (db.py)
   └─ Saves prediction to predictions table
   └─ Records timestamp & model version

8. POST/REDIRECT/GET
   └─ Successful POST returns a 302 redirect to /predict
   └─ Browser follows with a GET request

9. VIEW RENDERING (templates/predict.html)
   └─ Jinja2 renders HTML template
   └─ Inserts predicted price
   └─ Formats currency (USD/INR)

10. RESPONSE CREATION
   └─ Flask creates HTTP 200 response
   └─ Sets Content-Type: text/html
   └─ Includes rendered HTML in body

11. NETWORK TRANSMISSION
    └─ Sends response back to browser

12. BROWSER RENDERING
    └─ Receives HTML
    └─ Parses HTML
    └─ Applies CSS styling
    └─ Executes JavaScript

12. USER SEES RESULT
    └─ Predicted price displayed
    └─ Prediction added to history
```
