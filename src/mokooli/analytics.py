"""Business analytics executed as SQL on the Parquet lake."""
from __future__ import annotations

import re

import pandas as pd

from .config import ROOT


def load_queries(path=ROOT / "sql" / "kpis.sql") -> dict[str, str]:
    text = path.read_text()
    parts = re.split(r"--\s*name:\s*(\w+)", text)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def run_all(con) -> dict[str, pd.DataFrame]:
    out = {name: con.execute(q).df() for name, q in load_queries().items()}
    c = out["cohort_retention"]
    size = c[c.period == 0].set_index("cohort")["customers"]
    c["retention"] = c["customers"] / c["cohort"].map(size)
    out["cohort_matrix"] = c.pivot(index="cohort", columns="period", values="retention")
    return out
