"""Interactive executive dashboard for MOKOOLI Retail Intelligence.

Run with: streamlit run src/mokooli/dashboard_app.py
The app reads generated report artifacts and never triggers model training itself.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"

st.set_page_config(
    page_title="MOKOOLI | Retail Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.7rem; padding-bottom: 2rem;}
      [data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(24,39,61,.82), rgba(14,24,39,.72));
        border: 1px solid rgba(95,170,205,.18);
        padding: 16px 18px; border-radius: 14px;
      }
      [data-testid="stMetricLabel"] {color: #9db4c9;}
      h1, h2, h3 {letter-spacing: -.025em;}
      .subtle {color: #91a6bb; font-size: .92rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=60)
def load_csv(name: str) -> pd.DataFrame:
    path = REPORTS / name
    if not path.is_file():
        return pd.DataFrame()
    return pd.read_csv(path)


@st.cache_data(ttl=60)
def load_metrics() -> dict:
    path = REPORTS / "metrics.json"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def money(value: float) -> str:
    return f"€{value:,.0f}"


metrics = load_metrics()
monthly = load_csv("monthly_kpis.csv")
categories = load_csv("category_revenue.csv")
countries = load_csv("country_revenue.csv")
channels = load_csv("channel_mix.csv")
affinity = load_csv("category_affinity.csv")
profitability = load_csv("category_profitability.csv")
inventory_health = load_csv("inventory_health.csv")
reorder_recommendations = load_csv("reorder_recommendations.csv")
cohorts = load_csv("cohort_retention_matrix.csv")
segments = load_csv("segment_profiles.csv")
retention = load_csv("retention_opportunities_holdout.csv")
churn = load_csv("churn_holdout_scores.csv")
forecast = load_csv("forecast_holdout.csv")
anomalies = load_csv("anomaly_holdout_scores.csv")

st.title("MOKOOLI Retail Intelligence")
st.markdown(
    '<p class="subtle">Executive performance · Customer intelligence · Revenue planning · Risk signals</p>',
    unsafe_allow_html=True,
)

if not metrics or monthly.empty:
    st.warning(
        "No completed analytics run was found. Generate the data lake and reports first with "
        "`python -m mokooli.pipeline --customers 10000`, then refresh this page."
    )
    st.stop()

st.sidebar.title("Control center")
st.sidebar.caption("Report-backed analytics workspace")
st.sidebar.success("Latest report bundle loaded")
st.sidebar.caption(f"Pipeline runtime: {sum(metrics.get('runtime_seconds', {}).values()):,.1f}s")
source_info = metrics.get("data_source", {})
source_name = source_info.get("source", "unknown")
source_label = {
    "synthetic_benchmark": "Synthetic benchmark",
    "canonical_csv_import": "Canonical CSV import",
    "woocommerce": "WooCommerce store",
}.get(source_name, source_name.replace("_", " ").title())
st.sidebar.caption(f"Data source: {source_label}")
if source_info.get("store_host"):
    st.sidebar.caption(f"Store: {source_info['store_host']}")
st.sidebar.caption(f"Currency: {source_info.get('currency', 'Unspecified')}")

if "month" in monthly:
    monthly["month"] = pd.to_datetime(monthly["month"])
    min_date = monthly["month"].min().date()
    max_date = monthly["month"].max().date()
    date_range = st.sidebar.date_input(
        "Reporting period", value=(min_date, max_date), min_value=min_date, max_value=max_date
    )
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])
        filtered = monthly[monthly["month"].between(start, end)]
    else:
        filtered = monthly.copy()
else:
    filtered = monthly.copy()

revenue = float(filtered["revenue"].sum()) if not filtered.empty else 0.0
orders = int(filtered["orders"].sum()) if not filtered.empty else 0
active_customers = int(filtered["active_customers"].sum()) if not filtered.empty else 0
aov = revenue / orders if orders else 0.0
churn_metrics = metrics.get("churn", {}).get("metrics", {}).get("gradient_boosting", {})
forecast_metrics = metrics.get("forecast", {})
anomaly_metrics = metrics.get("anomaly", {})

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Net sales", money(revenue), help="Order value excluding fully returned and cancelled orders")
m2.metric("Completed orders", f"{orders:,}")
m3.metric("Average order value", money(aov))
m4.metric("Active customer-months", f"{active_customers:,}")
eligible_orders = orders + int(filtered["returned_orders"].sum()) if "returned_orders" in filtered else orders
returned_orders = int(filtered["returned_orders"].sum()) if "returned_orders" in filtered else 0
return_rate = returned_orders / eligible_orders if eligible_orders else 0.0
m5.metric("Return rate", f"{return_rate:.1%}")

st.caption(
    "Active customer-months is the sum of monthly active customers, not a deduplicated unique-customer count."
)

left, right = st.columns([1.65, 1])
with left:
    st.subheader("Net sales performance")
    if not filtered.empty:
        fig = px.area(
            filtered, x="month", y="revenue", markers=True,
            labels={"month": "Month", "revenue": "Net sales (€)"},
        )
        fig.update_traces(line_color="#25b8c6", fillcolor="rgba(37,184,198,.15)")
        fig.update_layout(height=340, margin=dict(l=8, r=8, t=20, b=8), template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No revenue rows in this reporting period.")

with right:
    st.subheader("Channel mix")
    if not channels.empty:
        fig = px.pie(channels, names="channel", values="orders", hole=.62)
        fig.update_layout(height=340, margin=dict(l=8, r=8, t=20, b=8), template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Channel mix is not available.")

st.divider()
st.subheader("Product and market performance")
c1, c2 = st.columns(2)
with c1:
    st.markdown("**Net sales by category**")
    if not categories.empty:
        fig = px.bar(
            categories.head(12).sort_values("revenue"),
            x="revenue", y="category", orientation="h",
            labels={"revenue": "Net sales (€)", "category": "Category"},
        )
        fig.update_traces(marker_color="#6d7df2")
        fig.update_layout(height=380, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
        st.plotly_chart(fig, use_container_width=True)
with c2:
    st.markdown("**Net sales per customer by country**")
    if not countries.empty:
        fig = px.bar(
            countries.head(12).sort_values("revenue_per_customer"),
            x="revenue_per_customer", y="country", orientation="h",
            labels={"revenue_per_customer": "Revenue per customer (€)", "country": "Country"},
        )
        fig.update_traces(marker_color="#21a68a")
        fig.update_layout(height=380, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
        st.plotly_chart(fig, use_container_width=True)

st.divider()
st.subheader("Profitability · Inventory control")
profit = metrics.get("profitability", {})
inv = profit.get("inventory", {})
costed_net_sales = float(filtered["costed_revenue"].fillna(0).sum()) if "costed_revenue" in filtered else 0.0
cogs = float(filtered["cogs"].fillna(0).sum()) if "cogs" in filtered else 0.0
gross_profit = float(filtered["gross_profit"].fillna(0).sum()) if "gross_profit" in filtered else 0.0
cost_coverage_pct = 100 * costed_net_sales / revenue if revenue else 0.0
margin = 100 * gross_profit / costed_net_sales if costed_net_sales else None
p1, p2, p3, p4, p5 = st.columns(5)
p1.metric("Costed net sales", money(costed_net_sales),
          help="Sales lines with known unit cost in the selected reporting period")
p2.metric("Cost of goods sold", money(cogs))
p3.metric("Gross profit", money(gross_profit))
p4.metric("Gross margin", f"{margin:.1f}%" if margin is not None else "N/A")
p5.metric("Cost coverage", f"{cost_coverage_pct:.1f}%")

if cost_coverage_pct < 95:
    st.warning("Product cost data is incomplete. Gross margin is calculated only on sales lines with known unit cost; do not treat it as the store-wide margin.")

p1, p2, p3, p4 = st.columns(4)
p1.metric("SKUs tracked", f"{inv.get('tracked_skus', 0):,} / {inv.get('total_skus', 0):,}")
p2.metric("Out of stock", f"{inv.get('out_of_stock_skus', 0):,}")
p3.metric("Below reorder point", f"{inv.get('low_stock_skus', 0):,}")
p4.metric("Inventory data coverage", f"{inv.get('inventory_data_coverage_pct', 0):.1f}%")

if not profitability.empty:
    pc1, pc2 = st.columns([1.25, 1])
    with pc1:
        st.markdown("**Gross profit by category**")
        plot_data = profitability.dropna(subset=["gross_profit"]).head(12).sort_values("gross_profit")
        if not plot_data.empty:
            fig = px.bar(plot_data, x="gross_profit", y="category", orientation="h",
                         labels={"gross_profit": "Gross profit (€)", "category": "Category"})
            fig.update_layout(height=370, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
            st.plotly_chart(fig, use_container_width=True)
    with pc2:
        st.markdown("**Category margin and cost coverage**")
        st.dataframe(
            profitability[["category", "costed_net_sales", "gross_profit", "gross_margin_pct",
                           "costed_lines", "total_lines"]].head(15),
            use_container_width=True, hide_index=True,
        )
else:
    st.info("Product unit cost has not been supplied. Import unit_cost to enable gross-margin analytics.")

if not reorder_recommendations.empty:
    st.markdown("**Replenishment worklist**")
    st.dataframe(reorder_recommendations.head(30), use_container_width=True, hide_index=True)
    st.caption("Suggested quantity is a transparent starter policy (two reorder-point quantities minus current stock), not a demand forecast or purchase order.")
elif inv.get("inventory_data_coverage_pct", 0) == 0:
    st.info("Stock-on-hand and reorder-point data are not available. Import both fields to enable replenishment recommendations.")
else:
    st.success("No tracked SKUs are currently at or below their reorder point.")

st.divider()
st.subheader("Customer lifecycle · Cohort retention")
if not cohorts.empty:
    cohort_label = cohorts.columns[0]
    period_cols = [column for column in cohorts.columns if column != cohort_label]
    cohort_long = cohorts.melt(
        id_vars=[cohort_label], value_vars=period_cols,
        var_name="Months since first order", value_name="Retention",
    )
    cohort_long["Retention"] = pd.to_numeric(cohort_long["Retention"], errors="coerce")
    cohort_long = cohort_long.dropna(subset=["Retention"])
    fig = px.density_heatmap(
        cohort_long, x="Months since first order", y=cohort_label, z="Retention",
        histfunc="avg", color_continuous_scale="Teal",
        labels={cohort_label: "Acquisition cohort", "Retention": "Retention rate"},
    )
    fig.update_layout(height=430, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Retention is the share of each acquisition cohort that placed another order in each subsequent month.")
else:
    st.info("Cohort retention matrix is not available.")

st.divider()
st.subheader("Basket intelligence · Cross-sell opportunities")
if not affinity.empty:
    affinity_view = affinity.head(15).copy()
    affinity_view["pair"] = affinity_view["category_a"] + " → " + affinity_view["category_b"]
    fig = px.bar(
        affinity_view.sort_values("lift"),
        x="lift", y="pair", orientation="h",
        hover_data=["pair_orders", "support", "confidence_a_to_b", "confidence_b_to_a"],
        labels={"lift": "Association lift", "pair": "Category pair"},
    )
    fig.add_vline(x=1, line_dash="dash", line_color="#e2a84b")
    fig.update_traces(marker_color="#24b8c6")
    fig.update_layout(height=430, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(
        affinity[["category_a", "category_b", "pair_orders", "support",
                  "confidence_a_to_b", "confidence_b_to_a", "lift"]].head(20),
        use_container_width=True, hide_index=True,
    )
    st.caption(
        "Lift above 1 indicates the pair appears together more often than expected under independence. "
        "This is an association signal, not proof that a bundle or recommendation will cause incremental sales."
    )
else:
    st.info("No category pairs passed the minimum transaction-support threshold.")

st.divider()
st.subheader("Customer intelligence")
c1, c2, c3 = st.columns(3)
c1.metric("Churn ROC-AUC", f"{churn_metrics.get('test_roc_auc', 0):.3f}")
c2.metric("Top-decile lift", f"{metrics.get('churn', {}).get('top_decile_lift', 0):.2f}×")
c3.metric("Customers scored", f"{metrics.get('churn', {}).get('n_customers', 0):,}")

s1, s2 = st.columns([1, 1.4])
with s1:
    st.markdown("**Customer segment profile**")
    if not segments.empty:
        seg_col = segments.columns[0]
        size_col = "size"
        if size_col in segments:
            fig = px.pie(segments, names=seg_col, values=size_col, hole=.55)
            fig.update_layout(height=330, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
            st.plotly_chart(fig, use_container_width=True)
with s2:
    st.markdown("**Retention opportunity worklist**")
    if not retention.empty:
        cols = [
            col for col in ["priority_rank", "customer_id", "segment", "risk_band", "value_band",
                            "churn_score", "score_weighted_revenue_90d", "recommended_action", "segment_playbook"]
            if col in retention.columns
        ]
        st.dataframe(retention[cols].head(15), use_container_width=True, hide_index=True)
        st.download_button(
            "Download retention worklist",
            retention.to_csv(index=False).encode("utf-8"),
            "retention_opportunities_holdout.csv",
            "text/csv",
        )
    else:
        st.info("Retention worklist is not available.")

st.divider()
st.subheader("Sales planning and risk signals")
f1, f2 = st.columns(2)
with f1:
    st.markdown("**7-day lead revenue forecast · chronological holdout**")
    if not forecast.empty:
        forecast["date"] = pd.to_datetime(forecast["date"])
        fig = go.Figure()
        fig.add_scatter(x=forecast["date"], y=forecast["actual_revenue"], name="Actual", line=dict(color="#d4dce8"))
        fig.add_scatter(x=forecast["date"], y=forecast["forecast_revenue"], name="Model forecast", line=dict(color="#26b7c5"))
        fig.add_scatter(x=forecast["date"], y=forecast["seasonal_naive_revenue"], name="Seasonal naive", line=dict(dash="dot"))
        fig.update_layout(height=340, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            f"Model WAPE: {forecast_metrics.get('model_wape', 0):.1%} · "
            f"Seasonal naive WAPE: {forecast_metrics.get('naive_wape', 0):.1%} · "
            f"MAPE evaluated on {forecast_metrics.get('mape_scope', 'positive-sales days')}"
        )
with f2:
    st.markdown("**Suspicious-order scoring · unseen time window**")
    if not anomalies.empty and "anomaly_score" in anomalies:
        fig = px.histogram(anomalies, x="anomaly_score", color="label", nbins=45,
                           labels={"label": "Injected anomaly label", "anomaly_score": "Anomaly score"})
        fig.update_layout(height=340, template="plotly_dark", margin=dict(l=8, r=8, t=12, b=8))
        st.plotly_chart(fig, use_container_width=True)
        precision = anomaly_metrics.get("precision_at_k")
        st.caption(
            f"Orders scored: {anomaly_metrics.get('n_orders_scored', 0):,} · "
            + (f"Precision@k: {precision:.1%}" if precision is not None else "No injected anomalies in holdout")
        )

with st.expander("Model evaluation and data-quality details"):
    st.json({
        "data_quality": metrics.get("etl", {}).get("data_quality", {}),
        "churn": churn_metrics,
        "forecast": forecast_metrics,
        "anomaly": anomaly_metrics,
        "retention_interpretation": metrics.get("retention", {}).get("interpretation"),
    })

st.caption(
    "Research and business decision-support prototype. Synthetic data only; model scores are not "
    "guaranteed probabilities, fraud findings, or causal campaign-uplift estimates."
)
