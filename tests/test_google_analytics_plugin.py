import pathlib
from plugins.google_analytics import GoogleAnalyticsPlugin


def test_google_analytics_pipeline(tmp_path):
    plugin = GoogleAnalyticsPlugin()
    # Locate repository root relative to this test file
    repo_root = pathlib.Path(__file__).resolve().parents[1]
    src_csv = repo_root / "adobe_analytics.csv"
    assert src_csv.exists(), f"Expected test CSV at {src_csv}"

    raw_base = tmp_path / "raw"
    silver_base = tmp_path / "silver"
    gold_base = tmp_path / "gold"

    written = plugin.ingest_raw([src_csv], raw_base)
    assert written, "ingest_raw should return at least one written file"
    # Check schema file exists next to copied CSV(s)
    for w in written:
        path = pathlib.Path(w)
        schema = path.with_suffix(path.suffix + ".schema.json")
        assert schema.exists(), f"Expected schema file next to {path}"

    silver_written = plugin.transform_silver(raw_base, silver_base)
    assert silver_written, "transform_silver should write at least one silver CSV"
    # Check silver CSVs have header and at least one data row
    for s in silver_written:
        p = pathlib.Path(s)
        with p.open("r", newline="") as f:
            lines = [l for l in f.readlines() if l.strip() != ""]
            assert len(lines) >= 2, f"Expected header + at least one data row in {p}"

    gold_path = pathlib.Path(plugin.build_gold(silver_base, gold_base))
    assert gold_path.exists(), "Gold aggregates CSV should exist"
    with gold_path.open("r", newline="") as f:
        header = f.readline().strip()
        expected = "customer_id,sessions_count,avg_time_on_site_minutes,total_abandoned_price"
        assert header == expected, f"Gold header mismatch, got: {header}"
