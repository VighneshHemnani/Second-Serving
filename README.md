# Second Serving

Businesses list surplus food. Nonprofits request it and arrange pickups.

## Run locally

Use Python 3.12 or newer and PostgreSQL.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Set `DATABASE_URL` and `SECRET_KEY` in `.env`. See [.env.example](.env.example)
for the Neon connection format and the command to generate a key.

For a new database, follow the [setup instructions](migrations/README.md).
The shared Neon database is already set up.

```sh
flask --app app run --debug --port 5001
```

Open <http://127.0.0.1:5001>.

## Test accounts

| Role | Email |
|---|---|
| Business staff | alex@example.org |
| Nonprofit delegate | jamie@example.org |
| Nonprofit administrator | taylor@example.org |
| Platform administrator | morgan@example.org |

Passwords are in the team's local credentials file. 

## Project structure

- `blueprints/` handles routes and forms.
- `services/` handles validation and transactions.
- `queries/` holds parameterized SQL statements.
- `templates/` holds Jinja pages. `static/css/` contains base, layout,
  component and login styles. The logo is in `static/`.

## Render

| Setting | Value |
|---|---|
| Build | `pip install -r requirements.txt` |
| Start | `gunicorn --bind 0.0.0.0:$PORT 'app:create_app()'` |
| Environment | `DATABASE_URL`, `SECRET_KEY`, `SESSION_COOKIE_SECURE=true` |
| Health check | `/health` |
