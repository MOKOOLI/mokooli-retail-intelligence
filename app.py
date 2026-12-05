"""MOKOOLI Retail Intelligence pilot UI.

Run locally with: streamlit run app.py

This is a single-user demonstration. It does not provide authentication,
tenant isolation, persistent storage, or production-grade data governance.
"""
from __future__ import annotations

import io
from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from mokooli.uploaded_analytics import build_rfm
from mokooli.uploaded_insights import build_uploaded_insights

st.set_page_config(page_title="MOKOOLI | Retail Intelligence", page_icon="◈", layout="wide")

REQUIRED = {"order_id", "order_date", "customer_id", "product_id", "quantity", "unit_price"}
CURRENCIES = ["EUR", "USD", "GBP", "IRR", "AED", "Other"]


def demo_data() -> pd.DataFrame:
    rng = np.random.default_rng(23)
    n = 1800
    dates = [date.today() - timedelta(days=int(x)) for x in rng.integers(0, 180, n)]
    return pd.DataFrame(
        {
            "order_id": [f"DEMO-{i:05d}" for i in range(n)],
            "order_date": dates,
            "customer_id": [f"C{int(x):04d}" for x in rng.integers(1, 420, n)],
            "product_id": [f"P{int(x):03d}" for x in rng.integers(1, 120, n)],
            "quantity": rng.integers(1, 5, n),
            "unit_price": np.round(rng.lognormal(3.2, 0.75, n), 2),
            "category": rng.choice(["Electronics", "Home", "Beauty", "Sports", "Fashion"], n),
            "country": rng.choice(["Germany", "France", "Netherlands", "Austria"], n),
        }
    )


def sample_csv() -> bytes:
    sample = pd.DataFrame(
        [
            ["ORD-1001", "2026-11-01", "CUS-01", "SKU-01", 2, 19.90, "Home", "DE"],
            ["ORD-1001", "2026-11-01", "CUS-01", "SKU-02", 1, 9.50, "Beauty", "DE"],
            ["ORD-1002", "2026-11-03", "CUS-02", "SKU-01", 1, 19.90, "Home", "FR"],
        ],
        columns=["order_id", "order_date", "customer_id", "product_id", "quantity", "unit_price", "category", "country"],
    )
    return sample.to_csv(index=False).encode("utf-8")


