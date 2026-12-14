"""MOKOOLI Retail Intelligence — premium commercial decision workspace.

Run with: streamlit run app.py

This remains a single-user pilot. Optional Google OIDC sign-in can verify identity,
but tenant isolation, persistent workspace storage and live integrations are
not enabled in this interface.
"""
from __future__ import annotations

import html
import io
from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from mokooli.uploaded_analytics import build_cohort_retention, build_rfm
from mokooli.customer_actions import build_customer_action_plan
from mokooli.profitability import build_profitability
from mokooli.inventory_intelligence import build_inventory_intelligence
from mokooli.uploaded_insights import build_uploaded_insights
from mokooli.filters import filter_order_lines
from mokooli.database_health import check_database_health
from mokooli.workspace_overview import build_role_matrix, workspace_capability_status
from mokooli.oidc_session import (
    OIDCConfigurationError,
    load_oidc_config,
    principal_from_streamlit_user,
)

st.set_page_config(
    page_title="MOKOOLI | Retail Intelligence",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Streamlit's built-in OIDC client validates the protocol. This adapter only
# consumes its server-side authenticated user claims.
try:
    oidc_config = load_oidc_config(st.secrets)
except OIDCConfigurationError as exc:
    st.error("Google sign-in is configured incorrectly. Access is blocked until the Google OIDC secrets are fixed.")
    st.caption(str(exc))
    st.stop()

if oidc_config is None:
    st.error("Google sign-in is not configured. This workspace is private; access is blocked until the Google OAuth secrets are installed.")
    st.stop()

authenticated_principal = None
if oidc_config is not None:
    if not st.user.is_logged_in:
        st.markdown(
            '<div class="hero"><div class="eyebrow">SECURE WORKSPACE ACCESS</div>'
            '<div class="hero-title">Sign in to MOKOOLI Retail Intelligence.</div>'
            '<div class="hero-copy">Secure authentication powered by Google.</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Continue with Google", type="primary"):
            st.login()
        st.stop()
    try:
        authenticated_principal = principal_from_streamlit_user(st.user, oidc_config)
    except OIDCConfigurationError:
        st.error("Your Google identity session could not be verified. Please sign out and try again.")
        if st.button("Sign out"):
            st.logout()
        st.stop()

@st.cache_data(ttl=30, show_spinner=False)
def cached_database_health():
    """Cache the non-sensitive PostgreSQL connectivity check briefly."""
    return check_database_health()

REQUIRED = {"order_id", "order_date", "customer_id", "product_id", "quantity", "unit_price"}
CURRENCIES = ["EUR", "USD", "GBP", "IRR", "AED", "Other"]
PLOTLY_TEMPLATE = "plotly_dark"


def demo_data() -> pd.DataFrame:
    """Generate clearly labelled, deterministic synthetic retail transactions."""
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
            "unit_cost": np.round(rng.lognormal(2.7, 0.65, n), 2),
            "category": rng.choice(["Electronics", "Home", "Beauty", "Sports", "Fashion"], n),
            "country": rng.choice(["Germany", "France", "Netherlands", "Austria"], n),
        }
    )


