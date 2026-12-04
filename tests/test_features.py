import pytest

from mokooli.features import churn_dataset


class _NeverQuery:
    def execute(self, query):
        raise AssertionError("SQL must not execute for invalid feature parameters")


def test_churn_dataset_rejects_invalid_cutoff_before_sql():
    with pytest.raises(ValueError, match="valid ISO date"):
        churn_dataset(_NeverQuery(), "2024-99-99", 90)


def test_churn_dataset_rejects_non_positive_horizon_before_sql():
    with pytest.raises(ValueError, match="positive integer"):
        churn_dataset(_NeverQuery(), "2024-01-01", 0)
