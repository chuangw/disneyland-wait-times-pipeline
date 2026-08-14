-- Cleans raw.rides. Deduped by ride_name (our cross-source join key --
-- see the note in sql/init_database.sql on why ride_id isn't reliable
-- across both the CSV backfill and the API).

with source as (
    select * from {{ source('raw', 'rides') }}
),

deduped as (
    select
        *,
        row_number() over (
            partition by lower(trim(ride_name))
            order by _extracted_at desc
        ) as rn
    from source
)

select
    trim(ride_name)          as ride_name,
    ride_id,
    land,
    park_id,
    _source
from deduped
where rn = 1
  and ride_name is not null
