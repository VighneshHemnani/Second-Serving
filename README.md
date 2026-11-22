# Second Serving

A simple Flask application connecting businesses with surplus food to nonprofits.
This first version includes email/password login, logout, and a protected dashboard
for each of the four account roles. Pages use plain HTML with no custom CSS.

## Run locally

Use Python 3.12 or newer. The commands below explicitly use Python 3.14;
the macOS `python3` command may still point to the older system Python.
From the project folder:

```sh
python3.14 --version
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

If `.venv` was already created with Python 3.9, deactivate it and recreate it
using `python3.14 -m venv --clear .venv`, then activate it and reinstall the
requirements. Upgrading pip alone does not fix an unsupported Python version.
Do not recopy `.env.example` over an existing `.env`; keep your saved settings.

Edit `.env`: paste the generated value into `SECRET_KEY` and set `DATABASE_URL`
to your pooled Neon PostgreSQL URL. Keep its SSL parameters; remove any
`charset=utf8` parameter, which Psycopg does not accept. Keep
`SESSION_COOKIE_SECURE=false` for local HTTP.

The existing `second_serving` schema and sample accounts must already exist.
Manually apply the previously prepared `Setup-Test-Accounts.sql` to replace the
sample password placeholders with real hashes. The login passwords are in the
separate local credentials file generated with that script.

```sh
flask --app app run --debug --port 5001
```

Open <http://127.0.0.1:5001>. Activate `.venv` again in each new terminal.

## Test accounts

| Email | Role | Dashboard |
|---|---|---|
| alex@example.org | Donor staff | `/dashboard/donor` |
| jamie@example.org | Delegate | `/dashboard/delegate` |
| taylor@example.org | Nonprofit administrator | `/dashboard/nonprofit-admin` |
| morgan@example.org | Platform administrator | `/dashboard/platform-admin` |

Login uses Werkzeug password verification and a signed Flask session containing
only the account ID. Account role, affiliation, and active status are read from
PostgreSQL on subsequent requests. Inactive accounts or organizations cannot log
in; users cannot open another role's dashboard. Login/logout forms use CSRF tokens.
The app does not create tables, load seed data, or change passwords automatically.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests simulate account lookups; they never connect to or modify Neon.

## Render settings

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT 'app:create_app()'`
- Environment: set `DATABASE_URL`, a persistent random `SECRET_KEY`, and
  `SESSION_COOKIE_SECURE=true` for HTTPS.
- Health-check path: `/health` (checks the app process, not the database).

Use the dashboard to select the Git branch that should deploy. Deployment and
GitHub Actions configuration are separate from this initial login scaffold.
Keep `.env` and plaintext login credentials out of commits.
