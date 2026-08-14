"""
api_extractor.py - Pulls live ride wait times from queue-times.com's free
public API. No auth required.

Real API shape (confirmed against the live endpoint):
    GET {base}/parks/{park_id}/queue_times.json
    {
      "lands": [
        {"id": ..., "name": "Tomorrowland", "rides": [
          {"id": 123, "name": "Space Mountain", "is_open": true,
           "wait_time": 45, "last_updated": "2026-08-13T13:05:00.000Z"},
          ...
        ]},
        ...
      ],
      "rides": []  -- rides not assigned to any land, if any
    }

Implements retry-with-backoff for transient failures, same pattern as the
customer/order/product pipeline's API extractor.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

import requests

from src.utils.logging_config import get_logger
from src.utils.retry import retry_with_backoff

logger = get_logger(__name__)

RETRYABLE_EXCEPTIONS = (requests.exceptions.Timeout, requests.exceptions.ConnectionError)


class QueueTimesExtractor:
    def __init__(self, api_base: str, park_id: int):
        self.api_base = api_base.rstrip("/")
        self.park_id = park_id

    @retry_with_backoff(exceptions=RETRYABLE_EXCEPTIONS, max_attempts=3, base_delay_seconds=2.0)
    def _fetch(self) -> Dict:
        url = f"{self.api_base}/parks/{self.park_id}/queue_times.json"
        response = requests.get(url, timeout=10)
        if response.status_code >= 500:
            response.raise_for_status()
        elif response.status_code == 429:
            raise requests.exceptions.ConnectionError("Rate limited (429)")
        response.raise_for_status()
        return response.json()

    def extract_current_wait_times(self) -> List[Dict]:
        """
        Flattens the lands->rides nested structure into a flat list of
        records ready to load, one dict per ride, with its land attached.
        """
        payload = self._fetch()
        polled_at = datetime.now(timezone.utc)
        records: List[Dict] = []

        for land in payload.get("lands", []):
            land_name = land.get("name")
            for ride in land.get("rides", []):
                records.append(self._to_record(ride, land_name, polled_at))

        # Rides not assigned to any land come back in a separate top-level list
        for ride in payload.get("rides", []):
            records.append(self._to_record(ride, None, polled_at))

        logger.info(
            "Fetched %d ride wait times for park_id=%d", len(records), self.park_id
        )
        return records

    @staticmethod
    def _to_record(ride: Dict, land_name: str | None, polled_at: datetime) -> Dict:
        return {
            "ride_id": ride.get("id"),
            "ride_name": ride.get("name"),
            "land": land_name,
            "is_open": ride.get("is_open"),
            "wait_time_minutes": ride.get("wait_time"),
            # last_updated is when queue-times.com itself last refreshed this
            # ride -- we ALSO capture polled_at (when WE fetched it), since
            # those can differ and polled_at is what our daily watermark
            # should actually be based on.
            "source_last_updated": ride.get("last_updated"),
            "observed_at": polled_at,
        }
