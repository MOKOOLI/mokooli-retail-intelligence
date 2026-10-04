"""Unsupervised RFM customer segmentation with K-Means + silhouette model selection."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

FEATS = ["recency_days", "frequency", "monetary", "avg_order_value", "orders_per_month"]


def segment(df: pd.DataFrame, seed: int, k_range=range(3, 8)) -> dict:
    X = np.log1p(df[FEATS].clip(lower=0))
    Xs = StandardScaler().fit_transform(X)
    rng = np.random.default_rng(seed)
    sample = rng.choice(len(Xs), min(8000, len(Xs)), replace=False)
    scores, inertias = {}, {}
    for k in k_range:
        km = KMeans(k, n_init=10, random_state=seed).fit(Xs)
        scores[k] = float(silhouette_score(Xs[sample], km.labels_[sample]))
        inertias[k] = float(km.inertia_)
    # k=4 preferred for business actionability unless another k is clearly better
    k_best = max(scores, key=scores.get) if max(scores.values()) - scores[4] > 0.03 else 4
    km = KMeans(k_best, n_init=20, random_state=seed).fit(Xs)
    out = df[["customer_id"] + FEATS].copy()
    out["cluster"] = km.labels_
    prof = out.groupby("cluster")[FEATS].median()
    prof["size"] = out["cluster"].value_counts().sort_index()
    # human-readable names from a value score (high F & M, low R)
    score = (prof["monetary"].rank() + prof["frequency"].rank() - prof["recency_days"].rank())
    names = ["Champions", "Loyal", "Slipping", "Needs Attention", "Hibernating", "Lost"][:k_best - 1] + ["At Risk"]
    order = score.sort_values(ascending=False).index
    mapping = {c: names[i] for i, c in enumerate(order)}
    out["segment"] = out["cluster"].map(mapping)
    prof.index = prof.index.map(mapping)
    prof["size"] = out["segment"].value_counts().reindex(prof.index).fillna(0).astype(int)
    pcs = PCA(2, random_state=seed).fit_transform(Xs)
    return {"assignments": out, "profile": prof.loc[[mapping[c] for c in order]], "silhouette": scores,
            "inertia": inertias, "k": k_best, "pca": pcs}
