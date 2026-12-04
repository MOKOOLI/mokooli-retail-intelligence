import pytest

from mokooli.config import Config


def test_config_rejects_invalid_dataset_sizes():
    with pytest.raises(ValueError, match="must be positive"):
        Config(n_customers=0)


def test_config_rejects_invalid_date_range():
    with pytest.raises(ValueError, match="later than"):
        Config(start_date="2024-12-31", end_date="2024-01-01")


def test_config_rejects_excessive_anomaly_rate():
    with pytest.raises(ValueError, match="anomaly_rate"):
        Config(anomaly_rate=0.5)
