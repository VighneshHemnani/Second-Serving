# Second Serving

A simple Flask application connecting businesses with surplus food to nonprofits.
Includes login, business listings and pickups, nonprofit requests and reviews,
and platform organization/account management and activity summaries.
Pages use Jinja templates and one shared stylesheet, with no frontend packages.
The pastel-green layout is designed for laptops and desktops; styling and the
supplied logo live in `static/`, with shared layout in `templates/base.html`.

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

Schema changes are in [migrations/README.md](migrations/README.md).
For a new database, run the migrations in order, then [seeds/sample_data.sql](seeds/sample_data.sql).
Neon already has the schema and sample data.
Manually apply the previously prepared `Setup-Test-Accounts.sql` to replace the
sample password placeholders with real hashes. The login passwords are in the
separate local credentials file generated with that script.

```sh
flask --app app run --debug --port 5001
```

Open <http://127.0.0.1:5001>. Activate `.venv` again in each new terminal.

## Test accounts

| Email | Role | Landing page |
|---|---|---|
| alex@example.org | Donor staff | `/business/listings` |
| jamie@example.org | Delegate | `/dashboard/delegate` |
| taylor@example.org | Nonprofit administrator | `/dashboard/nonprofit-admin` |
| morgan@example.org | Platform administrator | `/dashboard/platform-admin` |

Login uses Werkzeug password verification and a signed Flask session containing
only the account ID. Account role, affiliation, and active status are read from
PostgreSQL on subsequent requests. Inactive accounts or organizations cannot log
in; users cannot open another role's dashboard. Login/logout forms use CSRF tokens.
The app does not create tables, load seed data, or change passwords automatically.

## Database code

- `db.py`: one shared connection per HTTP request, closed at teardown.
- `queries/`: complete SQL statements for login, donor and nonprofit workflows.
  Platform SQL is split into `platform_organizations.py`, `platform_accounts.py`,
  and `platform_summary.py`.
- `services/`: validation, transactions and execution of those queries.
- `blueprints/`: routes, forms, access checks, and rendering.
- `migrations/`: schema changes; `seeds/`: sample data.

Routes use `get_db()` and pass the connection into service functions. Define SQL
as named constants in the matching `queries/` module. Use uppercase SQL keywords,
lowercase identifiers and named placeholders such as `%(listing_id)s`; pass values
separately to `db.execute()`. Keep statements complete, including joins and locks,
and select explicit queries for businesses/nonprofits rather than generating SQL.
Services retain `with db.transaction():` around related changes and row locks.

The Part 2 query use cases are available through delegate listings ("Future pickup
windows only"), nonprofit reservations (Cancelled), admin Accounts ("Delegates
with requests"), donor My Listings, and donor Reservations (quantity/state).

## Platform administration

Sign in as a platform administrator to manage businesses, nonprofits and accounts.
Lists support search, filters and 20-row pagination; blank search shows all records.
Organization deactivation is blocked until outstanding pickups are completed or
cancelled. It hides the business's listings and blocks affiliated logins and new
commitments while preserving history. Reactivation restores access for enabled accounts.
Account roles/affiliations are fixed after creation, and the last active platform
administrator cannot be deactivated. Password resets use new Werkzeug hashes.
Activity Summary counts completed pickups by New York date
and keeps quantities in different units separate. No schema changes are required.

## Render settings

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT 'app:create_app()'`
- Environment: set `DATABASE_URL`, a persistent random `SECRET_KEY`, and
  `SESSION_COOKIE_SECURE=true` for HTTPS.
- Health-check path: `/health` (checks the app process, not the database).

Use the dashboard to select the Git branch that should deploy. Deployment and
GitHub Actions configuration are separate from this initial login scaffold.
Keep `.env` and plaintext login credentials out of commits.
