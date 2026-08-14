"""
raw_loader.py - Writes extracted DataFrames into the `raw` schema.
Same pattern as the customer/order/product pipeline: atomic per-batch
writes, raw is append-only (a full audit trail of every poll/backfill).
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import create_engine

from src.config import DatabaseConfig
from src.utils.logging_config import get_logger

logger = get_logger(__name__)


class RawLoader:
    def __init__(self, config: DatabaseConfig):
        self.engine = create_engine(config.sqlalchemy_url)

    def load(self, df: pd.DataFrame, table: str, schema: str = "raw") -> int:
        if df.empty:
            logger.info("Skipping load into %s.%s -- empty batch", schema, table)
            return 0
        with self.engine.begin() as conn:
            df.to_sql(table, conn, schema=schema, if_exists="append", index=False)
        logger.info("Loaded %d row(s) into %s.%s", len(df), schema, table)
        return len(df)

    def log_run(
        self, dag_run_id: str, stage: str, status: str,
        rows_processed: int, started_at, finished_at, error_message: str = None,
    ) -> None:
        record = pd.DataFrame([{
            "dag_run_id": dag_run_id,
            "stage": stage,
            "status": status,
            "rows_processed": rows_processed,
            "started_at": started_at,
            "finished_at": finished_at,
            "error_message": error_message,
        }])
        with self.engine.begin() as conn:
            record.to_sql("pipeline_runs", conn, schema="raw", if_exists="append", index=False)
