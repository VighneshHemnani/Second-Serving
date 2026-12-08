"""Small Jinja filters for displaying quantities and times."""

from decimal import Decimal

from timeutil import to_local


def format_qty(value):
    """Decimal('12.500') -> '12.5', Decimal('100.000') -> '100'."""
    if value is None:
        return ""
    return format(Decimal(value).normalize(), "f")


def format_dt(value):
    """Show a datetime in New York time as 'YYYY-MM-DD HH:MM EST' (empty string for None)."""
    return "" if value is None else to_local(value).strftime("%Y-%m-%d %H:%M %Z")


def format_local_time(value):
    return "" if value is None else to_local(value).strftime("%b %d, %Y %I:%M %p")


def register_filters(app):
    app.add_template_filter(format_qty, "qty")
    app.add_template_filter(format_dt, "dt")
    app.add_template_filter(format_local_time, "local_time")
