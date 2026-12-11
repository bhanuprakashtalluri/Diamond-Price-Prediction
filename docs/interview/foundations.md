# Web application foundations

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## FOUNDATION CONCEPTS

### What is a Web Application?
A web application is a software program that runs on a web server and is accessed through a web browser. Unlike desktop applications, web apps:
- **Don't require installation** - access via URL in browser
- **Run on servers** - processing happens on remote machine
- **Store data centrally** - easier to manage and backup
- **Are platform-independent** - work on Windows, Mac, Linux
- **Support multiple users** - handle concurrent access

**In this project:** Users access `localhost:3005` in browser → Flask processes forms and queries → Returns HTML pages, redirects, or CSV downloads

### Client-Server Architecture
```
CLIENT (Browser)                    SERVER (Flask Application)
┌─────────────────┐                ┌────────────────────────┐
│                 │                │                        │
│  HTML/CSS/JS    │  HTTP Request  │  Request Router        │
│  User Interface │ ─────────────→ │  Business Logic        │
│  User Input     │                │  Database Access       │
│                 │  HTTP Response │  ML Model Inference    │
│  Renders HTML   │ ←───────────── │                        │
│  Displays Data  │                │  Sends Data Back       │
│                 │                │                        │
└─────────────────┘                └────────────────────────┘
```

**Key Point:** Browser can't directly access database or run ML models. Everything goes through the server for security.

### HTTP Protocol Basics
**HTTP = HyperText Transfer Protocol** - The language browsers and servers use to communicate

**Request Structure:**
```
POST /login HTTP/1.1
Host: localhost:3005
Content-Type: application/x-www-form-urlencoded
Content-Length: 27

username=john&password=secret123
```

**Response Structure:**
```
HTTP/1.1 200 OK
Content-Type: text/html
Content-Length: 1234
Set-Cookie: session=abc123

<html>...</html>
```

**Common HTTP Methods:**
- **GET** - Retrieve data (no body)
- **POST** - Submit data (has body)
- **PUT** - Update resource
- **DELETE** - Remove resource
- **PATCH** - Partial update

**Status Codes:**
- **2xx** - Success (200 OK, 201 Created)
- **3xx** - Redirect (301 Moved, 302 Found)
- **4xx** - Client Error (401 Unauthorized, 403 Forbidden, 404 Not Found)
- **5xx** - Server Error (500 Internal Error)

### Model-View-Controller (MVC) Pattern
This project loosely follows MVC:

```
REQUEST from Browser
    ↓
CONTROLLER (app.py Routes)
├─ Parse request data
├─ Call business logic
└─ Determine which view to show
    ↓
MODEL (db.py, ml.py)
├─ Database queries
├─ Data processing
├─ ML predictions
└─ Return data to controller
    ↓
VIEW (templates/*.html)
├─ Render HTML
├─ Display data
└─ Send to browser
    ↓
RESPONSE to Browser
```

**Example Flow in this app:**
1. **User clicks "Predict"** → Browser sends POST request
2. **Controller** (app.py predict route) receives request
3. **Controller** loads the fitted pipeline from `active_model` and calls `predict`
4. **Database connection** from db.py saves specifications, price, version, and time
5. **Controller** returns a redirect to GET `/predict` (Post/Redirect/Get)
6. **View** (predict.html) renders the estimate and recent history on the GET