def validate_orders(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = frame.copy()
    missing = REQUIRED - set(df.columns)
    if missing:
        return df, [f"Missing required columns: {', '.join(sorted(missing))}"]
    if df.empty:
        return df, ["The uploaded file contains no data rows."]

    errors: list[str] = []
    for col in ("order_id", "customer_id", "product_id"):
        df[col] = df[col].astype("string").str.strip()
        if df[col].isna().any() or df[col].eq("").any():
            errors.append(f"Empty {col} values found.")

    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce", utc=True)
    for col in ("quantity", "unit_price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    if df["order_date"].isna().any():
        errors.append("Invalid or empty order_date values found.")
    if df[["quantity", "unit_price"]].isna().any().any():
        errors.append("Non-numeric or empty quantity/unit_price values found.")
    if not np.isfinite(df[["quantity", "unit_price"]].to_numpy(dtype=float)).all():
        errors.append("Infinite quantity or unit_price values found.")
    if (df["quantity"].dropna() <= 0).any():
        errors.append("quantity must be greater than zero.")
    if (df["unit_price"].dropna() < 0).any():
        errors.append("unit_price cannot be negative.")

    if errors:
        return df, errors

    df["revenue"] = df["quantity"] * df["unit_price"]
    if not np.isfinite(df["revenue"].to_numpy(dtype=float)).all():
        return df, ["Revenue calculation produced an invalid numeric value."]
    for col, default in (("category", "Uncategorized"), ("country", "Unknown")):
        if col not in df:
            df[col] = default
        else:
            df[col] = df[col].fillna(default).astype(str).str.strip().replace("", default)
    return df, []


st.markdown(
    """
    <style>
    .stApp {background:radial-gradient(ellipse at 85% 0%,#12313b 0%,#0b1420 38%,#080e18 100%);color:#e7f2f4}
    [data-testid="stMetric"] {background:linear-gradient(145deg,#142936,#101d2a);border:1px solid #244553;padding:18px;border-radius:14px}
    [data-testid="stMetricLabel"] {color:#9bb8c0}
    h1,h2,h3 {color:#eaf7f7}
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown("### ◈ MOKOOLI / INTELLIGENCE")
st.title("Retail Decision Workspace")
st.caption("Turn store data into clear commercial actions · Interactive single-user pilot")

with st.sidebar:
    st.markdown("## Workspace")
    mode = st.radio("Data source", ["Explore demo data", "Upload my CSV"])
    currency = st.selectbox("Currency label", CURRENCIES, index=0)
    if currency == "Other":
        currency = st.text_input("Enter currency code", value="CUR").strip().upper() or "CUR"
    st.divider()
    st.markdown("**Required CSV columns**")
    st.code("order_id, order_date, customer_id, product_id, quantity, unit_price")
    st.caption("Each row represents one order line. Repeated order_id values are expected for multi-item orders.")
    st.download_button(
        "Download sample CSV template",
        sample_csv(),
        file_name="mokooli_orders_template.csv",
        mime="text/csv",
        use_container_width=True,
    )

if mode == "Explore demo data":
    raw = demo_data()
    st.info("Demo workspace — all records are synthetic and do not represent a real retailer.")
else:
    uploaded = st.file_uploader("Upload order-line CSV", type=["csv"])
    if uploaded is None:
        st.write("Upload a CSV to begin. The file is processed in this session and is not saved by this pilot.")
        st.stop()
    try:
        raw = pd.read_csv(io.BytesIO(uploaded.getvalue()))
    except Exception as exc:
        st.error(f"Could not read CSV: {exc}")
        st.stop()

data, issues = validate_orders(raw)
if issues:
    st.error("Data validation failed. Fix these issues and upload again.")
    for issue in issues:
        st.write("• " + issue)
    st.dataframe(data.head(30), use_container_width=True)
    st.stop()

revenue = float(data["revenue"].sum())
orders = int(data["order_id"].nunique())
customers = int(data["customer_id"].nunique())
aov = revenue / orders if orders else 0.0
repeat_share = float((data.groupby("customer_id")["order_id"].nunique() > 1).mean()) if customers else 0.0
monthly = (
    data.assign(month=data["order_date"].dt.strftime("%Y-%m"))
    .groupby("month", as_index=False)
    .agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"), customers=("customer_id", "nunique"))
)
category = data.groupby("category", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
rfm = build_rfm(data)
segment_summary = rfm.groupby("segment", as_index=False).agg(customers=("customer_id", "count"), revenue=("monetary", "sum"))

st.markdown("#### Executive overview")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Sales (uploaded currency)", f"{currency} {revenue:,.2f}")
m2.metric("Orders", f"{orders:,}")
m3.metric("Average order value", f"{currency} {aov:,.2f}")
m4.metric("Unique customers", f"{customers:,}")

left, right = st.columns([1.5, 1])
with left:
    st.markdown("#### Revenue trajectory")
    fig = px.area(monthly, x="month", y="revenue", markers=True, template="plotly_dark")
    fig.update_traces(line_color="#40d6c5", fillcolor="rgba(64,214,197,.12)")
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis_title=None,
        yaxis_title=f"Revenue ({currency})",
    )
    st.plotly_chart(fig, use_container_width=True)
with right:
    st.markdown("#### Category contribution")
    fig = px.bar(category.head(8), x="revenue", y="category", orientation="h", template="plotly_dark")
    fig.update_traces(marker_color="#4b9ca5")
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        yaxis={"categoryorder": "total ascending"},
        xaxis_title=f"Revenue ({currency})",
        yaxis_title=None,
    )
    st.plotly_chart(fig, use_container_width=True)

st.markdown("#### Commercial signals")
signals = []
if repeat_share < 0.25:
    signals.append(
        (
            "MEDIUM",
            "Repeat-customer opportunity",
            f"Only {repeat_share:.1%} of customers have multiple distinct orders.",
            "Test a post-purchase follow-up and measure 30/60-day repeat purchase against a holdout.",
        )
    )
else:
    signals.append(
        (
            "LOW",
            "Repeat purchasing detected",
            f"{repeat_share:.1%} of customers have multiple distinct orders.",
            "Compare repeat rate by acquisition month and category to identify durable cohorts.",
        )
    )
if len(monthly) >= 2:
    previous, latest = float(monthly.iloc[-2]["revenue"]), float(monthly.iloc[-1]["revenue"])
    if previous > 0:
        change = (latest / previous - 1) * 100
        signals.append(
            (
                "HIGH" if change < -15 else "LOW",
                "Latest-month revenue movement",
                f"Latest month is {change:+.1f}% versus the previous month.",
                "Check order volume, basket size, stock availability, and whether the current month is incomplete.",
            )
        )
for priority, title, evidence, action in signals:
    with st.container(border=True):
        st.markdown(f"**{title}** · {priority}")
        st.write(evidence)
        st.caption("Suggested next step: " + action)

st.markdown("#### Evidence-based business action plan")
st.caption("These are descriptive signals calculated from the uploaded file, not industry benchmarks, causal findings, or supervised predictions.")
business_insights = build_uploaded_insights(data)
if business_insights:
    for item in business_insights:
        with st.container(border=True):
            st.markdown(f"**{item['title']}** · {item['priority'].upper()}")
            st.write(item["evidence"])
            st.caption("Suggested experiment: " + item["action"])
            st.caption("Measure: " + item["success_metric"])
    st.download_button(
        "Download business action plan",
        pd.DataFrame(business_insights).to_csv(index=False).encode("utf-8"),
        "mokooli_business_action_plan.csv",
        "text/csv",
    )
else:
    st.info("No business recommendations can be generated from this dataset yet.")

st.markdown("#### Customer intelligence · RFM")
st.caption("Behavior-based customer groups calculated from uploaded transactions. Recency is relative to the latest date in this file; this is not a supervised churn prediction.")
rfm_left, rfm_right = st.columns([1, 1])
with rfm_left:
    seg_fig = px.bar(segment_summary, x="customers", y="segment", orientation="h", template="plotly_dark")
    seg_fig.update_traces(marker_color="#40bfae")
    seg_fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(seg_fig, use_container_width=True)
with rfm_right:
    st.dataframe(segment_summary.sort_values("customers", ascending=False), use_container_width=True, hide_index=True)
rfm_export = rfm[["customer_id", "recency_days", "frequency", "monetary", "avg_order_value", "rfm_score", "segment"]]
st.download_button(
    "Download customer RFM report",
    rfm_export.to_csv(index=False).encode("utf-8"),
    "mokooli_customer_rfm.csv",
    "text/csv",
)

st.markdown("#### Data quality & detail")
st.success(
    f"Validated {len(data):,} order lines · {data['order_date'].min().date()} to "
    f"{data['order_date'].max().date()} · no validation errors"
)
with st.expander("Preview validated records"):
    st.dataframe(data.head(100), use_container_width=True)

report = monthly.copy()
report.insert(1, "currency", currency)
st.download_button(
    "Download monthly KPI report",
    report.to_csv(index=False).encode("utf-8"),
    "mokooli_monthly_kpis.csv",
    "text/csv",
)
st.caption(
    "Pilot limitations: no login, tenant separation, persistent storage, live integrations, or production ML scoring. "
    "Do not upload sensitive personal or payment-card data. Currency is a label only; no FX conversion is performed."
)
