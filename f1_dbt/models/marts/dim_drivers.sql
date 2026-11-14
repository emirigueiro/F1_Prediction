select
    driver_id,
    full_name,
    given_name,
    family_name,
    driver_code,
    permanent_number,
    date_of_birth,
    nationality

from {{ ref('stg_drivers') }}