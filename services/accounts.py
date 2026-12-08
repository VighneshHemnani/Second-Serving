"""Account lookups shared by login and session loading."""

from psycopg import sql


def find_account(db, value, *, by_email=False):
    column = sql.Identifier("email" if by_email else "account_id")
    query = sql.SQL("""
        select a.account_id, a.name, a.email, a.account_type, a.credential_hash,
               a.business_id, a.nonprofit_id,
               (a.is_active and coalesce(b.is_active, true)
                            and coalesce(n.is_active, true)) as is_active,
               coalesce(b.business_name, n.organization_name, 'Platform-wide') as organization
        from second_serving.account as a
        left join second_serving.business as b on a.business_id = b.business_id
        left join second_serving.nonprofit as n on a.nonprofit_id = n.nonprofit_id
        where a.{} = %s
    """).format(column)
    return db.execute(query, (value,)).fetchone()
