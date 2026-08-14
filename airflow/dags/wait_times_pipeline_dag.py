"""
wait_times_pipeline_dag.py - Daily orchestration for the Disneyland wait
times pipeline.

Task graph:
    daily_poll -> dbt_deps -> dbt_run_staging -> dbt_snapshot -> dbt_run_marts -> dbt_test -> quality_report

No Spark task here, deliberately -- see README for why. The historical
Kaggle backfill is NOT part of this DAG; it's a one-time manual step
(python -m src.pipeline --backfill), run once before this DAG's own
history has accumulated.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator
from airflow.utils.trigger_rule import TriggerRule

from src.config import load_config
from src.pipeline import run_daily_poll

PROJECT_ROOT = Path(os.environ["AIRFLOW_HOME"]).parent
DBT_PROJECT_DIR = PROJECT_ROOT / "dbt_project"

default_args = {
    "owner": "will",
    "depends_on_past": False,
    "start_date": datetime(2026, 1, 1),
    "email_on_failure": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=30),
}


def _daily_poll(**context):
    config = load_config()
    return run_daily_poll(config, dag_run_id=context["run_id"])


def _publish_quality_report(**context):
    ti = context["ti"]
    report = ti.xcom_pull(task_ids="daily_poll")
    print("=== Data Quality Report ===")
    print(report)


with DAG(
    dag_id="disneyland_wait_times_pipeline",
    default_args=default_args,
    description="Daily poll of Disneyland ride wait times -> raw -> dbt (SCD2 rides + marts)",
    schedule_interval="0 6 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["portfolio", "elt", "dbt", "disneyland"],
) as dag:

    daily_poll = PythonOperator(
        task_id="daily_poll",
        python_callable=_daily_poll,
    )

    dbt_run_staging = BashOperator(
        task_id="dbt_run_staging",
        bash_command=f"cd {DBT_PROJECT_DIR} && dbt run --select stg_rides stg_wait_time_observations",
    )

    dbt_snapshot = BashOperator(
        task_id="dbt_snapshot",
        bash_command=f"cd {DBT_PROJECT_DIR} && dbt snapshot",
    )

    dbt_run_marts = BashOperator(
        task_id="dbt_run_marts",
        bash_command=(
            f"cd {DBT_PROJECT_DIR} && "
            "dbt run --select dim_rides fct_wait_time_observations ride_recommendation_stats"
        ),
    )

    dbt_test = BashOperator(
        task_id="dbt_test",
        bash_command=f"cd {DBT_PROJECT_DIR} && dbt test",
    )

    quality_report = PythonOperator(
        task_id="quality_report",
        python_callable=_publish_quality_report,
        trigger_rule=TriggerRule.ALL_DONE,
    )

    daily_poll >> dbt_run_staging >> dbt_snapshot >> dbt_run_marts >> dbt_test >> quality_report
