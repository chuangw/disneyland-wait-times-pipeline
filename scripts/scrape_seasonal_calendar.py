"""
scrape_seasonal_calendar.py - ONE-TIME, manually-run script that pulls
per-day average/max wait times from queue-times.com's public calendar
pages for a deliberately small, targeted set of dates -- NOT an exhaustive
multi-year scrape.

Why targeted dates instead of every day of several years: the question we
actually care about is "are known high-traffic weeks meaningfully busier
than a normal week" -- that's answerable with ~50 well-chosen dates. An
exhaustive scrape (1000+ requests) would answer the same question with far
more risk (site load, ToS ambiguity) for no real additional insight.

All 2025 dates -- a fully completed year, so every one of these reflects
real observed history, not a crowd-level prediction for a future date.

Categories chosen:
  - 4 "regular" weeks, one per season (a normal week, no known events)
  - Thanksgiving week (Nov 24-30, 2025)
  - Christmas/New Year's week (Dec 24-30, 2025)
  - A known summer-peak week (July 4th week, Jul 1-7, 2025)

Usage:
    python scripts/scrape_seasonal_calendar.py

Before running: please check queue-times.com's robots.txt / terms
yourself. This script rate-limits to 1 request per 1.5s and identifies
itself via User-Agent as a personal project, but that's not a substitute
for you confirming this kind of access is OK with them.
"""
from __future__ import annotations

import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import requests

from src.config import load_config
from src.loaders.raw_loader import RawLoader
from src.utils.logging_config import get_logger

logger = get_logger(__name__)

BASE_URL = "https://queue-times.com/en-US/parks/16/calendar"
USER_AGENT = "Personal-portfolio-project (one-time research script; contact: will.chuang06@gmail.com)"
REQUEST_DELAY_SECONDS = 1.5


def _week_dates(start: date) -> List[date]:
    return [start + timedelta(days=i) for i in range(7)]


DATE_CATEGORIES: List[Tuple[str, List[date]]] = [
    ("regular_winter", _week_dates(date(2025, 2, 10))),
    ("regular_spring", _week_dates(date(2025, 4, 14))),
    ("regular_fall", _week_dates(date(2025, 9, 22))),
    ("regular_summer", _week_dates(date(2025, 8, 11))),
    ("summer_peak_july4", _week_dates(date(2025, 7, 1))),
    ("thanksgiving", _week_dates(date(2025, 11, 24))),
    ("christmas_new_year", _week_dates(date(2025, 12, 24))),
]


def _fetch_calendar_page(target_date: date) -> str:
    url = f"{BASE_URL}/{target_date.year}/{target_date.month:02d}/{target_date.day:02d}"
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
    response.raise_for_status()
    return response.text


def _parse_crowd_level(html: str) -> float | None:
    match = re.search(r"Crowd level\s+(\d+)%", html)
    return float(match.group(1)) if match else None


def _parse_average_wait_table(html: str) -> pd.DataFrame | None:
    """
    Defensive parsing: pandas.read_html() finds every <table> on the page
    regardless of CSS class names (which we can't see/verify in advance).
    We then identify the RIGHT table by checking its column headers for
    "average" -- since both the avg-wait and max-wait tables share a
    similar shape, this is more robust than assuming a fixed table index.
    """
    try:
        tables = pd.read_html(html)
    except ValueError:
        logger.warning("No tables found on page")
        return None

    for table in tables:
        columns_lower = [str(c).lower() for c in table.columns]
        if any("average" in c and "wait" in c for c in columns_lower):
            return table
    logger.warning("Could not find the 'average wait time by ride' table on this page")
    return None


def scrape(dry_run: bool = False) -> pd.DataFrame:
    all_rows = []

    for category, dates in DATE_CATEGORIES:
        for target_date in dates:
            logger.info("Fetching %s (%s)", target_date, category)
            try:
                html = _fetch_calendar_page(target_date)
            except requests.exceptions.RequestException as exc:
                logger.warning("Failed to fetch %s: %s -- skipping", target_date, exc)
                time.sleep(REQUEST_DELAY_SECONDS)
                continue

            crowd_level = _parse_crowd_level(html)
            table = _parse_average_wait_table(html)

            if table is not None:
                # Expect two columns: ride name, average wait minutes --
                # rename defensively by position since exact header text
                # isn't guaranteed to match what we saw in an earlier fetch.
                table = table.iloc[:, :2]
                table.columns = ["ride_name", "avg_wait_time_minutes"]
                table["observed_date"] = target_date
                table["week_category"] = category
                table["crowd_level_pct"] = crowd_level
                all_rows.append(table)

            time.sleep(REQUEST_DELAY_SECONDS)

    if not all_rows:
        logger.warning("No data collected at all -- check the parsing logic against a real page")
        return pd.DataFrame()

    result = pd.concat(all_rows, ignore_index=True)
    logger.info("Collected %d rows across %d dates", len(result), sum(len(d) for _, d in DATE_CATEGORIES))
    return result


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    df = scrape()

    if df.empty:
        print("No data collected -- nothing to load.")
        sys.exit(1)

    print(df.head(20).to_string())
    print(f"\nTotal rows: {len(df)}")

    if dry_run:
        print("\n--dry-run set -- not loading into the database.")
    else:
        config = load_config()
        loader = RawLoader(config.database)
        loader.load(df, table="seasonal_wait_stats")
        print("\nLoaded into raw.seasonal_wait_stats")