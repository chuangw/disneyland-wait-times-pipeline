-- Fact table: one row per observation, enriched with the ride's CURRENT
-- land assignment (is_current = true) for readability. We join to current
-- state rather than point-in-time state here deliberately -- for "which
-- land is this ride in right now," that's the more useful question than
-- "which land was it in exactly when this specific reading was taken."

select
    obs.ride_name,
    dim.land,
    obs.observed_at,
    date(obs.observed_at) as observed_date,
    extract(hour from obs.observed_at) as observed_hour,
    to_char(obs.observed_at, 'Day') as observed_day_of_week,
    obs.wait_time_minutes,
    obs.is_open,
    obs._source
from {{ ref('stg_wait_time_observations') }} obs
left join {{ ref('dim_rides') }} dim
    on obs.ride_name = dim.ride_name
    and dim.is_current = true
