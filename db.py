"""One PostgreSQL connection per request, stored on flask.g and closed at teardown."""

import psycopg
from flask import current_app, g
from psycopg.rows import dict_row


def get_db():
    """Return this request's connection.

    autocommit=True means each statement commits by itself, and
    `with conn.transaction():` is a real BEGIN/COMMIT block.
    """
    if "db" not in g:
        g.db = psycopg.connect(
            current_app.config["DATABASE_URL"],
            row_factory=dict_row,
            autocommit=True,
            connect_timeout=10,
        )
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()
