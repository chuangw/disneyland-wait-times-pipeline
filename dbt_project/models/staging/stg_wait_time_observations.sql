-- Cleans raw.wait_time_observations. De-duplicates exact (ride_name,
-- observed_at) collisions -- e.g. if the CSV backfill and a live poll ever
-- overlapped on the same timestamp, keep whichever was ingested most
-- recently rather than double-counting the observation.

with source as (
    select * from {{ source('raw', 'wait_time_observations') }}
),

deduped as (
    select
        *,
        row_number() over (
            partition by lower(trim(ride_name)), observed_at
            order by _extracted_at desc
        ) as rn
    from source
)

select
    trim(ride_name)     as ride_name,
    observed_at,
    wait_time_minutes,
    is_open,
    _source
from deduped
where rn = 1
  and ride_name is not null
  and observed_at is not null
