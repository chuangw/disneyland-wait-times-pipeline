"""
pipeline.py - Orchestration for the Python (extract -> validate -> load)
side of the pipeline. Two distinct entry points, matching the two source
roles we designed:

  - run_daily_poll(): the ongoing daily 6am extraction from the live API.
    This is what Airflow's PythonOperator task calls.
  - run_historical_backfill(): a ONE-TIME (or run-when-you-want-to-reseed)
    load from the historical dataset. NOT part of the daily DAG -- you run
    this manually, once, before the DAG's history has accumulated enough
    to be useful on its own.
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict

import pandas as pd

from src.config import PipelineConfig, load_config
from src.extractors.api_extractor import QueueTimesExtractor
from src.extractors.historical_extractor import HistoricalExtractor
from src.loaders.raw_loader import RawLoader
from src.loaders.validators import DataValidator
from src.utils.logging_config import get_logger

logger = get_logger(__name__)


def run_daily_poll(config: PipelineConfig, dag_run_id: str) -> Dict:
    started_at = datetime.utcnow()
    loader = RawLoader(config.database)
    validator = DataValidator(null_tolerance=0.0)

    try:
        extractor = QueueTimesExtractor(config.queue_times_api_base, config.park_id)
        records = extractor.extract_current_wait_times()
        df = pd.DataFrame(records)

        if df.empty:
            logger.warning("API returned zero rides -- nothing to load")
            loader.log_run(dag_run_id, "daily_poll", "success", 0, started_at, datetime.utcnow())
            return {"rows": 0, "report": {}}

        rides_df = df[["ride_id", "ride_name", "land"]].drop_duplicates(subset=["ride_name"]).copy()
        rides_df["park_id"] = config.park_id
        rides_df["_source"] = "queue_times_api"

        waits_df = df[["ride_name", "observed_at", "wait_time_minutes", "is_open"]].copy()
        waits_df["_source"] = "queue_times_api"

        validator.validate_data_quality(rides_df, "rides", required_columns=["ride_name"])
        validator.validate_data_quality(
            waits_df, "wait_time_observations",
            required_columns=["ride_name", "observed_at"],
        )

        rows_loaded = (
            loader.load(rides_df, table="rides")
            + loader.load(waits_df, table="wait_time_observations")
        )

        status = "success" if validator.all_passed() else "failed"
        loader.log_run(dag_run_id, "daily_poll", status, rows_loaded, started_at, datetime.utcnow())
        if status == "failed":
            raise ValueError(f"Data quality checks failed: {validator.report()}")
        return {"rows": rows_loaded, "report": validator.report()}
    except Exception as exc:
        loader.log_run(dag_run_id, "daily_poll", "failed", 0, started_at, datetime.utcnow(), str(exc))
        raise


def run_historical_backfill(config: PipelineConfig) -> Dict:
    """One-time backfill from the DisneylandData historical dataset. Run manually:
    python -m src.pipeline --backfill
    """
    started_at = datetime.utcnow()
    loader = RawLoader(config.database)
    validator = DataValidator(null_tolerance=0.0)
    total_rows = 0

    extractor = HistoricalExtractor(
        rides_lookup_path=config.input_path / "rides.csv",
        wait_times_path=config.input_path / "disneyRideTimes.csv",
        target_park_id=config.historical_park_id,
    )
    for chunk in extractor.extract_historical_waits(chunk_size=max(config.batch_size, 50_000)):
        validator.validate_data_quality(
            chunk, "wait_time_observations_backfill",
            required_columns=["ride_name", "observed_at"],
        )

        rides_df = chunk[["ride_name", "land"]].drop_duplicates(subset=["ride_name"]).copy()
        rides_df["_source"] = "historical_backfill"

        waits_df = chunk[["ride_name", "observed_at", "wait_time_minutes", "is_open"]].copy()
        waits_df["_source"] = "historical_backfill"

        total_rows += loader.load(rides_df, table="rides") + loader.load(waits_df, table="wait_time_observations")

    loader.log_run("manual_backfill", "historical_backfill", "success", total_rows, started_at, datetime.utcnow())
    logger.info("Backfill complete: %d rows loaded", total_rows)
    return {"rows": total_rows, "report": validator.report()}


if __name__ == "__main__":
    import sys
    config = load_config()
    if "--backfill" in sys.argv:
        run_historical_backfill(config)
    else:
        run_daily_poll(config, dag_run_id="manual_local_run")