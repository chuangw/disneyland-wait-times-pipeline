import pandas as pd

from src.extractors.kaggle_extractor import KaggleExtractor


def _write_csv(tmp_path, content: str):
    path = tmp_path / "historical_wait_times.csv"
    path.write_text(content)
    return path


def test_normalizes_common_column_names(tmp_path):
    path = _write_csv(tmp_path, (
        "attraction,datetime,wait_time\n"
        "Space Mountain,2024-06-01 10:00:00,25\n"
        "Matterhorn Bobsleds,2024-06-01 10:05:00,15\n"
    ))
    chunks = list(KaggleExtractor(path).extract_historical_waits(chunk_size=10))
    combined = pd.concat(chunks)
    assert len(combined) == 2
    assert set(combined.columns) >= {"ride_name", "observed_at", "wait_time_minutes", "is_open"}


def test_negative_wait_time_treated_as_closed(tmp_path):
    path = _write_csv(tmp_path, (
        "attraction,datetime,wait_time\n"
        "Space Mountain,2024-06-01 10:00:00,-999\n"
    ))
    chunks = list(KaggleExtractor(path).extract_historical_waits(chunk_size=10))
    combined = pd.concat(chunks)
    assert combined.iloc[0]["is_open"] == False
    assert combined.iloc[0]["wait_time_minutes"] == 0


def test_raises_on_missing_file(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        list(KaggleExtractor(tmp_path / "nope.csv").extract_historical_waits())
