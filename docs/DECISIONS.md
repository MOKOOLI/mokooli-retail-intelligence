# Technical decisions

## Why DuckDB + Parquet

DuckDB provides fast local analytical SQL without requiring a server. Parquet is columnar, compressed and partitionable, so the same code can later point at object storage with minimal conceptual change.

## Why synthetic data

It makes the repository safe to publish and fully reproducible. There are no personal data or credentials. The generator creates enough scale to make chunking, partitioning and non-trivial ML meaningful on a laptop.

## Why a cutoff for churn

Using all history and labeling from an arbitrary point can leak future information. The feature query has an explicit cutoff; only observations before it contribute to features, and only the following horizon creates the label.

## Why a seasonal naive baseline

A forecast is only useful if it beats something simple. A same-weekday baseline is hard to beat in retail, so the gradient boosting result is compared against it on a chronological holdout.
