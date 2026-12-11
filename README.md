# Diamond Price Prediction

A Flask application for estimating diamond prices with a random forest trained on
administrator-uploaded CSV data. Designed for local development and small-scale use.

## Features

- Username/email sign-in with regular-user and administrator roles
- CSV upload, cleaning, append/replace, and transactional model training
- Price estimates, private history, profile, charts, and CSV export
- Admin analytics, model metrics, and dataset/authentication audit views
- USD prices with an approximate INR display option

## Quick start

Requires Python 3.10+ and pip. From the repository root:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m flask --app app:create_app run --port 3005
```

Open [localhost:3005](http://localhost:3005). On first run, create an administrator
at `/setup-admin`, sign in, and upload a CSV with at least 20 valid unique diamonds.
Regular users can create their own accounts at `/register`.

## Documentation

Start with the [documentation index](docs/README.md), or jump to:

- [Setup and configuration](docs/getting-started.md)
- [CSV format and cleaning](docs/datasets.md)
- [Model and metrics](docs/model.md)
- [Database and upgrades](docs/database.md)
- [Testing and deployment limits](docs/development.md)
- [Technical/interview guide](docs/interview/interview-guide.md)

## Tests

```bash
python -m pytest -q
```

The latest review passed 69 tests. Estimates are not certified appraisals or
purchase quotes. Review the [deployment limits](docs/development.md#local-development-limitations)
and back up existing databases before upgrading.
