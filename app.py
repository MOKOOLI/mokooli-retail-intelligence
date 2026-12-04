"""MOKOOLI Retail Intelligence pilot UI. Run: streamlit run app.py

Single-user pilot only. Do not upload sensitive production data: authentication,
tenant isolation, managed storage, and deletion controls are not implemented.
"""
from __future__ import annotations
import io
from datetime import date, timedelta
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="MOKOOLI | Retail Intelligence", page_icon="◈", layout="wide")
REQUIRED = {"order_id", "order_date", "customer_id", "product_id", "quantity", "unit_price"}

def demo_data():
    rng = np.random.default_rng(23)
    n = 1800
    dates = [date.today() - timedelta(days=int(x)) for x in rng.integers(0, 180, n)]
    return pd.DataFrame({
        "order_id": [f"DEMO-{i:05d}" for i in range(n)],
        "order_date": dates,
        "customer_id": [f"C{int(x):04d}" for x in rng.integers(1, 420, n)],
        "product_id": [f"P{int(x):03d}" for x in rng.integers(1, 120, n)],
        "quantity": rng.integers(1, 5, n),
        "unit_price": np.round(rng.lognormal(3.2, .75, n), 2),
        "category": rng.choice(["Electronics", "Home", "Beauty", "Sports", "Fashion"], n),
        "country": rng.choice(["Germany", "France", "Netherlands", "Austria"], n),
    })

