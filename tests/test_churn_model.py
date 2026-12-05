import pandas as pd
import pytest

from mokooli.churn_model import train_evaluate
from mokooli.features import CATEGORICAL, NUMERIC


def test_churn_model_rejects_too_small_or_single_class_cohort(tmp_path):
    frame = pd.DataFrame({
        **{column: [0.0] * 10 for column in NUMERIC},
        **{column: ["unknown"] * 10 for column in CATEGORICAL},
        "customer_id": range(10),
        "churned": [0] * 10,
    })
    with pytest.raises(ValueError, match="At least 40 customers"):
        train_evaluate(frame, seed=42, models_dir=tmp_path)
