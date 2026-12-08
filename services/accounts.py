"""Account lookups shared by login and session loading."""

from queries import accounts as queries


def find_account(db, value, *, by_email=False):
    query = queries.FIND_BY_EMAIL if by_email else queries.FIND_BY_ID
    params = {"email": value} if by_email else {"account_id": value}
    return db.execute(query, params).fetchone()
