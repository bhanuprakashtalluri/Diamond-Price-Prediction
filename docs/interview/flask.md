# Flask, routing, and the application factory

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## Backend: Flask

### Q: Why Flask instead of Django or FastAPI?

**A: Detailed Comparison**

| Aspect | Flask | Django | FastAPI |
|--------|-------|--------|---------|
| **Learning Curve** | Gentle (200 LOC to start) | Steep (lots of magic) | Moderate (async concepts) |
| **Boilerplate** | Minimal | Lots (models.py, etc.) | Minimal |
| **Database ORM** | Optional (SQLAlchemy) | Included (Django ORM) | Optional (SQLAlchemy) |
| **Admin Panel** | Manual | Built-in | Manual |
| **Performance** | Good | Good | Excellent (async) |
| **Deployment** | Simple (WSGI) | Complex | Modern (async-first) |
| **Best For** | Small-medium apps | Large projects | High-performance APIs |

**Flask Choice Rationale:**
- **Lightweight** - A small core with optional extensions
- **Explicit** - See exactly what's happening (Zen of Python)
- **Flexible** - Choose your database, auth, etc.
- **Perfect for MVP** - Get prototype running fast
- **Great for learning** - Understand web fundamentals

```python
# Flask - 20 lines
from flask import Flask, render_template
app = Flask(__name__)

@app.route('/')
def hello():
    return render_template('index.html')

if __name__ == '__main__':
    app.run()

# Django - 100+ lines of setup
# FastAPI - requires async understanding
```

### Q: How does Flask route handling work?

**A: Deep Dive into Routing**

This standalone teaching example illustrates HTTP methods and redirects; it is
not the application's prediction handler.

```python
from flask import Flask, redirect, request, url_for
app = Flask(__name__)

@app.route('/example', methods=['GET', 'POST'])
def example():
    if request.method == 'GET':
        return "GET displays a page; POST submits a form."
    return redirect(url_for('example'))
```

For the real prediction flow and its authentication, validation, model loading,
and persistence, see the [source reading guide](code-walkthroughs.md).

**URL Routing Mechanism:**
```
1. Browser sends: POST /predict
                     ↓
2. Flask receives request
                     ↓
3. Checks all @app.route() decorators
                     ↓
4. Matches '/predict' with matching rule
                     ↓
5. Checks HTTP method (GET, POST)
                     ↓
6. Calls corresponding function
                     ↓
7. Function processes request
                     ↓
8. Returns response (HTML, JSON, redirect)
                     ↓
9. Flask sends HTTP response to browser
```

**URL Building with Reverse Routing:**
```python
# In view function
from flask import url_for

# Generate URL dynamically
url = url_for('predict')  # Returns '/predict'

# Useful for: links in templates, redirects
redirect(url_for('login'))  # Redirect to login page
```

### Q: What is middleware and how does Flask use it?

**A: Middleware in Flask**

Middleware = functions/decorators that run before/after request

```
REQUEST
  ↓
MIDDLEWARE 1 (runs first)
  ↓
MIDDLEWARE 2
  ↓
MIDDLEWARE N (runs last)
  ↓
VIEW FUNCTION (your @app.route code)
  ↓
MIDDLEWARE N (cleanup)
  ↓
MIDDLEWARE 2 (cleanup)
  ↓
MIDDLEWARE 1 (cleanup)
  ↓
RESPONSE
```

**In this project - Three types:**

1. **CSRF Protection (Flask-WTF)**
```python
# Protects against Cross-Site Request Forgery
# Automatically validates token on POST
# More detail in security section
```

2. **Login Required (Flask-Login)**
```python
from flask_login import login_required

@app.route('/predict')
@login_required  # Middleware that checks session
def predict():
    # Won't execute if user not logged in
    # Redirects to login page instead
```

3. **Admin Check (Custom Middleware)**
```python
def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)  # Forbidden
        return view(*args, **kwargs)
    return wrapped

@app.route('/admin')
@admin_required  # Custom middleware
def admin_panel():
    pass
```

## FLASK FRAMEWORK EXPLAINED

### Application Factory Pattern

#### Q: Why use app factory instead of global app?

**A: Application Factory Deep Dive**

**Without Factory (BAD):**
```python
# app.py
app = Flask(__name__)
app.config['SECRET_KEY'] = 'hardcoded-secret'
app.config['DATABASE'] = '/path/to/db'

@app.route('/')
def index():
    return "Hello"

# Problem 1: Can't change config for testing
# Problem 2: Can't create multiple app instances
# Problem 3: Can't use different configs (dev, prod, test)
# Problem 4: Circular imports with blueprints
```

**Using this project's factory:**
```python
from app import create_app

app = create_app({
    'TESTING': True,
    'DATABASE': '/tmp/diamond-example/test.sqlite',
    'SECRET_KEY': 'example-only-not-for-deployment',
})
```

Inside `create_app(test_config=None)`, the app initializes CSRF, Flask-Login, the
nonce hook, teardown handling, and routes. It calls `init_db()` inside an app
context; that function takes no app argument.

**Benefits of Factory:**

| Benefit | Explanation |
|---------|-------------|
| **Multiple Configs** | Same code, different configs (dev/prod/test) |
| **Testing** | Create app with test database |
| **Modularity** | Register blueprints dynamically |
| **Avoid Circular Imports** | Config done in function |
| **Scaling** | Multiple instances with different settings |

**Example Usage:**
```python
# Development
app = create_app({'DEBUG': True, 'DATABASE': '/tmp/diamond-example/dev.sqlite'})

# Production
app = create_app({'DEBUG': False, 'DATABASE': '/var/db/prod.db'})

# Testing
app = create_app({'TESTING': True, 'DATABASE': '/tmp/diamond-example/test.sqlite'})
```

Use a temporary file for isolated tests. A plain `:memory:` database belongs to
one connection and will not persist across this app's teardown/reconnect cycle.
