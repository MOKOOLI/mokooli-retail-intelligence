"""Central configuration for the pipeline."""
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    seed: int = 42
    n_customers: int = 120_000
    n_products: int = 2_500
    start_date: str = "2023-01-01"
    end_date: str = "2024-12-31"
    churn_horizon_days: int = 90          # label window after the cutoff
    forecast_test_days: int = 90
    anomaly_rate: float = 0.001           # injected suspicious orders
    data_dir: Path = field(default=ROOT / "data")
    raw_dir: Path = field(default=ROOT / "data" / "raw")
    lake_dir: Path = field(default=ROOT / "data" / "lake")
    reports_dir: Path = field(default=ROOT / "reports")
    figures_dir: Path = field(default=ROOT / "reports" / "figures")
    models_dir: Path = field(default=ROOT / "models")

    def __post_init__(self) -> None:
        if self.n_customers <= 0 or self.n_products <= 0:
            raise ValueError("n_customers and n_products must be positive")
        if self.churn_horizon_days <= 0 or self.forecast_test_days <= 0:
            raise ValueError("churn_horizon_days and forecast_test_days must be positive")
        if not 0 <= self.anomaly_rate < 0.1:
            raise ValueError("anomaly_rate must be in the range [0, 0.1)")
        try:
            start = date.fromisoformat(self.start_date)
            end = date.fromisoformat(self.end_date)
        except ValueError as exc:
            raise ValueError("start_date and end_date must be ISO dates (YYYY-MM-DD)") from exc
        if end <= start:
            raise ValueError("end_date must be later than start_date")

    def ensure_dirs(self) -> None:
        for p in (self.raw_dir, self.lake_dir, self.reports_dir, self.figures_dir, self.models_dir):
            p.mkdir(parents=True, exist_ok=True)


def small_config(tmp: Path) -> Config:
    """Tiny config used by the test-suite / CI."""
    return Config(n_customers=3_000, n_products=300, data_dir=tmp, raw_dir=tmp / "raw",
                  lake_dir=tmp / "lake", reports_dir=tmp / "reports",
                  figures_dir=tmp / "reports" / "figures", models_dir=tmp / "models")