def sample_csv() -> bytes:
    sample = pd.DataFrame(
        [
            ["ORD-1001", "2026-11-01", "CUS-01", "SKU-01", 2, 19.90, 11.00, "Home", "DE"],
            ["ORD-1001", "2026-11-01", "CUS-01", "SKU-02", 1, 9.50, 4.50, "Beauty", "DE"],
            ["ORD-1002", "2026-11-03", "CUS-02", "SKU-01", 1, 19.90, 11.00, "Home", "FR"],
        ],
        columns=[
            "order_id", "order_date", "customer_id", "product_id",
            "quantity", "unit_price", "unit_cost", "category", "country",
        ],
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
    if "unit_cost" in df.columns:
        df["unit_cost"] = pd.to_numeric(df["unit_cost"], errors="coerce")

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
    if "unit_cost" in df.columns and df["unit_cost"].isna().any():
        errors.append("unit_cost contains non-numeric or empty values; remove the column or provide valid costs.")
    if "unit_cost" in df.columns and not np.isfinite(df["unit_cost"].dropna().to_numpy(dtype=float)).all():
        errors.append("unit_cost must contain finite values.")
    if "unit_cost" in df.columns and (df["unit_cost"].dropna() < 0).any():
        errors.append("unit_cost cannot be negative.")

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


def style_chart(fig: go.Figure, *, height: int = 330) -> go.Figure:
    fig.update_layout(
        template=PLOTLY_TEMPLATE,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, Segoe UI, sans-serif", "color": "#c5d5df", "size": 12},
        margin={"l": 8, "r": 8, "t": 18, "b": 8},
        height=height,
        legend={"bgcolor": "rgba(0,0,0,0)", "orientation": "h", "y": 1.12},
        hoverlabel={"bgcolor": "#142433", "bordercolor": "#2b5961", "font": {"color": "#e9f4f6"}},
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="rgba(130,160,175,.15)")
    fig.update_yaxes(gridcolor="rgba(130,160,175,.12)", zeroline=False)
    return fig


def money(value: float, currency: str) -> str:
    return f"{currency} {value:,.2f}"


def section_heading(title: str, subtitle: str | None = None) -> None:
    st.markdown(f'<div class="section-title">{html.escape(title)}</div>', unsafe_allow_html=True)
    if subtitle:
        st.markdown(f'<div class="section-subtitle">{html.escape(subtitle)}</div>', unsafe_allow_html=True)


st.markdown(
    """
    <style>
    :root { color-scheme: dark; }
    .stApp {
      background:
        radial-gradient(ellipse at 82% -8%, rgba(23,105,111,.23), transparent 34%),
        radial-gradient(ellipse at 4% 18%, rgba(27,65,91,.18), transparent 30%),
        #080f18;
      color: #e7f0f4;
    }
    [data-testid="stHeader"] { background: rgba(8,15,24,.78); }
    [data-testid="stSidebar"] {
      background: linear-gradient(180deg,#0d1925 0%,#0a131e 100%);
      border-right: 1px solid rgba(89,132,151,.17);
    }
    [data-testid="stSidebar"] > div { padding-top: 1.4rem; }
    [data-testid="stMetric"] {
      background: linear-gradient(145deg,rgba(22,43,57,.96),rgba(14,29,41,.96));
      border: 1px solid rgba(69,119,135,.28);
      border-radius: 15px;
      padding: 17px 18px;
      min-height: 116px;
      box-shadow: 0 8px 26px rgba(0,0,0,.12);
    }
    [data-testid="stMetricLabel"] { color:#91aab8; font-size:.78rem; }
    [data-testid="stMetricValue"] { color:#f0f7f8; font-size:1.55rem; }
    [data-testid="stMetricDelta"] { font-size:.76rem; }
    h1,h2,h3 { color:#eef6f7 !important; letter-spacing:-.025em; }
    h1 { font-weight:700 !important; }
    .brand-mark {
      display:flex; align-items:center; gap:11px; padding:4px 2px 18px;
      border-bottom:1px solid rgba(108,150,164,.18); margin-bottom:18px;
    }
    .brand-symbol {
      width:39px;height:39px;border-radius:12px;display:grid;place-items:center;
      color:#77f0df;font-size:23px;font-weight:700;
      background:linear-gradient(145deg,#173e49,#102532);
      border:1px solid rgba(95,220,204,.35);
      box-shadow:0 0 24px rgba(53,195,180,.12);
    }
    .brand-name {font-size:15px;font-weight:750;letter-spacing:.13em;color:#eaf5f6}
    .brand-caption {font-size:9px;letter-spacing:.2em;color:#7f9ba9;margin-top:3px}
    .eyebrow {color:#67d8ca;font-size:10px;font-weight:750;letter-spacing:.19em;text-transform:uppercase}
    .hero {
      background:linear-gradient(112deg,rgba(18,43,57,.95),rgba(14,32,45,.85) 58%,rgba(17,58,61,.72));
      border:1px solid rgba(91,160,164,.28); border-radius:20px;
      padding:25px 28px; margin:4px 0 23px;
      box-shadow:0 16px 48px rgba(0,0,0,.17);
      position:relative; overflow:hidden;
    }
    .hero:after {
      content:""; position:absolute; width:250px;height:250px;right:-70px;top:-135px;
      border:1px solid rgba(94,224,205,.17);border-radius:50%;
      box-shadow:0 0 0 25px rgba(94,224,205,.025),0 0 0 52px rgba(94,224,205,.02);
    }
    .hero-title {font-size:27px;font-weight:750;letter-spacing:-.04em;color:#f0f8f8;margin:8px 0 5px}
    .hero-copy {font-size:13px;color:#a6bdc7;max-width:680px;line-height:1.6}
    .hero-meta {font-size:10px;color:#7d9ca8;letter-spacing:.08em;margin-top:15px}
    .section-title {font-size:16px;font-weight:700;color:#e8f2f4;margin:8px 0 3px;letter-spacing:-.015em}
    .section-subtitle {font-size:11px;color:#819ba9;margin-bottom:12px;line-height:1.5}
    .panel {
      background:linear-gradient(145deg,rgba(17,34,47,.88),rgba(13,26,38,.88));
      border:1px solid rgba(76,119,137,.24);border-radius:16px;padding:17px 18px;
    }
    .signal {
      background:linear-gradient(110deg,rgba(18,39,52,.9),rgba(15,29,41,.86));
      border:1px solid rgba(77,130,143,.25);border-radius:14px;padding:15px 17px;margin:9px 0;
    }
    .signal-title {font-weight:700;color:#e6f2f4;font-size:13px}
    .signal-copy {font-size:12px;color:#a6bac4;line-height:1.55;margin-top:7px}
    .signal-action {font-size:11px;color:#6ed8c9;margin-top:8px}
    .priority {
      font-size:9px;letter-spacing:.1em;text-transform:uppercase;font-weight:800;
      border:1px solid rgba(110,216,201,.24);color:#72ddcd;background:rgba(50,150,140,.1);
      padding:4px 7px;border-radius:99px;margin-left:7px;
    }
    .footer-note {color:#718b99;font-size:10px;line-height:1.6;border-top:1px solid rgba(90,130,145,.16);padding-top:13px;margin-top:24px}
    div[data-baseweb="tab-list"] {gap:8px;border-bottom:1px solid rgba(92,132,148,.2)}
    button[data-baseweb="tab"] {color:#91aab8;padding:10px 15px}
    button[data-baseweb="tab"][aria-selected="true"] {color:#72dfd0;border-bottom-color:#55cbbb}
    .stButton>button,.stDownloadButton>button {
      border-radius:10px;border:1px solid rgba(87,170,164,.36);
      background:linear-gradient(135deg,#17424a,#163440);color:#eaf8f6;
      font-weight:650;transition:all .18s ease;
    }
    .stButton>button:hover,.stDownloadButton>button:hover {border-color:#69dcca;color:white}
    [data-testid="stFileUploader"] {border:1px dashed rgba(102,165,171,.38);border-radius:13px;background:rgba(15,34,46,.45)}
    [data-testid="stDataFrame"] {border:1px solid rgba(75,117,135,.22);border-radius:12px;overflow:hidden}
    .block-container {padding-top:1.8rem;padding-bottom:2.5rem;max-width:1600px}
    @media(max-width:768px) {
      .hero {padding:19px 18px}.hero-title{font-size:22px}
      [data-testid="stMetric"]{padding:13px;min-height:100px}
      [data-testid="stMetricValue"]{font-size:1.18rem}
      .block-container{padding-left:1rem;padding-right:1rem}
    }
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown(
        """
        <div class="brand-mark">
          <div class="brand-symbol">◈</div>
          <div><div class="brand-name">MOKOOLI</div><div class="brand-caption">RETAIL INTELLIGENCE</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="eyebrow">WORKSPACE</div>', unsafe_allow_html=True)
    if oidc_config is not None:
        st.caption(f"Signed in · {authenticated_principal.display_name or authenticated_principal.email or authenticated_principal.subject}")
        if st.button("Sign out", use_container_width=True):
            st.logout()
        st.info("Identity verified. Tenant membership and persistent workspace storage are not yet enabled; only synthetic demo data is available.")
        source_mode = "Demo environment"

    currency_choice = st.selectbox("Reporting currency", CURRENCIES, index=0)
    currency = (
        st.text_input("Currency code", value="CUR").strip().upper() or "CUR"
        if currency_choice == "Other"
        else currency_choice
    )
    st.divider()
    st.markdown("**Data import**")
    st.caption("Upload order-line data in CSV format. Your file is processed in this session only.")
    st.download_button(
        "↓  Download CSV template",
        sample_csv(),
        file_name="mokooli_orders_template.csv",
        mime="text/csv",
        use_container_width=True,
    )
    st.divider()
    st.markdown('<div class="eyebrow">DATA CONTRACT</div>', unsafe_allow_html=True)
    st.caption("Required fields")
    st.code("order_id · order_date\ncustomer_id · product_id\nquantity · unit_price", language=None)
    st.caption("One row per order line. Repeated order IDs are expected. Optional: unit_cost for gross-profit analysis.")
    st.markdown(
        f'<div class="footer-note">{"PILOT BUILD · SINGLE-USER MODE<br/>No login, tenant separation or persistent storage is enabled." if oidc_config is None else "OIDC IDENTITY VERIFIED<br/>Workspace membership and tenant data access are not yet enabled."}</div>',
        unsafe_allow_html=True,
    )

if source_mode == "Demo environment":
    raw = demo_data()
    st.info("DEMO DATASET · Synthetic transactions generated for product evaluation. No real retailer data is shown.")
else:
    uploaded = st.file_uploader("Import order-line data", type=["csv"], help="CSV file with the required data contract.")
    if uploaded is None:
        st.markdown(
            '<div class="hero"><div class="eyebrow">GET STARTED</div><div class="hero-title">Bring your retail data into focus.</div>'
            '<div class="hero-copy">Upload a transaction-level CSV to explore sales performance, customer behavior and evidence-based commercial opportunities.</div></div>',
            unsafe_allow_html=True,
        )
        st.stop()
    try:
        raw = pd.read_csv(io.BytesIO(uploaded.getvalue()))
    except Exception as exc:
        st.error(f"Could not read CSV: {exc}")
        st.stop()

data, issues = validate_orders(raw)
if issues:
    st.error("Data validation needs attention before analysis can continue.")
    for issue in issues:
        st.write("• " + issue)
    st.dataframe(data.head(30), use_container_width=True)
    st.stop()

min_day, max_day = data["order_date"].min().date(), data["order_date"].max().date()
with st.sidebar:
    st.divider()
    st.markdown("**Analysis period**")
    date_range = st.date_input(
        "Transaction dates",
        value=(min_day, max_day),
        min_value=min_day,
        max_value=max_day,
        label_visibility="collapsed",
    )
    category_options = sorted(data["category"].dropna().astype(str).unique().tolist())
    country_options = sorted(data["country"].dropna().astype(str).unique().tolist())
    selected_categories = st.multiselect("Categories", category_options, default=category_options)
    selected_countries = st.multiselect("Countries", country_options, default=country_options)
if isinstance(date_range, tuple) and len(date_range) == 2:
    start_day, end_day = date_range
elif isinstance(date_range, date):
    start_day = end_day = date_range
else:
    start_day, end_day = min_day, max_day

filtered = filter_order_lines(
    data,
    start_day,
    end_day,
    categories=selected_categories,
    countries=selected_countries,
)
if filtered.empty:
    st.warning("No transactions are available in the selected date range. Adjust the analysis period.")
    st.stop()

revenue = float(filtered["revenue"].sum())
orders = int(filtered["order_id"].nunique())
customers = int(filtered["customer_id"].nunique())
aov = revenue / orders if orders else 0.0
repeat_share = (
    float((filtered.groupby("customer_id")["order_id"].nunique() > 1).mean())
    if customers else 0.0
)
monthly = (
    filtered.assign(month=filtered["order_date"].dt.strftime("%Y-%m"))
    .groupby("month", as_index=False)
    .agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"), customers=("customer_id", "nunique"))
)
category = (
    filtered.groupby("category", as_index=False)["revenue"]
    .sum().sort_values("revenue", ascending=False)
)
rfm = build_rfm(filtered)
segment_summary = rfm.groupby("segment", as_index=False).agg(
    customers=("customer_id", "count"), revenue=("monetary", "sum")
).sort_values("customers", ascending=False)

previous_month = monthly.iloc[-2] if len(monthly) >= 2 else None
revenue_delta = None
if previous_month is not None and float(previous_month["revenue"]) > 0:
    revenue_delta = (float(monthly.iloc[-1]["revenue"]) / float(previous_month["revenue"]) - 1) * 100

st.markdown(
    f"""
    <div class="hero">
      <div class="eyebrow">RETAIL PERFORMANCE · DECISION INTELLIGENCE</div>
      <div class="hero-title">Your business, in sharper focus.</div>
      <div class="hero-copy">A unified view of commercial performance, customer behavior and practical opportunities.
      Move from fragmented transaction data to decisions your team can act on.</div>
      <div class="hero-meta">ANALYSIS WINDOW &nbsp; {start_day:%d %b %Y} — {end_day:%d %b %Y}
      &nbsp; · &nbsp; {len(filtered):,} ORDER LINES &nbsp; · &nbsp; {currency}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

overview_tab, insights_tab, customers_tab, inventory_tab, data_tab, workspace_tab = st.tabs(
    ["◈  Executive overview", "✦  Business opportunities", "◎  Customer intelligence", "▦  Inventory intelligence", "▤  Data explorer", "⌘  Workspace & governance"]
)

with overview_tab:
    section_heading("Executive performance", "The commercial pulse of the selected reporting period.")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Gross sales*", money(revenue, currency), help="Gross line revenue calculated as quantity multiplied by unit price; refunds and discounts are not netted unless already represented in source data.")
    k2.metric("Orders", f"{orders:,}")
    k3.metric("Average order value", money(aov, currency))
    k4.metric("Active customers", f"{customers:,}", f"{repeat_share:.1%} multi-order customers")
    if revenue_delta is not None:
        st.caption(f"Latest selected month revenue is {revenue_delta:+.1f}% versus the previous month in this dataset. This is not a like-for-like calendar comparison.")
    left, right = st.columns([1.55, 1])
    with left:
        section_heading("Revenue trajectory", "Monthly revenue derived from validated order lines.")
        fig = px.area(monthly, x="month", y="revenue", markers=True, template=PLOTLY_TEMPLATE)
        fig.update_traces(line_color="#61d9ca", fillcolor="rgba(74,204,190,.13)", marker={"size":6})
        fig.update_layout(xaxis_title=None, yaxis_title=f"Revenue ({currency})")
        st.plotly_chart(style_chart(fig, height=340), use_container_width=True)
    with right:
        section_heading("Category mix", "Where reported sales are concentrated.")
        fig = px.bar(
            category.head(7).sort_values("revenue"),
            x="revenue", y="category", orientation="h", template=PLOTLY_TEMPLATE,
        )
        fig.update_traces(marker_color="#4daaa8", marker_line_width=0)
        fig.update_layout(xaxis_title=f"Revenue ({currency})", yaxis_title=None)
        st.plotly_chart(style_chart(fig, height=340), use_container_width=True)
    section_heading("Commercial pulse", "A quick read of repeat purchasing and category concentration.")
    p1, p2, p3 = st.columns(3)
    p1.markdown(
        f'<div class="panel"><div class="eyebrow">REPEAT CUSTOMERS</div><div style="font-size:25px;font-weight:750;color:#eaf7f7;margin:8px 0">{repeat_share:.1%}</div><div style="font-size:11px;color:#91aab8">Customers with at least two distinct orders in the selected period.</div></div>',
        unsafe_allow_html=True,
    )
    top_category = str(category.iloc[0]["category"]) if not category.empty else "—"
    top_share = float(category.iloc[0]["revenue"] / revenue) if revenue > 0 and not category.empty else 0.0
    p2.markdown(
        f'<div class="panel"><div class="eyebrow">LEADING CATEGORY</div><div style="font-size:20px;font-weight:750;color:#eaf7f7;margin:8px 0">{html.escape(top_category)}</div><div style="font-size:11px;color:#91aab8">{top_share:.1%} of reported sales.</div></div>',
        unsafe_allow_html=True,
    )
    p3.markdown(
        f'<div class="panel"><div class="eyebrow">CUSTOMER BASE</div><div style="font-size:25px;font-weight:750;color:#eaf7f7;margin:8px 0">{customers:,}</div><div style="font-size:11px;color:#91aab8">Distinct customer identifiers in the selected period.</div></div>',
        unsafe_allow_html=True,
    )

with insights_tab:
    section_heading("Evidence-based business opportunities", "Each signal is tied to the uploaded data and paired with an experiment and a measurable outcome.")
    st.caption("These are descriptive signals, not causal findings, industry benchmarks or supervised predictions.")
    business_insights = build_uploaded_insights(filtered)
    if business_insights:
        for item in business_insights:
            priority = html.escape(item["priority"].upper())
            title = html.escape(item["title"])
            evidence = html.escape(item["evidence"])
            action = html.escape(item["action"])
            metric = html.escape(item["success_metric"])
            st.markdown(
                f'<div class="signal"><div class="signal-title">{title}<span class="priority">{priority}</span></div>'
                f'<div class="signal-copy">{evidence}</div><div class="signal-action">RECOMMENDED EXPERIMENT · {action}</div>'
                f'<div class="signal-copy">SUCCESS MEASURE · {metric}</div></div>',
                unsafe_allow_html=True,
            )
        st.download_button(
            "↓  Export business action plan",
            pd.DataFrame(business_insights).to_csv(index=False).encode("utf-8"),
            "mokooli_business_action_plan.csv",
            "text/csv",
        )
    else:
        st.info("There are not enough usable signals in this dataset yet.")
    section_heading("Revenue concentration", "A descriptive view of category contribution.")
    concentration = category.copy()
    concentration["share"] = concentration["revenue"] / revenue if revenue else 0
    concentration["cumulative_share"] = concentration["share"].cumsum()
    concentration["share_label"] = concentration["share"].map(lambda x: f"{x:.1%}")
    st.dataframe(
        concentration[["category", "revenue", "share_label", "cumulative_share"]].rename(
            columns={"category": "Category", "revenue": f"Revenue ({currency})",
                     "share_label": "Sales share", "cumulative_share": "Cumulative share"}
        ),
        use_container_width=True, hide_index=True,
    )

with customers_tab:
    section_heading("Customer intelligence", "Understand customer value and lifecycle patterns using transaction-derived RFM groups.")
    st.caption("Recency is relative to the latest date in the selected data. RFM segments are rule-based descriptions, not churn predictions.")
    c1, c2 = st.columns([1.25, 1])
    with c1:
        fig = px.bar(
            segment_summary.sort_values("customers"),
            x="customers", y="segment", orientation="h", color="segment",
            template=PLOTLY_TEMPLATE,
        )
        fig.update_layout(xaxis_title="Customers", yaxis_title=None, showlegend=False)
        st.plotly_chart(style_chart(fig, height=340), use_container_width=True)
    with c2:
        section_heading("Segment contribution", "Customer count and associated historical revenue.")
        st.dataframe(
            segment_summary.rename(columns={"segment": "Segment", "customers": "Customers", "revenue": f"Revenue ({currency})"}),
            use_container_width=True, hide_index=True,
        )
    st.download_button(
        "↓  Export customer RFM report",
        rfm[["customer_id", "recency_days", "frequency", "monetary", "avg_order_value", "rfm_score", "segment"]]
        .to_csv(index=False).encode("utf-8"),
        "mokooli_customer_rfm.csv",
        "text/csv",
    )

    section_heading("Monthly cohort retention", "The percentage of each first-purchase cohort that placed at least one order in each subsequent calendar month.")
    cohort_retention = build_cohort_retention(filtered)
    if cohort_retention.empty:
        st.info("There is not enough transaction history to build a cohort retention matrix.")
    else:
        fig = px.imshow(
            cohort_retention,
            text_auto=".0%",
            aspect="auto",
            color_continuous_scale=["#102532", "#23636b", "#72dfd0"],
            zmin=0,
            zmax=1,
            labels={"x": "Months since first purchase", "y": "Acquisition cohort", "color": "Active customers"},
        )
        fig.update_layout(coloraxis_colorbar={"tickformat": ".0%"})
        st.plotly_chart(style_chart(fig, height=max(300, 58 * len(cohort_retention))), use_container_width=True)
        st.caption("Month 0 is 100% by definition. Blank cells are future months not yet observed in the uploaded dataset; they are not zero retention. This descriptive view is not a fixed 30/60-day retention metric.")
        st.download_button(
            "↓  Export cohort retention matrix",
            cohort_retention.to_csv().encode("utf-8"),
            "mokooli_cohort_retention.csv",
            "text/csv",
        )


    section_heading("Customer action center", "Turn rule-based RFM segments into a prioritized, exportable worklist.")
    action_plan = build_customer_action_plan(rfm)
    high_priority = int(action_plan["priority"].eq("high").sum()) if not action_plan.empty else 0
    a1, a2, a3 = st.columns(3)
    a1.metric("Customers in worklist", f"{len(action_plan):,}")
    a2.metric("High-priority follow-up", f"{high_priority:,}")
    a3.metric("Segments covered", f"{action_plan['segment'].nunique():,}" if not action_plan.empty else "0")
    st.caption("Priority is a deterministic operational rule based on the RFM segment; it is not a predicted churn probability. Validate contact permissions and customer preferences before outreach.")
    st.dataframe(
        action_plan.rename(columns={
            "customer_id": "Customer ID",
            "segment": "RFM segment",
            "priority": "Priority",
            "recency_days": "Recency (days)",
            "frequency": "Orders",
            "monetary": f"Historical revenue ({currency})",
            "avg_order_value": f"Average order value ({currency})",
            "rfm_score": "RFM score",
            "recommended_action": "Suggested next action",
            "reason": "Why this action",
        }),
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "↓  Export customer action worklist",
        action_plan.to_csv(index=False).encode("utf-8"),
        "mokooli_customer_action_worklist.csv",
        "text/csv",
    )

    section_heading("Profitability intelligence", "Compare gross profit by product and customer when unit-cost data is supplied.")
    if "unit_cost" not in filtered.columns:
        st.info("Profitability is unavailable for this upload because unit_cost was not provided. Add unit_cost per order line to the CSV template to unlock gross-profit analysis.")
    else:
        try:
            profitability = build_profitability(filtered)
            product_profit = profitability["products"]
            customer_profit = profitability["customers"]
            total_sales = float(product_profit["revenue"].sum())
            total_profit = float(product_profit["gross_profit"].sum())
            gross_margin = total_profit / total_sales * 100 if total_sales else 0.0
            p1, p2, p3 = st.columns(3)
            p1.metric("Gross profit*", money(total_profit, currency))
            p2.metric("Gross margin*", f"{gross_margin:.1f}%")
            p3.metric("Products with cost data", f"{len(product_profit):,}")
            left_profit, right_profit = st.columns(2)
            with left_profit:
                section_heading("Product gross profit", "Highest gross-profit contributors in the selected dataset.")
                top_products = product_profit.head(10).sort_values("gross_profit")
                fig = px.bar(top_products, x="gross_profit", y="product_id", orientation="h", template=PLOTLY_TEMPLATE)
                fig.update_traces(marker_color="#55bfae")
                fig.update_layout(xaxis_title=f"Gross profit ({currency})", yaxis_title="Product")
                st.plotly_chart(style_chart(fig, height=340), use_container_width=True)
            with right_profit:
                section_heading("Customer gross profit", "Historical gross profit attributed to each customer.")
                st.dataframe(
                    customer_profit.head(20).rename(columns={
                        "customer_id": "Customer ID",
                        "revenue": f"Revenue ({currency})",
                        "estimated_cost": f"Estimated cost ({currency})",
                        "gross_profit": f"Gross profit ({currency})",
                        "units_sold": "Units sold",
                        "orders": "Orders",
                        "gross_margin_pct": "Gross margin (%)",
                    }),
                    use_container_width=True,
                    hide_index=True,
                )
            category_profit = profitability.get("categories", pd.DataFrame())
            if not category_profit.empty:
                section_heading("Category gross profit", "Compare category contribution after supplied unit costs.")
                st.dataframe(
                    category_profit.rename(columns={
                        "category": "Category",
                        "revenue": f"Revenue ({currency})",
                        "estimated_cost": f"Estimated cost ({currency})",
                        "gross_profit": f"Gross profit ({currency})",
                        "units_sold": "Units sold",
                        "orders": "Orders",
                        "gross_margin_pct": "Gross margin (%)",
                    }),
                    use_container_width=True,
                    hide_index=True,
                )
            st.download_button(
                "↓  Export product profitability",
                product_profit.to_csv(index=False).encode("utf-8"),
                "mokooli_product_profitability.csv",
                "text/csv",
            )
            st.download_button(
                "↓  Export customer profitability",
                customer_profit.to_csv(index=False).encode("utf-8"),
                "mokooli_customer_profitability.csv",
                "text/csv",
            )
            st.caption("*Gross profit here is revenue minus supplied unit_cost × quantity. It excludes overhead, shipping, tax, discounts, returns and other unprovided adjustments; it is not accounting net profit.")
        except ValueError as exc:
            st.error(f"Profitability data could not be calculated: {exc}")

with inventory_tab:
    section_heading(
        "Inventory & demand intelligence",
        "Sales-history demand signals with optional stock coverage and lead-time replenishment checks.",
    )
    try:
        inventory = build_inventory_intelligence(filtered)
        if inventory.empty:
            st.info("No product demand records are available in the selected period.")
        else:
            accelerating = int(inventory["demand_signal"].eq("Demand accelerating").sum())
            volatile = int(inventory["demand_signal"].eq("Intermittent / volatile").sum())
            i1, i2, i3 = st.columns(3)
            i1.metric("Products analysed", f"{len(inventory):,}")
            i2.metric("Demand accelerating", f"{accelerating:,}")
            i3.metric("Intermittent / volatile", f"{volatile:,}")
            chart_data = inventory.sort_values("avg_daily_demand", ascending=False).head(12).sort_values("avg_daily_demand")
            fig = px.bar(
                chart_data,
                x="avg_daily_demand",
                y="product_id",
                orientation="h",
                color="demand_signal",
                template=PLOTLY_TEMPLATE,
            )
            fig.update_layout(xaxis_title="Average daily units sold", yaxis_title="Product")
            st.plotly_chart(style_chart(fig, height=390), use_container_width=True)
            display = inventory.rename(columns={
                "product_id": "Product",
                "units_sold": "Units sold",
                "active_days": "Selling days",
                "days_in_window": "Calendar days",
                "avg_daily_demand": "Avg daily demand",
                "recent_14d_avg_daily": "Recent 14d avg/day",
                "prior_14d_avg_daily": "Prior 14d avg/day",
                "demand_change_pct": "Demand change (%)",
                "daily_demand_cv": "Demand variability (CV)",
                "demand_signal": "Demand signal",
                "stock_on_hand": "Stock on hand",
                "lead_time_days": "Lead time (days)",
                "days_of_cover": "Days of cover",
                "reorder_point_units": "Lead-time demand units",
                "replenishment_status": "Replenishment status",
            })
            st.dataframe(display, use_container_width=True, hide_index=True)
            st.download_button(
                "↓  Export inventory demand signals",
                inventory.to_csv(index=False).encode("utf-8"),
                "mokooli_inventory_demand_signals.csv",
                "text/csv",
            )
            if not {"stock_on_hand", "lead_time_days"}.issubset(filtered.columns):
                st.info(
                    "Replenishment is not assessed. Add both stock_on_hand and lead_time_days columns "
                    "to each product's order-line records; sales history alone cannot reveal current stock."
                )
            else:
                review_count = int(inventory["replenishment_status"].eq("Review replenishment").sum())
                st.metric("Products at / below lead-time demand", f"{review_count:,}")
            st.caption(
                "Demand signals are descriptive, not forecasts. Recent momentum compares the latest 14 calendar days "
                "with the preceding 14 days; average demand uses the full selected date span. "
                "The simple lead-time demand threshold excludes safety stock, open purchase orders, seasonality, "
                "minimum order quantities and supplier constraints."
            )
    except ValueError as exc:
        st.error(f"Inventory intelligence could not be calculated: {exc}")

with data_tab:
    section_heading("Data quality & transaction explorer", "Review the validated dataset used by every metric and recommendation.")
    q1, q2, q3 = st.columns(3)
    q1.metric("Validated order lines", f"{len(filtered):,}")
    q2.metric("Date coverage", f"{(end_day - start_day).days + 1:,} days")
    q3.metric("Validation errors", "0", "Passed")
    st.success("Data validation passed. Required identifiers, dates and numeric fields are usable for this analysis.")
    st.markdown("**Validated transaction sample**")
    st.dataframe(filtered.head(250), use_container_width=True, hide_index=True)
    report = monthly.copy()
    report.insert(1, "currency_label", currency)
    st.download_button(
        "↓  Export monthly KPI report",
        report.to_csv(index=False).encode("utf-8"),
        "mokooli_monthly_kpis.csv",
        "text/csv",
    )

with workspace_tab:
    db_health = cached_database_health()
    if db_health.connected:
        st.success(
            f"PostgreSQL connected · {db_health.database} · runtime role {db_health.role} · "
            f"{db_health.forced_rls_tables}/7 forced-RLS tables verified."
        )
    elif db_health.configured:
        st.error(db_health.detail)
    else:
        st.info(db_health.detail)

    section_heading("Workspace & governance", "A transparent view of the access model and the controls that must be activated before team collaboration.")
    st.warning(
        "The dedicated PostgreSQL database is provisioned and its connection is checked above. "
        "Workspace administration is not activated in this pilot: there is no live sign-in, member directory, invitation delivery or database-backed workspace workflow."
    )
    status_rows = workspace_capability_status(database_connected=db_health.connected)
    status_columns = st.columns(3)
    for index, item in enumerate(status_rows):
        with status_columns[index % 3]:
            st.markdown(
                f'<div class="panel"><div class="eyebrow">{html.escape(item["Capability"])}</div>'
                f'<div style="font-size:14px;font-weight:750;color:#eaf7f7;margin:9px 0">{html.escape(item["Status"])}</div>'
                f'<div style="font-size:11px;color:#91aab8;line-height:1.55">{html.escape(item["Detail"])}</div></div>',
                unsafe_allow_html=True,
            )
    section_heading("Role-based access model", "The table is generated from the same permission policy used by the authorization layer.")
    st.dataframe(
        pd.DataFrame(build_role_matrix()),
        use_container_width=True,
        hide_index=True,
    )
    section_heading("Invitation security policy", "The underlying service primitives enforce the following rules; no invitation can be sent from this pilot yet.")
    invite_a, invite_b, invite_c = st.columns(3)
    invite_a.markdown(
        '<div class="panel"><div class="eyebrow">TOKEN HANDLING</div><div style="font-size:14px;font-weight:700;color:#eaf7f7;margin:8px 0">One-time secret</div><div style="font-size:11px;color:#91aab8">Cryptographically random token; only its SHA-256 digest is intended for database storage.</div></div>',
        unsafe_allow_html=True,
    )
    invite_b.markdown(
        '<div class="panel"><div class="eyebrow">INVITATION WINDOW</div><div style="font-size:14px;font-weight:700;color:#eaf7f7;margin:8px 0">7 days default</div><div style="font-size:11px;color:#91aab8">Expiry is enforced, with a maximum configured lifetime of 30 days.</div></div>',
        unsafe_allow_html=True,
    )
    invite_c.markdown(
        '<div class="panel"><div class="eyebrow">OWNER PROTECTION</div><div style="font-size:14px;font-weight:700;color:#eaf7f7;margin:8px 0">Last owner protected</div><div style="font-size:11px;color:#91aab8">Invitations cannot grant Owner; the workspace must retain an active owner.</div></div>',
        unsafe_allow_html=True,
    )
    st.info("Next activation gates: configure the Google OAuth client and Render secrets, wire PostgreSQL membership and invitation repositories, configure transactional email, and complete concurrency, rollback and cross-tenant integration tests before enabling member operations.")

st.markdown(
    '<div class="footer-note">* Gross sales in this pilot means gross line revenue calculated as quantity × unit price; it is not accounting net revenue and does not net refunds or discounts. '
    'Currency is a display label only and no FX conversion is applied. Demo data is synthetic. '
    'Google OIDC identity verification is optional until configured; tenant workflows and persistent customer data are not yet enabled. uploaded analysis data is not persisted, live connectors are not enabled, and no production ML scoring is claimed. '
    'Do not upload sensitive personal or payment-card data.</div>',
    unsafe_allow_html=True,
)
