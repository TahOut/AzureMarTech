# Google Analytics Plugin

This small plugin implements a deterministic medallion (bronze/silver/gold) pipeline for Google-Analytics-like CSV data using only the Python standard library.

Purpose
- Ingest raw CSV files and capture a simple schema next to each file (bronze).
- Apply schema enforcement, parsing and deduplication to produce cleaned CSVs (silver).
- Produce customer-level aggregates (gold).

Example usage

from pathlib import Path
from plugins.google_analytics import GoogleAnalyticsPlugin

plugin = GoogleAnalyticsPlugin()
repo_csv = Path("/path/to/repo/adobe_analytics.csv")
raw_base = Path("/tmp/lake/raw")
silver_base = Path("/tmp/lake/silver")
gold_base = Path("/tmp/lake/gold")

plugin.ingest_raw([repo_csv], raw_base)
plugin.transform_silver(raw_base, silver_base)
plugin.build_gold(silver_base, gold_base)

Where outputs land
- Raw CSVs and schema files: raw/<plugin.name>/
- Silver cleaned CSVs: silver/<plugin.name>/
- Gold aggregates: gold/<plugin.name>/

Dependencies
- Only Python standard library (csv, json, pathlib, datetime, statistics, typing).
