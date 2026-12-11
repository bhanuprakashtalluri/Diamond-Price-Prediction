# Routes and access control

[Documentation index](README.md) | [Project README](../README.md)

## API Routes

### Authentication Routes

| Route | Method | Purpose |
|-------|--------|---------|
| `/` | GET | Home page |
| `/register` | GET/POST | User registration |
| `/login` | GET/POST | User login |
| `/logout` | POST | CSRF-protected user logout |
| `/setup-admin` | GET/POST | Initial admin setup (one-time) |

### User Routes (Authenticated)

| Route | Method | Purpose |
|-------|--------|---------|
| `/predict` | GET/POST | Make diamond price predictions |
| `/dashboard` | GET | Personal charts, filters, and 50-record pagination |
| `/profile` | GET | Account information and full-history statistics |
| `/export-predictions` | GET | Export the current user's full history as USD CSV |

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
| `/admin/insights` | GET | Global statistics, category favorites, and 60-day trends |
| `/admin/analytics` | GET | Global distributions and filterable 90-day trends |

Database views support `page=N` (50 records per page, except the single metrics
page). Invalid page values return 400; pages beyond the available range return 404.
Unauthenticated requests redirect to sign-in; non-admin users receive 403 on admin routes.
