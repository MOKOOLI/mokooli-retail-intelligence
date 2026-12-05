"""End-to-end pipeline:  python -m mokooli.pipeline [--customers N] [--skip-generate]"""
from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import replace

import pandas as pd

from . import analytics, anomaly, churn_model, data_generator, etl, forecasting, retention, segmentation, viz
from .config import Config
from .features import churn_dataset

log = logging.getLogger("mokooli")


class Timer:
    def __init__(self):
        self.t = {}

    def __call__(self, name):
        self.name = name
        return self

    def __enter__(self):
        self.s = time.perf_counter()
        log.info("▶ %s", self.name)

    def __exit__(self, *a):
        self.t[self.name] = round(time.perf_counter() - self.s, 2)
        log.info("✔ %s (%.1fs)", self.name, self.t[self.name])


def run(cfg: Config, generate: bool = True, figures: bool = True) -> dict:
    cfg.ensure_dirs()
    T = Timer()
    if generate:
        with T("1. generate synthetic data"):
            data_generator.write_raw(cfg, data_generator.generate(cfg))
    with T("2. ETL -> Parquet lake"):
        etl_stats = etl.run(cfg)
    source_manifest_path = cfg.raw_dir / "source_manifest.json"
    if source_manifest_path.is_file():
        source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    else:
        source_manifest = {
            "source": "synthetic_benchmark" if generate else "canonical_csv_import",
            "currency": "EUR",
            "provenance_note": "No external source manifest was supplied.",
        }
    con = etl.connect(cfg)
    with T("3. SQL analytics"):
        kp = analytics.run_all(con)
    cutoff = (pd.Timestamp(cfg.end_date) - pd.Timedelta(days=cfg.churn_horizon_days - 1)).date().isoformat()
    with T("4. feature engineering"):
        feats = churn_dataset(con, cutoff, cfg.churn_horizon_days)
    with T("5. churn model"):
        ch = churn_model.train_evaluate(feats, cfg.seed, cfg.models_dir)
    with T("6. segmentation"):
        seg = segmentation.segment(feats, cfg.seed)
    with T("7. forecasting"):
        fc = forecasting.forecast(con, cfg.forecast_test_days, cfg.seed)
    with T("8. anomaly detection"):
        an = anomaly.detect(con, cfg.seed)
    con.close()
    with T("9. retention prioritization (holdout analysis)"):
        holdout_with_segments = ch["holdout"].merge(
            seg["assignments"][["customer_id", "segment"]],
            on="customer_id",
            how="left",
            validate="one_to_one",
        )
        retention_candidates = retention.build_opportunities(
            holdout_with_segments, horizon_days=cfg.churn_horizon_days
        )

    metrics = {
        "data_source": source_manifest,
        "etl": etl_stats,
        "churn": {"cutoff": cutoff, "horizon_days": cfg.churn_horizon_days, "n_customers": ch["n_customers"],
                  "base_churn_rate": ch["base_churn_rate"], "top_decile_lift": ch["top_decile_lift"],
                  "metrics": ch["metrics"],
                  "top_features": ch["importance"].head(8).round(4).to_dict()},
        "segmentation": {"k": seg["k"], "silhouette": {str(k): round(v, 4) for k, v in seg["silhouette"].items()},
                         "sizes": seg["profile"]["size"].to_dict()},
        "forecast": fc["metrics"],
        "profitability": {
            "costed_net_sales": round(float(kp["monthly_kpis"]["costed_revenue"].fillna(0).sum()), 2),
            "cogs": round(float(kp["monthly_kpis"]["cogs"].fillna(0).sum()), 2),
            "gross_profit": round(float(kp["monthly_kpis"]["gross_profit"].fillna(0).sum()), 2),
            "gross_margin_pct": (
                round(100 * float(kp["monthly_kpis"]["gross_profit"].fillna(0).sum())
                      / float(kp["monthly_kpis"]["costed_revenue"].fillna(0).sum()), 2)
                if float(kp["monthly_kpis"]["costed_revenue"].fillna(0).sum()) else None
            ),
            "cost_coverage_pct": (
                round(100 * float(kp["monthly_kpis"]["costed_revenue"].fillna(0).sum())
                      / float(kp["monthly_kpis"]["revenue"].fillna(0).sum()), 2)
                if float(kp["monthly_kpis"]["revenue"].fillna(0).sum()) else 0.0
            ),
            "inventory": {
                "total_skus": int(kp["inventory_health"].iloc[0]["total_skus"]),
                "tracked_skus": int(kp["inventory_health"].iloc[0]["tracked_skus"]),
                "out_of_stock_skus": int(kp["inventory_health"].iloc[0]["out_of_stock_skus"]),
                "low_stock_skus": int(kp["inventory_health"].iloc[0]["low_stock_skus"]),
                "inventory_data_coverage_pct": float(kp["inventory_health"].iloc[0]["inventory_data_coverage_pct"] or 0),
            },
            "interpretation": "Gross margin is computed only on sales lines with a known unit cost; inventory recommendations require supplied stock and reorder-point values."
        },
        "cross_sell": {
            "category_pairs_found": int(len(kp["category_affinity"])),
            "top_pairs_by_lift": kp["category_affinity"].head(10).to_dict(orient="records"),
            "interpretation": "Basket co-occurrence association, not causal product affinity or incremental revenue."
        },
        "anomaly": an["metrics"],
        "retention": {
            "cohort": "held-out evaluation customers only",
            "horizon_days": cfg.churn_horizon_days,
            "customers_ranked": int(len(retention_candidates)),
            "score_weighted_revenue_exposure": round(
                float(retention_candidates[f"score_weighted_revenue_{cfg.churn_horizon_days}d"].sum()), 2
            ),
            "interpretation": (
                "Revenue run-rate proxy multiplied by an uncalibrated churn-model score; "
                "not calibrated expected loss, profit, campaign uplift, or realized revenue."
            ),
        },
        "kpis": {
            "net_sales": round(float(kp["monthly_kpis"]["revenue"].sum()), 2),
            "completed_orders": int(kp["monthly_kpis"]["orders"].sum()),
            "avg_order_value": round(
                float(kp["monthly_kpis"]["revenue"].sum() / kp["monthly_kpis"]["orders"].sum()), 2
            ) if kp["monthly_kpis"]["orders"].sum() else 0.0,
            "return_rate_pct": round(
                float(kp["monthly_kpis"]["returned_orders"].sum()
                      / (kp["monthly_kpis"]["returned_orders"].sum()
                         + kp["monthly_kpis"]["orders"].sum()) * 100), 2
            ) if (kp["monthly_kpis"]["returned_orders"].sum()
                  + kp["monthly_kpis"]["orders"].sum()) else 0.0,
            "revenue_definition": "Net sales after fully returned and cancelled orders; excludes synthetic anomaly rows.",
        },
    }
    if figures:
        with T("10. figures & dashboard"):
            out = cfg.figures_dir
            viz.monthly_revenue(kp["monthly_kpis"], out)
            viz.cohort_heatmap(kp["cohort_matrix"], out)
            viz.category_country(kp["category_revenue"], kp["country_revenue"], out)
            viz.churn_curves(ch, out)
            viz.churn_importance(ch["importance"], ch["metrics"]["gradient_boosting"]["confusion_matrix"], out)
            viz.segments(seg, out)
            viz.forecast_plot(fc, out)
            viz.anomaly_plot(an, out)
            viz.dashboard(kp["monthly_kpis"], kp["category_revenue"], seg, fc, metrics,
                          cfg.reports_dir / "dashboard.html")
    # Machine-readable dashboard artifacts are produced even with --no-figures.
    seg["profile"].round(2).to_csv(cfg.reports_dir / "segment_profiles.csv")
    seg["assignments"].to_csv(cfg.reports_dir / "customer_segments.csv", index=False)
    kp["monthly_kpis"].to_csv(cfg.reports_dir / "monthly_kpis.csv", index=False)
    kp["category_revenue"].to_csv(cfg.reports_dir / "category_revenue.csv", index=False)
    kp["country_revenue"].to_csv(cfg.reports_dir / "country_revenue.csv", index=False)
    kp["channel_mix"].to_csv(cfg.reports_dir / "channel_mix.csv", index=False)
    kp["cohort_matrix"].to_csv(cfg.reports_dir / "cohort_retention_matrix.csv")
    kp["category_affinity"].to_csv(cfg.reports_dir / "category_affinity.csv", index=False)
    kp["category_profitability"].to_csv(cfg.reports_dir / "category_profitability.csv", index=False)
    kp["inventory_health"].to_csv(cfg.reports_dir / "inventory_health.csv", index=False)
    kp["reorder_recommendations"].to_csv(cfg.reports_dir / "reorder_recommendations.csv", index=False)
    ch["holdout"].to_csv(cfg.reports_dir / "churn_holdout_scores.csv", index=False)
    an["scores"].to_csv(cfg.reports_dir / "anomaly_holdout_scores.csv", index=False)
    forecast_frame = pd.DataFrame({
        "date": fc["test_index"],
        "actual_revenue": fc["series"].reindex(fc["test_index"]).to_numpy(),
        "forecast_revenue": fc["pred"],
        "seasonal_naive_revenue": fc["naive"],
    })
    forecast_frame.to_csv(cfg.reports_dir / "forecast_holdout.csv", index=False)
    retention_candidates.to_csv(
        cfg.reports_dir / "retention_opportunities_holdout.csv", index=False
    )
    metrics["runtime_seconds"] = T.t
    (cfg.reports_dir / "source_manifest.json").write_text(
        json.dumps(source_manifest, indent=2, default=str), encoding="utf-8"
    )
    (cfg.reports_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    return metrics


def main():
    ap = argparse.ArgumentParser(description="MOKOOLI Retail Intelligence pipeline")
    ap.add_argument("--customers", type=int, default=Config.n_customers)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--skip-generate", action="store_true", help="reuse existing raw CSVs")
    ap.add_argument("--no-figures", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s", datefmt="%H:%M:%S")
    cfg = replace(Config(), n_customers=a.customers, seed=a.seed)
    m = run(cfg, generate=not a.skip_generate, figures=not a.no_figures)
    print(json.dumps({k: m[k] for k in ("kpis", "forecast", "anomaly")}, indent=2))


if __name__ == "__main__":
    main()
