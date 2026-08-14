-- Aggregated wait-time statistics by ride + hour-of-day + day-of-week.
-- This is what scripts/recommend_schedule.py actually queries.
--
-- Honest limitation, worth stating plainly: the ongoing daily API poll
-- only contributes ONE observation per ride per day (at ~6am), so it
-- alone can't build a real hour-of-day curve going forward. The
-- hour-of-day granularity in this table comes mostly from the Kaggle
-- historical backfill (which has multiple readings per day). As more
-- days accumulate from the live poll, day-of-week and long-run trend
-- signal improves even though intraday granularity doesn't.

select
    ride_name,
    land,
    observed_hour,
    trim(observed_day_of_week) as observed_day_of_week,
    count(*) as observation_count,
    round(avg(wait_time_minutes), 1) as avg_wait_time_minutes,
    max(wait_time_minutes) as max_wait_time_minutes,
    round(avg(case when is_open then 1.0 else 0.0 end), 2) as pct_observed_open
from {{ ref('fct_wait_time_observations') }}
where is_open = true  -- closed-ride readings (wait_time = 0) would skew averages down
group by ride_name, land, observed_hour, trim(observed_day_of_week)
