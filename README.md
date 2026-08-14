# Disneyland Ride Wait Times Pipeline

A daily ELT pipeline tracking Disneyland (Anaheim) ride wait times, using dbt-managed
SCD2 history on the rides dimension, and a simple heuristic scheduler that recommends
a ride order to minimize wait time on a given day.

Built as a second, independent portfolio project after
[data-pipeline-portfolio](../data-pipeline-portfolio) -- same core stack (Python, dbt,
Airflow, Postgres), applied to a different domain and a genuinely different data shape.

## Why this project, and why it's scoped the way it is

- **Two data sources, with distinct roles, not two copies of the same thing**: a
  one-time historical backfill from the
  [Jester565/DisneylandData](https://github.com/Jester565/DisneylandData) dataset
  (~1.5M real observations spanning May 2017 – September 2018), and an ongoing daily
  poll of the free [queue-times.com](https://queue-times.com) API (`park_id=16` =
  Disneyland Park, Anaheim). The historical set seeds real past data; the API keeps
  the dataset growing forward. They're not reconciled against each other because
  they cover non-overlapping time ranges by design.
- **The two sources use completely unrelated ride-ID numbering schemes** (queue-times.com:
  small integers like `100`; DisneylandData: `353289`-style IDs). There's no shared ID space
  to join on, so the whole pipeline uses normalized `ride_name` as the cross-source key
  instead — see `historical_extractor.py`'s module docstring for the full reasoning.
- **No Spark.** A few dozen rides and a modest volume of daily readings doesn't come
  close to the data volume where a distributed engine earns its startup cost -- see
  the [first project's README](../data-pipeline-portfolio/README.md) for the fuller
  reasoning on when Spark is/isn't worth it. Using it here anyway would be a
  contrived example, not a real one.
- **SCD2 deliberately does NOT include `is_open`.** A ride's open/closed status
  flips multiple times a day under completely normal operation (maintenance,
  weather holds, brief downtime) -- if that were in the snapshot's `check_cols`,
  every poll would mint new dimension rows, and the table would balloon into
  something that should have been fact data, not dimension data. The snapshot only
  tracks `land` (which area a ride is in) -- a genuinely rare, structural change.
  `is_open` lives in the fact table (`fct_wait_time_observations`), as a property
  of each reading. See `dbt_project/snapshots/rides_snapshot.sql` for the full
  reasoning in comments.
- **Honest limitation on the recommendation feature**: since the live poll only
  captures one reading per ride per day (6am), it alone can't build a real
  hour-of-day wait curve -- that granularity comes from the historical
  backfill, which has multiple readings per day. The daily poll mainly improves
  day-of-week and long-run trend signal as more days accumulate. The scheduler is a
  simple historical-average heuristic, not a forecasting model -- a reasonable v2,
  not a v1 requirement.

## Data flow

```
DisneylandData historical CSVs (one-time)  ─┐
queue-times.com API (daily, 6am)            ─┴─► raw ─► dbt (staging → SCD2 rides snapshot → marts) ─► scripts/recommend_schedule.py
```

## Repo layout

```
sql/init_database.sql              Raw schema + source tables
.env.example
requirements.txt
docker-compose.yml                 Local Postgres (port 5433, distinct from the
                                    first project's Postgres so both can run at once)

src/
  config.py
  pipeline.py                      run_daily_poll() [Airflow entry] / run_historical_backfill() [manual]
  extractors/
    api_extractor.py               queue-times.com daily poll
    historical_extractor.py        One-time backfill from DisneylandData (rides.csv + disneyRideTimes.csv, joined)
  loaders/
    raw_loader.py, validators.py

dbt_project/
  models/staging/                  stg_rides, stg_wait_time_observations
  snapshots/rides_snapshot.sql     SCD2 on `land` only (see design note above)
  models/marts/
    dim_rides.sql                  Readable wrapper over the snapshot
    fct_wait_time_observations.sql Enriched fact table
    ride_recommendation_stats.sql  Aggregated by ride/hour/day-of-week

airflow/dags/wait_times_pipeline_dag.py   Daily DAG: poll -> dbt staging -> snapshot -> marts -> test

scripts/recommend_schedule.py      Heuristic ride-order recommender (run manually/on demand)
tests/                             pytest: extractor logic
```

## Setup

1. **Install dependencies**
   ```bash
   python3.11 -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Start Postgres**
   ```bash
   docker compose up -d
   docker exec -i disneyland_postgres psql -U postgres < sql/init_database.sql
   ```

3. **Configure environment**
   ```bash
   cp .env.example .env
   ```

4. **Get the historical data** — from
   [Jester565/DisneylandData](https://github.com/Jester565/DisneylandData): two files, joined
   by ride ID (small `rides.csv` + a large wait-times file hosted on S3, since it's too big
   for GitHub itself). Note: this dataset's ride IDs are a completely different numbering
   scheme than queue-times.com's — `ride_name` is the join key across both sources, not ID.
   ```bash
   curl -sL https://github.com/Jester565/DisneylandData/raw/refs/heads/master/rides.csv \
     -o data/input/rides.csv
   curl -sL https://s3-us-west-2.amazonaws.com/disneyridetimes/disneyRideTimes.csv \
     -o data/input/disneyRideTimes.csv
   ```
   `rides.csv` covers both parks in the Disneyland Resort (Disneyland=330339,
   California Adventure=336894) — `HistoricalExtractor` filters to Disneyland only via
   `HISTORICAL_PARK_ID` in `.env`.

5. **Run the one-time historical backfill**
   ```bash
   python -m src.pipeline --backfill
   ```

6. **Run dbt** (staging before snapshot before marts -- same ordering reason as the
   first project: `dbt snapshot` doesn't build its own upstream dependencies)
   ```bash
   cp dbt_project/profiles.yml.example ~/.dbt/profiles.yml
   cd dbt_project
   dbt run --select stg_rides stg_wait_time_observations
   dbt snapshot
   dbt run --select dim_rides fct_wait_time_observations ride_recommendation_stats
   dbt test
   cd ..
   ```

7. **Try the recommender**
   ```bash
   python scripts/recommend_schedule.py --day Saturday --start-hour 9 --end-hour 20
   ```

8. **Run Airflow** for the ongoing daily poll -- same setup as the first project
   (`AIRFLOW_HOME`, `PYTHONPATH`, `NO_PROXY`, `OBJC_DISABLE_INITIALIZE_FORK_SAFETY`
   env vars if you're on macOS; see that project's README for the full explanation
   of each).

## Testing

```bash
pytest tests/
```

## Orchestration

The full pipeline running end-to-end in Airflow, unattended — daily poll through
dbt (staging → SCD2 snapshot → marts → tests):

![Airflow DAG graph, all tasks succeeded](docs/screenshots/airflow-dag-graph.png)

## A worked analysis: does holiday season actually affect wait times?

A real question worth asking of a dataset like this: are known high-traffic periods
(Thanksgiving, Christmas) actually busier, and by how much? Using the historical
backfill's real 2017 data, comparing Thanksgiving week 2017 (Nov 23-26) against a
regular week (Feb 12-15, 2018):

**First pass -- park-wide average, all rides:**

| Period | Avg wait (all rides) |
|---|---|
| Thanksgiving week 2017 | 13.7 min |
| Regular week (Feb 2018) | 13.3 min |

Essentially no difference. Surprising, and worth being suspicious of a surprising
result rather than accepting it at face value.

**The park-wide average was hiding the real effect.** Low-demand rides (short,
roughly constant lines regardless of crowd size) dilute the signal from actual
headliner attractions in a blended average. Filtering to the top 5 rides by
historical average wait (Star Wars: Rise of the Resistance was excluded here --
it doesn't exist in 2017 data, see the data-quality note below) and breaking out
by individual day instead of a 4-day blend:

| Date | Day | Avg wait, top-5 rides |
|---|---|---|
| 2017-11-23 | Thursday (Thanksgiving) | 50.4 min |
| 2017-11-24 | Friday | 49.8 min |
| 2017-11-25 | Saturday | 38.2 min |
| 2017-11-26 | Sunday | 23.3 min |

A real, sizeable effect -- more than double from Sunday to Thanksgiving Thursday --
once the analysis is scoped to the rides people actually queue for.

**A data quality catch along the way, worth documenting rather than quietly
fixing**: an unfiltered "top rides by average wait" query surfaced "Star Wars:
Rise of the Resistance" (which didn't open until 2019) and two near-duplicate
entries for the same physical ride ("Indiana Jones Adventure" vs.
"Indiana Jones™ Adventure") in the same result set. Root cause: `ride_name` is
the deliberate cross-source join key (see the ID-mismatch note above), and
without a date filter, that query blended the 2017-2018 historical backfill with
live 2026 API polls -- two different eras of the park, where ride rosters and
naming conventions differ. The Thanksgiving comparison above was already
date-scoped, so this didn't affect those numbers, but it's a real, general risk
of a name-based join across sources captured years apart, worth remembering
before trusting any un-scoped aggregate query against this schema.

**Honest caveats on the finding itself:**
- This is one Thanksgiving vs. one comparison week -- a real pattern *in this
  specific data*, not something proven to generalize across years. Multiple
  years of data would be needed to validate that "holidays are reliably busier"
  rather than "this particular week happened to be."
- Thursday/Friday running higher than the Saturday/Sunday after is an interesting
  detail worth flagging as a hypothesis, not a proven fact: plausibly, people
  taking off work specifically for the holiday skew differently from the
  following weekend, which drifts back toward a more typical crowd. This dataset
  alone can't confirm that explanation.

## Claude Skill: SQL → dbt Staging Model Scaffolder

This repo also includes a custom [Claude Skill](.claude/skills/sql-to-dbt-staging/)
that automates dbt staging-model scaffolding from a raw table's schema --
inferring the natural key, deduplication strategy, and test coverage rather
than just doing syntax conversion (the real difficulty in this kind of
automation is schema judgment, not SQL syntax). Built from the house style
observed across both real dbt projects in this portfolio. See its own
README for details, a worked example, and its test suite.

## What I'd add with more time

- A second park (Disney California Adventure, `park_id=17` -- same resort, easy
  extension of the existing `park_id` field) or Walt Disney World's four parks.
- A real forecasting model instead of the historical-average heuristic, once enough
  daily-poll history has accumulated to make one worthwhile.
- Weather data as a third source, joined against wait times -- there's a real,
  interesting question in whether hot/humid days correlate with shorter lines.
