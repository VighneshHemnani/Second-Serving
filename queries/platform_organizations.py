"""Business and nonprofit management, affiliation access and selection lists."""

COUNT_BUSINESSES = """
    SELECT COUNT(*) AS n
      FROM second_serving.business
     WHERE (business_name ILIKE %(q)s ESCAPE '!' OR email ILIKE %(q)s ESCAPE '!')
       AND (%(active)s::boolean IS NULL OR is_active = %(active)s)
"""

LIST_BUSINESSES = """
    SELECT business_id,
           business_name,
           business_type,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active,
           business_name AS label,
           business_id AS id
      FROM second_serving.business
     WHERE (business_name ILIKE %(q)s ESCAPE '!' OR email ILIKE %(q)s ESCAPE '!')
       AND (%(active)s::boolean IS NULL OR is_active = %(active)s)
     ORDER BY LOWER(business_name),
              business_id
     LIMIT %(limit)s
    OFFSET %(offset)s
"""

GET_BUSINESS = """
    SELECT business_id,
           business_name,
           business_type,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active
      FROM second_serving.business
     WHERE business_id = %(organization_id)s
"""

LOCK_BUSINESS = """
    SELECT business_id,
           business_name,
           business_type,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active
      FROM second_serving.business
     WHERE business_id = %(organization_id)s
       FOR UPDATE
"""

CREATE_BUSINESS = """
    INSERT INTO second_serving.business (
        business_name,
        business_type,
        email,
        phone,
        street,
        city,
        state,
        zip_code
    )
    VALUES (
        %(business_name)s,
        %(business_type)s,
        %(email)s,
        %(phone)s,
        %(street)s,
        %(city)s,
        %(state)s,
        %(zip_code)s
    )
    RETURNING business_id AS id
"""

UPDATE_BUSINESS = """
    UPDATE second_serving.business
       SET business_name = %(business_name)s,
           business_type = %(business_type)s,
           email = %(email)s,
           phone = %(phone)s,
           street = %(street)s,
           city = %(city)s,
           state = %(state)s,
           zip_code = %(zip_code)s
     WHERE business_id = %(organization_id)s
    RETURNING business_id AS id
"""

COUNT_BUSINESS_PENDING_PICKUPS = """
    SELECT COUNT(*) AS n
      FROM second_serving.reservation AS v
      JOIN second_serving.request AS r
        ON r.request_id = v.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = v.listing_id
     WHERE l.business_id = %(organization_id)s
       AND v.cancelled_at IS NULL
       AND v.picked_up_at IS NULL
"""

SET_BUSINESS_ACTIVE = """
    UPDATE second_serving.business
       SET is_active = %(active)s
     WHERE business_id = %(organization_id)s
"""

BUSINESS_CHOICES = """
    SELECT business_id AS id,
           business_name AS label,
           is_active
      FROM second_serving.business
     WHERE (NOT %(active_only)s OR is_active)
     ORDER BY LOWER(business_name),
              business_id
"""

LOCK_BUSINESS_ACCESS = """
    SELECT is_active
      FROM second_serving.business
     WHERE business_id = %(organization_id)s
       FOR SHARE
"""

COUNT_NONPROFITS = """
    SELECT COUNT(*) AS n
      FROM second_serving.nonprofit
     WHERE (organization_name ILIKE %(q)s ESCAPE '!' OR email ILIKE %(q)s ESCAPE '!')
       AND (%(active)s::boolean IS NULL OR is_active = %(active)s)
"""

LIST_NONPROFITS = """
    SELECT nonprofit_id,
           organization_name,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active,
           organization_name AS label,
           nonprofit_id AS id
      FROM second_serving.nonprofit
     WHERE (organization_name ILIKE %(q)s ESCAPE '!' OR email ILIKE %(q)s ESCAPE '!')
       AND (%(active)s::boolean IS NULL OR is_active = %(active)s)
     ORDER BY LOWER(organization_name),
              nonprofit_id
     LIMIT %(limit)s
    OFFSET %(offset)s
"""

GET_NONPROFIT = """
    SELECT nonprofit_id,
           organization_name,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active
      FROM second_serving.nonprofit
     WHERE nonprofit_id = %(organization_id)s
"""

LOCK_NONPROFIT = """
    SELECT nonprofit_id,
           organization_name,
           email,
           phone,
           street,
           city,
           state,
           zip_code,
           is_active
      FROM second_serving.nonprofit
     WHERE nonprofit_id = %(organization_id)s
       FOR UPDATE
"""

CREATE_NONPROFIT = """
    INSERT INTO second_serving.nonprofit (
        organization_name,
        email,
        phone,
        street,
        city,
        state,
        zip_code
    )
    VALUES (
        %(organization_name)s,
        %(email)s,
        %(phone)s,
        %(street)s,
        %(city)s,
        %(state)s,
        %(zip_code)s
    )
    RETURNING nonprofit_id AS id
"""

UPDATE_NONPROFIT = """
    UPDATE second_serving.nonprofit
       SET organization_name = %(organization_name)s,
           email = %(email)s,
           phone = %(phone)s,
           street = %(street)s,
           city = %(city)s,
           state = %(state)s,
           zip_code = %(zip_code)s
     WHERE nonprofit_id = %(organization_id)s
    RETURNING nonprofit_id AS id
"""

COUNT_NONPROFIT_PENDING_PICKUPS = """
    SELECT COUNT(*) AS n
      FROM second_serving.reservation AS v
      JOIN second_serving.request AS r
        ON r.request_id = v.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = v.listing_id
     WHERE r.nonprofit_id = %(organization_id)s
       AND v.cancelled_at IS NULL
       AND v.picked_up_at IS NULL
"""

SET_NONPROFIT_ACTIVE = """
    UPDATE second_serving.nonprofit
       SET is_active = %(active)s
     WHERE nonprofit_id = %(organization_id)s
"""

NONPROFIT_CHOICES = """
    SELECT nonprofit_id AS id,
           organization_name AS label,
           is_active
      FROM second_serving.nonprofit
     WHERE (NOT %(active_only)s OR is_active)
     ORDER BY LOWER(organization_name),
              nonprofit_id
"""

LOCK_NONPROFIT_ACCESS = """
    SELECT is_active
      FROM second_serving.nonprofit
     WHERE nonprofit_id = %(organization_id)s
       FOR SHARE
"""
