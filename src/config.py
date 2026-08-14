"""
config.py - Configuration management, loaded from environment variables.
Same pattern as the customer/order/product pipeline: nothing environment-
specific is hardcoded here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    database: str
    username: str
    password: str

    @property
    def sqlalchemy_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.username}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )


@dataclass(frozen=True)
class PipelineConfig:
    database: DatabaseConfig
    park_id: int                    # queue-times.com's ID for Disneyland (16)
    historical_park_id: int         # DisneylandData dataset's OWN ID for Disneyland (330339) --
                                     # a completely different numbering scheme, unrelated to park_id.
                                     # See historical_extractor.py's module docstring.
    queue_times_api_base: str
    input_path: Path
    output_path: Path
    batch_size: int = 1000
    log_level: str = "INFO"


def _require_env(key: str, default: str | None = None) -> str:
    value = os.getenv(key, default)
    if value is None:
        raise EnvironmentError(
            f"Missing required environment variable: {key}. "
            f"Copy .env.example to .env and fill in real values."
        )
    return value


def load_config() -> PipelineConfig:
    db = DatabaseConfig(
        host=_require_env("DB_HOST", "localhost"),
        port=int(_require_env("DB_PORT", "5433")),
        database=_require_env("DB_NAME", "disneyland_analytics"),
        username=_require_env("DB_USER", "pipeline_user"),
        password=_require_env("DB_PASSWORD", "secure_password"),
    )

    return PipelineConfig(
        database=db,
        park_id=int(os.getenv("PARK_ID", "16")),  # 16 = Disneyland Park (Anaheim) on queue-times.com
        historical_park_id=int(os.getenv("HISTORICAL_PARK_ID", "330339")),  # DisneylandData's own ID
        queue_times_api_base=_require_env(
            "QUEUE_TIMES_API_BASE", "https://queue-times.com"
        ),
        input_path=Path(_require_env("INPUT_PATH", "./data/input")),
        output_path=Path(_require_env("OUTPUT_PATH", "./data/output")),
        batch_size=int(os.getenv("BATCH_SIZE", "1000")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
