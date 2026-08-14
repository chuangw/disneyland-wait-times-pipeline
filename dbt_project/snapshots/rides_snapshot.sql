{#
    SCD2 for the rides dimension.

    IMPORTANT DESIGN CALL: check_cols is ['land'] ONLY -- deliberately NOT
    including is_open, even though is_open is a real attribute of a ride.

    Why: is_open flips true/false many times a DAY under completely normal
    operation (rides go down for routine maintenance, weather holds, ride
    breakdowns, then reopen). If is_open were in check_cols, every single
    poll where a ride's open/closed state differed from the last poll would
    mint a brand new dimension row -- you'd get an SCD2 table with dozens
    of "versions" per ride per day, which defeats the entire purpose of a
    dimension table (stable, slowly-changing context) and turns it into
    what should have been the FACT table's job.

    is_open belongs in wait_time_observations (the fact table) as a
    property of each individual reading, which is exactly where it already
    lives. The snapshot only tracks genuinely infrequent structural
    changes: which land a ride is assigned to (rare -- usually only
    changes during a retheming or park reorganization).

    This is the same principle as "don't put last_login in check_cols" from
    the customer/order/product pipeline -- a column that changes on nearly
    every observation is operational/fact data, not dimensional data.
#}

{% snapshot rides_snapshot %}

{{
    config(
      target_schema='analytics',
      unique_key='ride_name',
      strategy='check',
      check_cols=['land'],
    )
}}

select
    ride_name,
    land,
    park_id
from {{ ref('stg_rides') }}

{% endsnapshot %}
