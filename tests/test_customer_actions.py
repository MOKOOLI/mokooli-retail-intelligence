import pandas as pd
import pytest

from mokooli.customer_actions import build_customer_action_plan


def sample_rfm():
    return pd.DataFrame(
        [
            ["C1", "New / developing", 2, 1, 25.0, 25.0, 20.0],
            ["C2", "At risk", 120, 4, 420.0, 105.0, 82.0],
            ["C3", "Hibernating", 160, 1, 30.0, 30.0, 10.0],
            ["C4", "Champions", 4, 8, 900.0, 112.5, 98.0],
            ["C5", "Loyal customers", 20, 3, 180.0, 60.0, 75.0],
        ],
        columns=[
            "customer_id", "segment", "recency_days", "frequency",
            "monetary", "avg_order_value", "rfm_score",
        ],
    )


def test_action_plan_maps_each_segment_to_explainable_action():
    plan = build_customer_action_plan(sample_rfm()).set_index("customer_id")

    assert plan.loc["C2", "priority"] == "high"
    assert "win-back" in plan.loc["C2", "recommended_action"]
    assert plan.loc["C3", "priority"] == "high"
    assert plan.loc["C4", "priority"] == "medium"
    assert plan.loc["C1", "priority"] == "low"
    assert plan["reason"].notna().all()


def test_action_plan_prioritizes_high_value_customers_within_priority():
    plan = build_customer_action_plan(sample_rfm())

    assert plan.iloc[0]["customer_id"] == "C2"
    assert plan.iloc[1]["customer_id"] == "C3"


def test_action_plan_empty_input_returns_expected_columns():
    frame = sample_rfm().iloc[0:0]
    plan = build_customer_action_plan(frame)

    assert plan.empty
    assert "recommended_action" in plan.columns


def test_action_plan_rejects_unknown_segment():
    frame = sample_rfm()
    frame.loc[0, "segment"] = "Unknown"

    with pytest.raises(ValueError, match="Unsupported RFM segments"):
        build_customer_action_plan(frame)


def test_action_plan_rejects_missing_required_columns():
    with pytest.raises(ValueError, match="Missing columns"):
        build_customer_action_plan(pd.DataFrame({"customer_id": ["C1"]}))
