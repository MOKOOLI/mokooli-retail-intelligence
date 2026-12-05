"""Publication-quality figures (matplotlib/seaborn) and an interactive Plotly dashboard."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

PALETTE = ["#4C1D95", "#7C3AED", "#A78BFA", "#F59E0B", "#10B981", "#EF4444", "#3B82F6"]
sns.set_theme(style="whitegrid", palette=PALETTE, font_scale=1.0)
plt.rcParams.update({"figure.dpi": 130, "savefig.bbox": "tight", "axes.titleweight": "bold",
                     "axes.spines.top": False, "axes.spines.right": False})


def _save(fig, path):
    fig.savefig(path)
    plt.close(fig)


def monthly_revenue(k: pd.DataFrame, out):
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.bar(k["month"], k["revenue"] / 1e6, width=20, color=PALETTE[1], alpha=.85, label="Net sales (M€)")
    ax2 = ax.twinx()
    ax2.plot(k["month"], k["active_customers"], color=PALETTE[3], lw=2.5, marker="o", label="Active customers")
    ax2.grid(False)
    ax.set(title="Monthly net sales & active customers", ylabel="Net sales (M€)")
    ax2.set_ylabel("Active customers")
    fig.legend(loc="upper left", bbox_to_anchor=(0.07, 0.92))
    _save(fig, out / "01_monthly_revenue.png")


def cohort_heatmap(m: pd.DataFrame, out):
    m = m.copy().iloc[:, :13]
    m.index = pd.to_datetime(m.index).strftime("%Y-%m")
    fig, ax = plt.subplots(figsize=(12, 8))
    sns.heatmap(m * 100, cmap="Purples", annot=True, fmt=".0f", cbar_kws={"label": "Retention %"},
                linewidths=.3, ax=ax, annot_kws={"size": 7})
    ax.set(title="Monthly cohort retention (%)", xlabel="Months since first purchase", ylabel="Cohort")
    _save(fig, out / "02_cohort_retention.png")


def category_country(cat: pd.DataFrame, cty: pd.DataFrame, out):
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    sns.barplot(data=cat, y="category", x=cat["revenue"] / 1e6, ax=axes[0], color=PALETTE[0])
    axes[0].set(title="Net sales by category", xlabel="Net sales (M€)", ylabel="")
    sns.barplot(data=cty, y="country", x="revenue_per_customer", ax=axes[1], color=PALETTE[3])
    axes[1].set(title="Revenue per customer by country", xlabel="€ per customer", ylabel="")
    fig.tight_layout()
    _save(fig, out / "03_category_country.png")


def churn_curves(res: dict, out):
    from sklearn.metrics import auc
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    for (name, c), col in zip(res["curves"].items(), PALETTE[1::2]):
        fpr, tpr, _ = c["roc"]
        axes[0].plot(fpr, tpr, lw=2.4, color=col, label=f"{name} (AUC={auc(fpr, tpr):.3f})")
        prec, rec = c["pr"]
        axes[1].plot(rec, prec, lw=2.4, color=col, label=name)
    axes[0].plot([0, 1], [0, 1], "--", color="grey")
    axes[0].set(title="ROC curve - churn", xlabel="False positive rate", ylabel="True positive rate")
    axes[1].axhline(res["base_churn_rate"], ls="--", color="grey", label="baseline")
    axes[1].set(title="Precision-Recall curve - churn", xlabel="Recall", ylabel="Precision")
    for a in axes:
        a.legend(loc="lower right" if a is axes[0] else "upper right")
    fig.tight_layout()
    _save(fig, out / "04_churn_roc_pr.png")


def churn_importance(imp: pd.Series, cm, out):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5), gridspec_kw={"width_ratios": [1.6, 1]})
    top = imp.head(12)[::-1]
    axes[0].barh(top.index, top.values, color=PALETTE[1])
    axes[0].set(title="Permutation importance (Δ ROC-AUC)", xlabel="Importance")
    sns.heatmap(np.array(cm), annot=True, fmt=",d", cmap="Purples", cbar=False, ax=axes[1],
                xticklabels=["Active", "Churn"], yticklabels=["Active", "Churn"])
    axes[1].set(title="Confusion matrix (best-F1 threshold)", xlabel="Predicted", ylabel="Actual")
    fig.tight_layout()
    _save(fig, out / "05_churn_importance.png")


def segments(seg: dict, out):
    a = seg["assignments"]
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8), gridspec_kw={"width_ratios": [1, 1.3, 1.3]})
    ks = list(seg["silhouette"])
    axes[0].plot(ks, list(seg["silhouette"].values()), marker="o", lw=2.4, color=PALETTE[0])
    axes[0].axvline(seg["k"], ls="--", color=PALETTE[3])
    axes[0].set(title="Model selection: silhouette", xlabel="k", ylabel="Silhouette score")
    idx = np.random.default_rng(0).choice(len(a), min(6000, len(a)), replace=False)
    for s, col in zip(seg["profile"].index, PALETTE):
        msk = (a["segment"].to_numpy()[idx] == s)
        axes[1].scatter(seg["pca"][idx][msk, 0], seg["pca"][idx][msk, 1], s=6, alpha=.5, color=col, label=s)
    axes[1].set(title="Customer segments (PCA projection)", xlabel="PC1", ylabel="PC2")
    axes[1].legend(markerscale=3, fontsize=8)
    prof = seg["profile"]
    norm = (prof.drop(columns="size") - prof.drop(columns="size").min()) / (
        prof.drop(columns="size").max() - prof.drop(columns="size").min())
    sns.heatmap(norm, annot=prof.drop(columns="size").round(1), fmt="", cmap="Purples", ax=axes[2], cbar=False)
    axes[2].set(title="Segment profiles (median values)", ylabel="")
    fig.tight_layout()
    _save(fig, out / "06_segments.png")


def forecast_plot(fc: dict, out):
    s, idx = fc["series"], fc["test_index"]
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ctx = s.loc[idx[0] - pd.Timedelta(days=120):]
    ax.plot(ctx.index, ctx.values / 1e3, color="grey", lw=1.2, label="Actual")
    ax.plot(idx, fc["naive"] / 1e3, color=PALETTE[3], lw=1.5, ls="--", label="Seasonal naive")
    ax.plot(idx, fc["pred"] / 1e3, color=PALETTE[0], lw=2.2, label="Gradient boosting")
    ax.axvspan(idx[0], idx[-1], color=PALETTE[2], alpha=.12, label="Test window")
    m = fc["metrics"]
    ax.set(title=f"Daily revenue forecast (7-day lead) - MAPE {m['model_mape']:.1%} vs naive {m['naive_mape']:.1%}",
           ylabel="Revenue (k€)")
    ax.legend(loc="upper left")
    _save(fig, out / "07_forecast.png")


def anomaly_plot(an: dict, out):
    df = an["scores"]
    fig, ax = plt.subplots(figsize=(11, 4.2))
    d = df.assign(kind=np.where(df["label"] == 1, "Injected anomaly", "Normal order"))
    sns.histplot(data=d, x="anomaly_score", hue="kind", bins=120, stat="density", common_norm=False,
                 palette={"Normal order": PALETTE[2], "Injected anomaly": PALETTE[5]}, ax=ax, element="step")
    precision = an["metrics"].get("precision_at_k")
    title_metric = f"precision@k = {precision:.1%}" if precision is not None else "no labeled anomalies in holdout"
    ax.set(title=f"Isolation Forest scores - {title_metric}",
           xlabel="Anomaly score (higher = more suspicious)")
    _save(fig, out / "08_anomalies.png")


def dashboard(k, cat, seg, fc, metrics, path):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=2, cols=2, subplot_titles=("Monthly net sales", "Net sales by category",
                                                        "Customer segments", "Revenue forecast (test window)"),
                        specs=[[{}, {}], [{"type": "domain"}, {}]], vertical_spacing=.14)
    fig.add_bar(x=k["month"], y=k["revenue"], marker_color=PALETTE[1], name="Revenue", row=1, col=1)
    fig.add_bar(y=cat["category"], x=cat["revenue"], orientation="h", marker_color=PALETTE[0], name="Category",
                row=1, col=2)
    fig.add_pie(labels=seg["profile"].index, values=seg["profile"]["size"], hole=.45,
                marker_colors=PALETTE, row=2, col=1)
    s = fc["series"].loc[fc["test_index"][0]:]
    fig.add_scatter(x=s.index, y=s.values, name="Actual", line_color="grey", row=2, col=2)
    fig.add_scatter(x=fc["test_index"], y=fc["pred"], name="Forecast", line_color=PALETTE[0], row=2, col=2)
    cm = metrics["churn"]["metrics"]["gradient_boosting"]
    fig.update_layout(height=850, template="plotly_white", showlegend=False,
                      title=(f"<b>MOKOOLI Retail Intelligence</b> | Net sales €{k['revenue'].sum()/1e6:,.1f}M  | "
                             f"Churn ROC-AUC {cm['test_roc_auc']:.3f}  | Forecast MAPE "
                             f"{metrics['forecast']['model_mape']:.1%}"))
    fig.write_html(path, include_plotlyjs="cdn")
