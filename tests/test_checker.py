import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from checker import analyze_station, REQUIRED_COLUMNS

def test_required_flag_columns():
    assert REQUIRED_COLUMNS == [
        "station_id", "channel", "start_utc", "end_utc",
        "issue", "action", "note"
    ]

def test_detects_out_of_range_humidity():
    df = pd.DataFrame({
        "timestamp_utc": pd.to_datetime(["2025-03-01 00:00", "2025-03-01 00:10"], utc=True),
        "rh_pct": [50, 120]
    })
    flags, info = analyze_station("TEST", df, 10)
    assert any(f["channel"] == "rh_pct" and f["issue"] == "Physically implausible value" for f in flags)
