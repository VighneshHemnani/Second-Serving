"""Platform-admin account search, creation, editing and access management."""

COUNT_ACCOUNTS = """
    SELECT COUNT(*) AS n
      FROM second_serving.account AS a
      LEFT JOIN second_serving.business AS b
        ON b.business_id = a.business_id
      LEFT JOIN second_serving.nonprofit AS n
        ON n.nonprofit_id = a.nonprofit_id
     WHERE (a.name ILIKE %(q)s ESCAPE '!' OR a.email ILIKE %(q)s ESCAPE '!' OR COALESCE(b.business_name,
         n.organization_name, '' ) ILIKE %(q)s ESCAPE '!' )
       AND (%(active)s::boolean IS NULL OR a.is_active = %(active)s)
       AND (%(role)s = '' OR a.account_type = %(role)s)
       AND (NOT %(has_requests)s OR (a.account_type = 'DELEGATE' AND EXISTS (SELECT 1 FROM
           second_serving.request AS r WHERE r.submitted_by_account_id = a.account_id)))
"""

# Part 2 Q3: has_requests uses EXISTS to return each requesting delegate once.
LIST_ACCOUNTS = """
    SELECT a.account_id,
           a.name,
           a.email,
           a.account_type,
           a.is_active,
           a.created_at,
           a.business_id,
           a.nonprofit_id,
           COALESCE(b.business_name, n.organization_name) AS
    ORGANIZATION,
           COALESCE(b.is_active, n.is_active, TRUE) AS organization_active
      FROM second_serving.account AS a
      LEFT JOIN second_serving.business AS b
        ON b.business_id = a.business_id
      LEFT JOIN second_serving.nonprofit AS n
        ON n.nonprofit_id = a.nonprofit_id
     WHERE (a.name ILIKE %(q)s ESCAPE '!' OR a.email ILIKE %(q)s ESCAPE '!' OR COALESCE(b.business_name,
         n.organization_name, '' ) ILIKE %(q)s ESCAPE '!' )
       AND (%(active)s::boolean IS NULL OR a.is_active = %(active)s)
       AND (%(role)s = '' OR a.account_type = %(role)s)
       AND (NOT %(has_requests)s OR (a.account_type = 'DELEGATE' AND EXISTS (SELECT 1 FROM
           second_serving.request AS r WHERE r.submitted_by_account_id = a.account_id)))
     ORDER BY LOWER(a.name),
              a.account_id
     LIMIT %(limit)s
    OFFSET %(offset)s
"""

GET_ACCOUNT = """
    SELECT a.account_id,
           a.name,
           a.email,
           a.account_type,
           a.is_active,
           a.created_at,
           a.business_id,
           a.nonprofit_id,
           COALESCE(b.business_name, n.organization_name) AS
    ORGANIZATION,
           COALESCE(b.is_active, n.is_active, TRUE) AS organization_active
      FROM second_serving.account AS a
      LEFT JOIN second_serving.business AS b
        ON b.business_id = a.business_id
      LEFT JOIN second_serving.nonprofit AS n
        ON n.nonprofit_id = a.nonprofit_id
     WHERE a.account_id = %(account_id)s
"""

CHECK_EMAIL = """
    SELECT 1
      FROM second_serving.account
     WHERE LOWER(email) = %(email)s
       AND (%(account_id)s::bigint IS NULL OR account_id <> %(account_id)s)
"""

CREATE_ACCOUNT = """
    INSERT INTO second_serving.account (
        name,
        email,
        credential_hash,
        account_type,
        business_id,
        nonprofit_id
    )
    VALUES (
        %(name)s,
        %(email)s,
        %(credential_hash)s,
        %(account_type)s,
        %(business_id)s,
        %(nonprofit_id)s
    )
    RETURNING account_id
"""

UPDATE_ACCOUNT = """
    UPDATE second_serving.account
       SET name = %(name)s,
           email = %(email)s
     WHERE account_id = %(account_id)s
"""

RESET_PASSWORD = """
    UPDATE second_serving.account
       SET credential_hash = %(credential_hash)s
     WHERE account_id = %(account_id)s
    RETURNING account_id
"""

LOCK_PLATFORM_ADMINS = """
    SELECT account_id,
           is_active
      FROM second_serving.account
     WHERE account_type = 'PLATFORM_ADMIN'
     ORDER BY account_id
       FOR UPDATE
"""

SET_ACCOUNT_ACTIVE = """
    UPDATE second_serving.account
       SET is_active = %(active)s
     WHERE account_id = %(account_id)s
"""
