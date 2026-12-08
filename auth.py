"""Access control helpers."""

from functools import wraps

from flask import abort, g, redirect, url_for


def role_required(*roles):
    """Redirect to login if signed out; return 403 if the account type is not allowed."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            if g.user["account_type"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator
