"""End-to-end and unit tests on a tiny synthetic dataset (runs in CI in < 1 min)."""
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from mokooli import data_generator, etl, forecasting
from mokooli.analytics import load_queries
from mokooli.config import small_config
from mokooli.features import CATEGORICAL, NUMERIC, churn_dataset
from mokooli.pipeline import run


class TestGenerator(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = small_config(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_shapes_and_integrity(self):
        t = data_generator.generate(self.cfg)
        self.assertEqual(len(t["customers"]), self.cfg.n_customers)
        self.assertTrue(t["orders"]["order_id"].is_unique)
        self.assertTrue(set(t["order_items"]["order_id"]) <= set(t["orders"]["order_id"]))
        self.assertTrue((t["order_items"]["line_total"] >= 0).all())
        self.assertTrue(t["orders"]["is_injected_anomaly"].any())

    def test_reproducible(self):
        a = data_generator.generate(self.cfg)["orders"]
        b = data_generator.generate(self.cfg)["orders"]
        pd.testing.assert_frame_equal(a, b)


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.cfg = small_config(cls.tmp)
        cls.metrics = run(cls.cfg, generate=True, figures=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_data_quality_clean(self):
        self.assertTrue(all(v == 0 for v in self.metrics["etl"]["data_quality"].values()))
        self.assertEqual(self.metrics["data_source"]["source"], "synthetic_benchmark")
        self.assertTrue((self.cfg.reports_dir / "source_manifest.json").is_file())

    def test_parquet_partitioned(self):
        self.assertTrue(any((self.cfg.lake_dir / "fact_orders").glob("year=*/month=*/*.parquet")))

    def test_churn_better_than_random(self):
        auc = self.metrics["churn"]["metrics"]["gradient_boosting"]["test_roc_auc"]
        self.assertGreater(auc, 0.7)

    def test_no_feature_leakage(self):
        con = etl.connect(self.cfg)
        df = churn_dataset(con, self.metrics["churn"]["cutoff"], 90)
        self.assertTrue((df["recency_days"] >= 1).all())       # nothing on/after the cutoff
        self.assertFalse(df[NUMERIC + CATEGORICAL].isna().any().any())

    def test_forecast_features_lagged(self):
        s = pd.Series(np.arange(400, dtype=float), index=pd.date_range("2024-01-01", periods=400))
        f = forecasting.make_features(s)
        self.assertTrue((f["y"] - f["lag_7"] == 7).all())

    def test_anomaly_detector_finds_signal_on_unseen_period(self):
        anomaly = self.metrics["anomaly"]
        self.assertGreater(anomaly["precision_at_k"], 0.5)
        self.assertEqual(
            anomaly["evaluation"],
            "chronological holdout; labels used for evaluation only",
        )
        self.assertLess(anomaly["train_end"], anomaly["test_start"])
        self.assertEqual(
            anomaly["n_orders_train"] + anomaly["n_orders_scored"],
            self.metrics["etl"]["rows_orders"],
        )

    def test_churn_threshold_is_selected_without_holdout_labels(self):
        model = self.metrics["churn"]["metrics"]["gradient_boosting"]
        self.assertEqual(
            model["threshold_selection"],
            "training-only out-of-fold predictions",
        )
        self.assertGreaterEqual(model["threshold_oof_f1"], 0.0)

    def test_retention_worklist_is_exported_from_holdout_only(self):
        path = self.cfg.reports_dir / "retention_opportunities_holdout.csv"
        self.assertTrue(path.is_file())
        self.assertTrue((self.cfg.reports_dir / "cohort_retention_matrix.csv").is_file())
        self.assertTrue((self.cfg.reports_dir / "category_affinity.csv").is_file())
        self.assertTrue((self.cfg.reports_dir / "category_profitability.csv").is_file())
        self.assertTrue((self.cfg.reports_dir / "inventory_health.csv").is_file())
        self.assertTrue((self.cfg.reports_dir / "reorder_recommendations.csv").is_file())
        self.assertTrue((self.cfg.reports_dir / "forecast_holdout.csv").is_file())
        self.assertGreater(self.metrics["profitability"]["cost_coverage_pct"], 0)
        self.assertIsNotNone(self.metrics["profitability"]["gross_margin_pct"])
        self.assertGreater(self.metrics["profitability"]["inventory"]["inventory_data_coverage_pct"], 0)
        opportunities = pd.read_csv(path)
        self.assertEqual(len(opportunities), self.metrics["retention"]["customers_ranked"])
        self.assertEqual(self.metrics["retention"]["cohort"], "held-out evaluation customers only")
        self.assertIn("score_weighted_revenue_90d", opportunities.columns)

    def test_sql_queries_parse(self):
        queries = load_queries()
        self.assertIn("cohort_retention", queries)
        self.assertIn("category_affinity", queries)
        self.assertIn("category_profitability", queries)
        self.assertIn("inventory_health", queries)
        self.assertIn("reorder_recommendations", queries)
        con = etl.connect(self.cfg)
        affinity = con.execute(queries["category_affinity"]).df()
        self.assertTrue({"category_a", "category_b", "lift"}.issubset(affinity.columns))
        self.assertTrue((affinity["lift"] > 0).all())
        profitability = con.execute(queries["category_profitability"]).df()
        self.assertTrue((profitability["gross_margin_pct"].dropna() > -1000).all())
        inventory = con.execute(queries["inventory_health"]).df().iloc[0]
        self.assertEqual(int(inventory["tracked_skus"]), self.cfg.n_products)


if __name__ == "__main__":
    unittest.main()
