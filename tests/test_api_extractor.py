from unittest.mock import MagicMock, patch

from src.extractors.api_extractor import QueueTimesExtractor


def _mock_response(payload):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = payload
    resp.raise_for_status = MagicMock()
    return resp


def test_flattens_lands_and_rides():
    payload = {
        "lands": [
            {"id": 1, "name": "Tomorrowland", "rides": [
                {"id": 100, "name": "Space Mountain", "is_open": True,
                 "wait_time": 45, "last_updated": "2026-08-13T13:00:00.000Z"},
            ]},
        ],
        "rides": [],
    }
    with patch("requests.get", return_value=_mock_response(payload)):
        extractor = QueueTimesExtractor(api_base="https://queue-times.com", park_id=16)
        records = extractor.extract_current_wait_times()

    assert len(records) == 1
    assert records[0]["ride_name"] == "Space Mountain"
    assert records[0]["land"] == "Tomorrowland"
    assert records[0]["wait_time_minutes"] == 45


def test_handles_rides_with_no_land():
    payload = {"lands": [], "rides": [
        {"id": 200, "name": "Mystery Ride", "is_open": False, "wait_time": 0,
         "last_updated": "2026-08-13T13:00:00.000Z"},
    ]}
    with patch("requests.get", return_value=_mock_response(payload)):
        extractor = QueueTimesExtractor(api_base="https://queue-times.com", park_id=16)
        records = extractor.extract_current_wait_times()

    assert len(records) == 1
    assert records[0]["land"] is None
