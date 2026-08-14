select
    dbt_scd_id as dim_ride_key,
    ride_name,
    land,
    park_id,
    dbt_valid_from as effective_start_date,
    coalesce(dbt_valid_to, timestamp '9999-12-31') as effective_end_date,
    (dbt_valid_to is null) as is_current
from {{ ref('rides_snapshot') }}
