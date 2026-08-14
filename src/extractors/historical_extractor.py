"""
historical_extractor.py - One-time historical backfill from the
Jester565/DisneylandData dataset (github.com/Jester565/DisneylandData):
two files, joined by ride ID:

  rides.csv (small, ~111 rows):
      id,parkID,name,land,height
      353289,336894,Animation Academy,Hollywood Land,NULL
      353291,330339,Astro Orbitor,Tomorrowland,NULL

  disneyRideTimes.csv (large, hosted on S3 -- too big for GitHub itself):
      rideID,dateTime,waitMins,fastPassTime,status
      353289,2017-05-22 00:56:31,NULL,NULL,Closed

Two parks are mixed together in rides.csv (Disneyland=330339,
California Adventure=336894) -- we filter to Disneyland only via the
rides lookup, since disneyRideTimes.csv itself has no park column.

NOTE: this dataset's numeric ride IDs (353289...) are a completely
different ID scheme than queue-times.com's (100, 123...) -- there's no
shared ID space between our two sources. This is exactly why the pipeline
uses ride_name as the cross-source join key throughout, not ride ID.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pandas as pd

from src.utils.logging_config import get_logger

logger = get_logger(__name__)


class HistoricalExtractor:
    def __init__(self, rides_lookup_path: Path, wait_times_path: Path, target_park_id: int):
        self.rides_lookup_path = Path(rides_lookup_path)
        self.wait_times_path = Path(wait_times_path)
        self.target_park_id = target_park_id

    def _load_rides_lookup(self) -> pd.DataFrame:
        """rides.csv is small -- load it fully into memory, filtered to our
        target park, indexed by ride ID for a fast join against each chunk
        of the (large) wait-times file."""
        if not self.rides_lookup_path.exists():
            raise FileNotFoundError(f"Rides lookup file not found: {self.rides_lookup_path}")

        rides = pd.read_csv(self.rides_lookup_path)
        rides.columns = [c.strip() for c in rides.columns]
        filtered = rides[rides["parkID"] == self.target_park_id]
        logger.info(
            "Loaded %d rides for park_id=%d (out of %d total across all parks in the file)",
            len(filtered), self.target_park_id, len(rides),
        )
        return filtered.set_index("id")[["name", "land"]]

    def extract_historical_waits(self, chunk_size: int = 50_000) -> Iterator[pd.DataFrame]:
        if not self.wait_times_path.exists():
            raise FileNotFoundError(
                f"Wait times file not found: {self.wait_times_path}. "
                f"Download it from https://s3-us-west-2.amazonaws.com/disneyridetimes/disneyRideTimes.csv"
            )

        rides_lookup = self._load_rides_lookup()
        total_rows = 0

        logger.info("Backfilling historical wait times from %s", self.wait_times_path)
        for chunk in pd.read_csv(self.wait_times_path, chunksize=chunk_size, low_memory=False):
            chunk.columns = [c.strip() for c in chunk.columns]

            # Inner join drops rows for rides not in our target park --
            # this is how California Adventure rides get filtered out,
            # since disneyRideTimes.csv itself has no park column.
            merged = chunk.merge(rides_lookup, left_on="rideID", right_index=True, how="inner")
            if merged.empty:
                continue

            # The real dataset has far more status values than just
            # Operating/Closed -- confirmed by inspecting the actual file
            # (not guessed): Coming Soon, Down, Extra Magic Hour and Magic
            # Morning, Extra Magic Hours, Opening Soon, Operates
            # Seasonally, Renewal, See Times Guide, Special Ticketed Event.
            #
            # Only statuses that clearly mean "the ride is actively running
            # right now" count as open. "Extra Magic Hour(s)" is a special
            # early/late access window where select rides DO run, so it
            # counts as open. Everything else defaults to closed/not-open
            # -- conservative on purpose, since we can't be confident a
            # wait time is meaningful for ambiguous statuses like "Operates
            # Seasonally" or "Special Ticketed Event" without knowing more
            # about what those specifically mean.
            OPEN_STATUSES = {"operating", "extra magic hour and magic morning", "extra magic hours"}
            is_open = merged["status"].astype(str).str.strip().str.lower().isin(OPEN_STATUSES)
            wait_minutes = pd.to_numeric(merged["waitMins"], errors="coerce").fillna(0).clip(lower=0)

            normalized = pd.DataFrame({
                "ride_name": merged["name"].astype(str).str.strip(),
                "land": merged["land"],
                "observed_at": pd.to_datetime(merged["dateTime"], errors="coerce"),
                "wait_time_minutes": wait_minutes,
                "is_open": is_open,
            })

            valid = normalized.dropna(subset=["observed_at", "ride_name"])
            dropped = len(normalized) - len(valid)
            if dropped:
                logger.warning("Dropped %d row(s) with missing ride name or timestamp", dropped)

            total_rows += len(valid)
            yield valid

        logger.info("Backfilled %d historical wait-time observations", total_rows)