def validate_orders(frame):
    df = frame.copy()
    missing = REQUIRED - set(df.columns)
    if missing:
        return df, [f"Missing required columns: {', '.join(sorted(missing))}"]
    errors = []
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce", utc=True)
    for col in ("quantity", "unit_price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if df["order_id"].isna().any(): errors.append("Empty order_id values found.")
    if df["customer_id"].isna().any(): errors.append("Empty customer_id values found.")
    if df["order_date"].isna().any(): errors.append("Invalid order_date values found.")
    if df[["quantity", "unit_price"]].isna().any().any(): errors.append("Non-numeric quantity or unit_price values found.")
    if (df["quantity"].dropna() <= 0).any(): errors.append("quantity must be greater than zero.")
    if (df["unit_price"].dropna() < 0).any(): errors.append("unit_price cannot be negative.")
    if df["order_id"].duplicated().any(): errors.append("Duplicate order_id values found; use one row per order line with unique line IDs or aggregate orders.")
    if errors: return df, errors
    df["revenue"] = df["quantity"] * df["unit_price"]
    for col, default in (("category", "Uncategorized"), ("country", "Unknown")):
        if col not in df: df[col] = default
    return df, []

st.markdown("""
<style>
.stApp {background:radial-gradient(ellipse at 85% 0%,#12313b 0%,#0b1420 38%,#080e18 100%);color:#e7f2f4}
[data-testid="stMetric"] {background:linear-gradient(145deg,#142936,#101d2a);border:1px solid #244553;padding:18px;border-radius:14px}
[data-testid="stMetricLabel"] {color:#9bb8c0}
h1,h2,h3 {color:#eaf7f7}
</style>
""", unsafe_allow_html=True)

st.markdown("### ◈ MOKOOLI / INTELLIGENCE")
st.title("Retail Decision Workspace")
st.caption("Turn store data into clear commercial actions · Private pilot · EUR-ready")
with st.sidebar:
    st.markdown("## Workspace")
    mode = st.radio("Data source", ["Explore demo data", "Upload my CSV"])
    st.divider()
    st.markdown("Required CSV columns")
    st.code("order_id, order_date, customer_id, product_id, quantity, unit_price")
    st.caption("Optional columns: category, country. Use one unique order-line ID per row.")

if mode == "Explore demo data":
    raw = demo_data()
    st.info("Demo workspace — all records are synthetic and do not represent a real retailer.")
else:
    uploaded = st.file_uploader("Upload order-line CSV", type=["csv"])
    if uploaded is None:
        st.write("Upload a CSV to begin. This pilot processes the file in the current session.")
        st.stop()
    try:
        raw = pd.read_csv(io.BytesIO(uploaded.getvalue()))
    except Exception as exc:
        st.error(f"Could not read CSV: {exc}")
        st.stop()

data, issues = validate_orders(raw)
if issues:
    st.error("Data validation failed. Fix these issues and upload again.")
    for issue in issues: st.write("• " + issue)
    st.dataframe(data.head(20), use_container_width=True)
    st.stop()

revenue = float(data["revenue"].sum())
orders = int(data["order_id"].nunique())
customers = int(data["customer_id"].nunique())
aov = revenue / orders if orders else 0
repeat_share = float((data.groupby("customer_id")["order_id"].nunique() > 1).mean()) if customers else 0
monthly = data.assign(month=data["order_date"].dt.to_period("M").astype(str)).groupby("month", as_index=False).agg(
    revenue=("revenue", "sum"), orders=("order_id", "nunique"), customers=("customer_id", "nunique"))
category = data.groupby("category", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)

st.markdown("#### Executive overview")
m1,m2,m3,m4 = st.columns(4)
m1.metric("Net sales", f"€{revenue:,.0f}")
m2.metric("Orders", f"{orders:,}")
m3.metric("Average order value", f"€{aov:,.2f}")
m4.metric("Unique customers", f"{customers:,}")
left,right = st.columns([1.5,1])
with left:
    st.markdown("#### Revenue trajectory")
    fig = px.area(monthly, x="month", y="revenue", markers=True, template="plotly_dark")
    fig.update_traces(line_color="#40d6c5", fillcolor="rgba(64,214,197,.12)")
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", xaxis_title=None, yaxis_title="Revenue (€)")
    st.plotly_chart(fig, use_container_width=True)
with right:
    st.markdown("#### Category contribution")
    fig = px.bar(category.head(8), x="revenue", y="category", orientation="h", template="plotly_dark")
    fig.update_traces(marker_color="#4b9ca5")
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", yaxis={"categoryorder":"total ascending"}, xaxis_title="Revenue (€)", yaxis_title=None)
    st.plotly_chart(fig, use_container_width=True)

st.markdown("#### Commercial signals")
signals = []
if repeat_share < .25:
    signals.append(("MEDIUM","Repeat-customer opportunity",f"Only {repeat_share:.1%} of customers have multiple distinct orders.","Test a post-purchase follow-up and measure 30/60-day repeat purchase against a holdout."))
else:
    signals.append(("LOW","Repeat purchasing detected",f"{repeat_share:.1%} of customers have multiple distinct orders.","Compare repeat rate by acquisition month and category to identify durable cohorts."))
if len(monthly) >= 2:
    prev,latest = float(monthly.iloc[-2]["revenue"]),float(monthly.iloc[-1]["revenue"])
    if prev > 0:
        change = (latest/prev-1)*100
        signals.append(("HIGH" if change < -15 else "LOW","Latest-month revenue movement",f"Latest month is {change:+.1f}% versus the previous month.","Check order volume, basket size, stock availability, and whether the current month is incomplete."))
for priority,title,evidence,action in signals:
    with st.container(border=True):
        st.markdown(f"**{title}** · {priority}")
        st.write(evidence)
        st.caption("Suggested next step: " + action)

st.markdown("#### Data quality & detail")
st.success(f"Validated {len(data):,} order lines · {data['order_date'].min().date()} to {data['order_date'].max().date()} · no validation errors")
with st.expander("Preview validated records"):
    st.dataframe(data.head(100), use_container_width=True)
st.download_button("Download monthly KPI report",monthly.to_csv(index=False).encode("utf-8"),"mokooli_monthly_kpis.csv","text/csv")
st.caption("Pilot limitations: no login, tenant separation, persistent storage, live integrations, or production ML scoring. Do not upload sensitive personal or payment-card data.")
