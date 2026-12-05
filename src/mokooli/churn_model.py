"""Customer churn prediction: baseline vs gradient boosting, with proper evaluation."""
from __future__ import annotations

import logging

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_recall_curve, roc_auc_score, roc_curve)
from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .features import CATEGORICAL, NUMERIC

log = logging.getLogger(__name__)


def _pre(scale: bool) -> ColumnTransformer:
    num = StandardScaler() if scale else "passthrough"
    return ColumnTransformer([("num", num, NUMERIC),
                              ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL)])


def build_models(seed: int) -> dict[str, Pipeline]:
    return {
        "logistic_regression": Pipeline([("pre", _pre(True)),
                                         ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))]),
        "gradient_boosting": Pipeline([("pre", _pre(False)),
                                       ("clf", HistGradientBoostingClassifier(
                                           learning_rate=0.06, max_iter=400, max_leaf_nodes=31,
                                           l2_regularization=1.0, early_stopping=True,
                                           validation_fraction=0.1, random_state=seed))]),
    }


def train_evaluate(df: pd.DataFrame, seed: int, models_dir) -> dict:
    required = set(NUMERIC + CATEGORICAL + ["churned", "customer_id"])
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Churn training data is missing columns: {missing}")
    if len(df) < 40:
        raise ValueError("At least 40 customers are required for stratified churn evaluation")
    y = df["churned"]
    if y.isna().any() or not set(y.unique()).issubset({0, 1}):
        raise ValueError("churned labels must be non-null binary values (0/1)")
    class_counts = y.value_counts()
    if len(class_counts) != 2 or int(class_counts.min()) < 5:
        raise ValueError("At least five examples of each churn class are required for 5-fold validation")
    models_dir.mkdir(parents=True, exist_ok=True)
    X = df[NUMERIC + CATEGORICAL]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.25, stratify=y, random_state=seed)
    cv = StratifiedKFold(5, shuffle=True, random_state=seed)
    results, curves = {}, {}
    for name, model in build_models(seed).items():
        # Threshold selection must use training-only out-of-fold predictions.
        # Selecting it on y_te leaks holdout labels into the reported test metrics.
        cv_auc = cross_val_score(model, X_tr, y_tr, cv=cv, scoring="roc_auc", n_jobs=-1)
        oof_p = cross_val_predict(
            model, X_tr, y_tr, cv=cv, method="predict_proba", n_jobs=-1
        )[:, 1]
        prec_oof, rec_oof, thr_oof = precision_recall_curve(y_tr, oof_p)
        f1s_oof = 2 * prec_oof * rec_oof / np.clip(prec_oof + rec_oof, 1e-9, None)
        best = int(np.nanargmax(f1s_oof[:-1]))
        t = float(thr_oof[best])

        model.fit(X_tr, y_tr)
        p = model.predict_proba(X_te)[:, 1]
        pred = (p >= t).astype(int)
        prec, rec, _ = precision_recall_curve(y_te, p)
        results[name] = {
            "cv_roc_auc_mean": round(float(cv_auc.mean()), 4), "cv_roc_auc_std": round(float(cv_auc.std()), 4),
            "test_roc_auc": round(roc_auc_score(y_te, p), 4),
            "test_pr_auc": round(average_precision_score(y_te, p), 4),
            "test_f1": round(f1_score(y_te, pred), 4), "threshold": round(t, 4),
            "brier": round(brier_score_loss(y_te, p), 4),
            "confusion_matrix": confusion_matrix(y_te, pred).tolist(),
            "threshold_selection": "training-only out-of-fold predictions",
            "threshold_oof_f1": round(float(f1s_oof[best]), 4),
        }
        curves[name] = {"roc": roc_curve(y_te, p), "pr": (prec, rec), "proba": p}
        joblib.dump(model, models_dir / f"churn_{name}.joblib")
        log.info("%s -> %s", name, results[name])

    best_model = joblib.load(models_dir / "churn_gradient_boosting.joblib")
    imp = permutation_importance(best_model, X_te, y_te, scoring="roc_auc", n_repeats=5,
                                 random_state=seed, n_jobs=-1)
    importance = (pd.Series(imp.importances_mean, index=X_te.columns).sort_values(ascending=False))

    # business view: lift in top decile
    p = curves["gradient_boosting"]["proba"]
    top = p >= np.quantile(p, 0.9)
    lift = float(y_te[top].mean() / y_te.mean())
    # Keep the untouched holdout predictions for offline retention-prioritization analysis.
    holdout = df.loc[X_te.index, [
        "customer_id", "avg_order_value", "orders_per_month", "recency_days"
    ]].copy()
    holdout["churn_score"] = p

    return {"metrics": results, "curves": curves, "importance": importance, "y_test": y_te,
            "holdout": holdout, "base_churn_rate": round(float(y.mean()), 4),
            "top_decile_lift": round(lift, 2), "n_customers": int(len(df))}
