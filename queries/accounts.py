"""Complete, parameterized SQL statements for accounts."""

FIND_BY_ID = """
    SELECT a.account_id,
           a.name,
           a.email,
           a.account_type,
           a.credential_hash,
           a.business_id,
           a.nonprofit_id,
           (a.is_active AND COALESCE(b.is_active, TRUE) AND COALESCE(n.is_active, TRUE)) AS is_active,
           COALESCE(b.business_name, n.organization_name, 'Platform-wide') AS
    ORGANIZATION
      FROM second_serving.account AS a
      LEFT JOIN second_serving.business AS b
        ON a.business_id = b.business_id
      LEFT JOIN second_serving.nonprofit AS n
        ON a.nonprofit_id = n.nonprofit_id
     WHERE a.account_id = %(account_id)s
"""

FIND_BY_EMAIL = """
    SELECT a.account_id,
           a.name,
           a.email,
           a.account_type,
           a.credential_hash,
           a.business_id,
           a.nonprofit_id,
           (a.is_active AND COALESCE(b.is_active, TRUE) AND COALESCE(n.is_active, TRUE)) AS is_active,
           COALESCE(b.business_name, n.organization_name, 'Platform-wide') AS
    ORGANIZATION
      FROM second_serving.account AS a
      LEFT JOIN second_serving.business AS b
        ON a.business_id = b.business_id
      LEFT JOIN second_serving.nonprofit AS n
        ON a.nonprofit_id = n.nonprofit_id
     WHERE a.email = %(email)s
"""
