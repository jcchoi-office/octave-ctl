from pathlib import Path

import pytest

from app.config import ConfigError, Settings


def test_defaults_match_prd():
    s = Settings.from_env({})
    assert (s.port, s.retention_days, s.max_upload_mb, s.max_duration_min, s.torch_threads) == (
        8000, 7, 200, 20, 0,
    )
    assert s.data_dir == Path("/data")
    assert s.max_upload_bytes == 200 * 1024 * 1024
    assert s.max_duration_sec == 1200


def test_values_are_read():
    s = Settings.from_env({"PORT": "9000", "DATA_DIR": "/x", "RETENTION_DAYS": "3",
                           "MAX_UPLOAD_MB": "50", "MAX_DURATION_MIN": "10", "TORCH_THREADS": "4"})
    assert (s.port, s.data_dir, s.retention_days, s.max_upload_mb, s.max_duration_min,
            s.torch_threads) == (9000, Path("/x"), 3, 50, 10, 4)


def test_blank_values_fall_back_to_defaults():
    assert Settings.from_env({"PORT": " ", "DATA_DIR": ""}).port == 8000


@pytest.mark.parametrize("name,value", [
    ("PORT", "abc"), ("RETENTION_DAYS", "0"), ("MAX_UPLOAD_MB", "-1"),
    ("MAX_DURATION_MIN", "1.5"), ("TORCH_THREADS", "-2"),
])
def test_bad_values_are_rejected(name, value):
    with pytest.raises(ConfigError, match=name):
        Settings.from_env({name: value})
