"""
recommend_schedule.py - Given a target day-of-week, recommend a ride order
that minimizes expected wait time, using historical averages from
ride_recommendation_stats.

This is a deliberately SIMPLE heuristic for v1: rank rides by
historically-lowest average wait time in the target hour block, respecting
that a ride only counts if it has enough observations to trust. It is NOT
a forecasting model -- see README for why that's a reasonable v2, not a v1
requirement.

Usage:
    python scripts/recommend_schedule.py --day Saturday --start-hour 9 --end-hour 17
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running this script directly (python scripts/recommend_schedule.py)
# without needing PYTHONPATH set -- add the repo root (this script's parent
# directory) to sys.path so `from src...` imports resolve correctly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


import pandas as pd
from sqlalchemy import create_engine

from src.config import load_config


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", required=True, help="Day of week, e.g. Saturday")
    parser.add_argument("--start-hour", type=int, default=9)
    parser.add_argument("--end-hour", type=int, default=20)
    parser.add_argument("--min-observations", type=int, default=3,
                         help="Minimum historical readings before trusting a ride/hour average")
    return parser.parse_args()


def recommend(engine, day: str, start_hour: int, end_hour: int, min_observations: int) -> pd.DataFrame:
    query = """
        select ride_name, land, observed_hour, avg_wait_time_minutes, observation_count
        from analytics_analytics.ride_recommendation_stats
        where trim(observed_day_of_week) = %(day)s
          and observed_hour between %(start_hour)s and %(end_hour)s
          and observation_count >= %(min_obs)s
        order by observed_hour, avg_wait_time_minutes
    """
    return pd.read_sql(
        query, engine,
        params={"day": day, "start_hour": start_hour, "end_hour": end_hour, "min_obs": min_observations},
    )


def build_itinerary(stats: pd.DataFrame) -> pd.DataFrame:
    """
    Greedy assignment: for each hour block, pick the lowest-wait ride not
    already scheduled earlier that day, so the same ride isn't recommended
    twice in one itinerary.
    """
    scheduled = set()
    itinerary_rows = []
    for hour, group in stats.groupby("observed_hour"):
        for _, row in group.iterrows():
            if row["ride_name"] not in scheduled:
                itinerary_rows.append(row)
                scheduled.add(row["ride_name"])
                break
    return pd.DataFrame(itinerary_rows)


def main() -> None:
    args = parse_args()
    config = load_config()
    engine = create_engine(config.database.sqlalchemy_url)

    stats = recommend(engine, args.day, args.start_hour, args.end_hour, args.min_observations)
    if stats.empty:
        print(f"No historical data found for {args.day} between hours {args.start_hour}-{args.end_hour}.")
        print("Make sure you've run the historical backfill and the pipeline has data for this day.")
        return

    itinerary = build_itinerary(stats)
    print(f"\nSuggested ride order for a {args.day}:\n")
    for _, row in itinerary.iterrows():
        print(
            f"  {int(row['observed_hour']):02d}:00  {row['ride_name']:<30} "
            f"(~{row['avg_wait_time_minutes']:.0f} min avg wait, {row['land']})"
        )
    print()


if __name__ == "__main__":
    main()
