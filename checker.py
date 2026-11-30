"""
Aeron Weather Network Data Quality Checker
Run: python checker.py path/to/data_pack
Creates flags.csv and report.html in the current directory.
"""
from pathlib import Path
import argparse
import re
import math
import pandas as pd
import numpy as np
import html
from datetime import datetime

REQUIRED_COLUMNS = [
    "station_id", "channel", "start_utc", "end_utc",
    "issue", "action", "note"
]
CHANNELS = {
    "temp_c": (-60, 60),
    "rh_pct": (0, 100),
    "pressure_hpa": (300, 1100),
    "wind_kmh": (0, 250),
    "wind_dir_deg": (0, 360),
    "rain_mm": (0, 500),
    "ghi_wm2": (0, 1600),
}

def fmt_time(value):
    if pd.isna(value):
        return ""
    return pd.Timestamp(value).strftime("%Y-%m-%d %H:%M")

def load_station_file(path):
    df = pd.read_csv(path)
    if "timestamp_utc" not in df.columns:
        raise ValueError(f"{path.name} has no timestamp_utc column")
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], errors="coerce", utc=True)
    df = df.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc")
    for col in CHANNELS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df

def add_flag(flags, station, channel, start, end, issue, action, note):
    flags.append({
        "station_id": str(station),
        "channel": str(channel),
        "start_utc": fmt_time(start),
        "end_utc": fmt_time(end),
        "issue": issue,
        "action": action,
        "note": note
    })

def analyze_station(station_id, df, interval_min):
    flags = []
    if df.empty:
        add_flag(flags, station_id, "all", None, None, "No usable records",
                 "exclude", "The station file contains no valid timestamps.")
        return flags, {"records": 0, "missing_pct": 100.0, "status": "No usable data"}

    df = df.copy().sort_values("timestamp_utc")
    duplicate_mask = df["timestamp_utc"].duplicated(keep=False)
    if duplicate_mask.any():
        dup_times = df.loc[duplicate_mask, "timestamp_utc"]
        add_flag(flags, station_id, "metadata", dup_times.min(), dup_times.max(),
                 "Duplicate timestamps", "exclude",
                 f"{int(duplicate_mask.sum())} rows share timestamps; inspect before aggregation.")

    diffs = df["timestamp_utc"].diff().dt.total_seconds().div(60)
    gaps = diffs[diffs > interval_min * 1.5]
    for idx, minutes in gaps.items():
        current = df.loc[idx, "timestamp_utc"]
        previous = df.loc[idx - 1, "timestamp_utc"] if idx - 1 in df.index else current
        add_flag(flags, station_id, "all", previous, current, "Logging gap",
                 "exclude", f"Observed interval is {minutes:.0f} minutes; expected about {interval_min} minutes.")

    for col, (low, high) in CHANNELS.items():
        if col not in df.columns:
            continue
        invalid = df[col].notna() & ((df[col] < low) | (df[col] > high))
        if invalid.any():
            bad = df.loc[invalid, "timestamp_utc"]
            add_flag(flags, station_id, col, bad.min(), bad.max(),
                     "Physically implausible value", "exclude",
                     f"{int(invalid.sum())} value(s) outside broad screening range {low} to {high}; verify sensor and units.")

        missing = df[col].isna()
        if missing.mean() > 0.01:
            times = df.loc[missing, "timestamp_utc"]
            add_flag(flags, station_id, col, times.min(), times.max(),
                     "Missing channel readings", "exclude",
                     f"{missing.sum()} of {len(df)} records ({missing.mean()*100:.1f}%) are missing; do not impute without evidence.")

        # Detect long repeated values, excluding rain and rounded direction.
        if col in df.columns and len(df) >= 12:
            valid = df[col].notna()
            same = df[col].eq(df[col].shift()) & valid & valid.shift(fill_value=False)
            # Group consecutive repeated readings; require at least 12 records (2 hours at 10-min interval).
            group = (~same).cumsum()
            run_lengths = same.groupby(group).transform("size")
            repeated = same & (run_lengths >= 12)
            if repeated.any():
                times = df.loc[repeated, "timestamp_utc"]
                add_flag(flags, station_id, col, times.min(), times.max(),
                         "Possible sensor flatline", "keep",
                         f"Repeated identical values for at least 12 consecutive records; could be a stable condition, so retain pending inspection.")

    # Abrupt changes are flagged as review items, not automatically declared faulty.
    for col, threshold in {"temp_c": 12, "pressure_hpa": 8, "wind_kmh": 80, "ghi_wm2": 900}.items():
        if col in df.columns:
            change = df[col].diff().abs()
            unusual = change > threshold
            if unusual.any():
                times = df.loc[unusual, "timestamp_utc"]
                add_flag(flags, station_id, col, times.min(), times.max(),
                         "Large one-interval change", "keep",
                         f"Change exceeded a broad review threshold of {threshold}; weather can change rapidly, so inspect context before excluding.")

    completeness = 1 - df[list(c for c in CHANNELS if c in df.columns)].isna().mean().mean()
    missing_pct = round((1 - completeness) * 100, 2)
    status = "Review required" if flags else "No screening flags"
    return flags, {"records": len(df), "missing_pct": missing_pct, "status": status}

def parse_gps(gps_path, station_id, station_row):
    flags = []
    if not gps_path.exists():
        add_flag(flags, station_id, "metadata", None, None, "GPS file missing",
                 "keep", "No GPS file was supplied; station CSV data can still be assessed.")
        return flags, 0

    lines = gps_path.read_text(encoding="utf-8", errors="replace").splitlines()
    valid_sentences = 0
    invalid_fixes = 0
    for line in lines:
        if "," not in line:
            continue
        logger_time, sentence = line.split(",", 1)
        if sentence.startswith("$GPRMC"):
            parts = sentence.split("*")[0].split(",")
            if len(parts) > 2:
                valid_sentences += 1
                if parts[2] != "A":
                    invalid_fixes += 1
    if invalid_fixes:
        add_flag(flags, station_id, "metadata", None, None, "GPS reports invalid navigation fixes",
                 "keep", f"{invalid_fixes} GPRMC sentence(s) had status other than A; review GPS reliability.")
    if valid_sentences == 0:
        add_flag(flags, station_id, "metadata", None, None, "No valid GPRMC sentences found",
                 "keep", "GPS file could not provide valid RMC navigation records.")
    return flags, valid_sentences

def read_maintenance(pack):
    path = pack / "maintenance_log.md"
    if not path.exists():
        return "No maintenance log supplied."
    return path.read_text(encoding="utf-8", errors="replace")

def create_report(summary, station_details, maintenance, flags_df, output):
    total_records = sum(x["records"] for x in station_details.values())
    flagged_count = len(flags_df)
    rows = []
    for sid, info in station_details.items():
        rows.append(
            f"<tr><td>{html.escape(sid)}</td><td>{info['records']:,}</td>"
            f"<td>{info['missing_pct']:.2f}%</td><td>{html.escape(info['status'])}</td></tr>"
        )
    flag_rows = []
    for _, r in flags_df.head(30).iterrows():
        flag_rows.append("<tr>" + "".join(
            f"<td>{html.escape(str(r[c]))}</td>" for c in REQUIRED_COLUMNS
        ) + "</tr>")
    maintenance_html = "<pre>" + html.escape(maintenance) + "</pre>"
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Weather Network Health Report</title>
<style>
body{{font-family:Arial,sans-serif;color:#172033;margin:32px;line-height:1.45}}
h1{{margin-bottom:4px}} .sub{{color:#526078}} .cards{{display:flex;gap:12px;flex-wrap:wrap}}
.card{{border:1px solid #d8dee9;border-radius:10px;padding:14px;min-width:150px}}
.num{{font-size:25px;font-weight:bold}} table{{border-collapse:collapse;width:100%;font-size:12px;margin:12px 0 24px}}
th,td{{border:1px solid #d8dee9;padding:7px;text-align:left}} th{{background:#edf1f6}}
.note{{background:#f4f6f9;padding:12px;border-left:4px solid #64748b}}
pre{{white-space:pre-wrap;font-size:12px}} footer{{margin-top:28px;color:#667085;font-size:11px}}
@media print{{body{{margin:15mm}} .card{{break-inside:avoid}}}}
</style></head><body>
<h1>Weather Network Health Report</h1>
<div class="sub">Ridgeline Schools Weather Network · Data quality screening</div>
<div class="cards">
<div class="card"><div class="num">{len(station_details)}</div>Stations assessed</div>
<div class="card"><div class="num">{total_records:,}</div>Weather records</div>
<div class="card"><div class="num">{flagged_count}</div>Screening flags</div>
</div>
<h2>What the coordinator needs to know</h2>
<div class="note">
This report is an initial automated screening, not a certification of sensor accuracy.
Readings marked <b>keep</b> are unusual but should remain available pending human review.
Readings marked <b>exclude</b> should not be used for the affected channel/time without investigation.
The checker does not silently alter original measurements.
</div>
<h2>Station overview</h2>
<table><thead><tr><th>Station</th><th>Records</th><th>Missing readings</th><th>Screening status</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h2>Flags requiring attention</h2>
<table><thead><tr>{''.join(f'<th>{c}</th>' for c in REQUIRED_COLUMNS)}</tr></thead>
<tbody>{''.join(flag_rows) if flag_rows else '<tr><td colspan="7">No flags generated.</td></tr>'}</tbody></table>
<p><b>Important:</b> The technician visit should be selected after reviewing the flags alongside maintenance notes and the likely effect on the climate summary. Do not choose a station solely because it has the largest number of flags.</p>
<h2>Maintenance notes supplied with the pack</h2>
{maintenance_html}
<footer>Generated by the Aeron Weather Network Data Quality Checker. Review all findings before operational decisions.</footer>
</body></html>"""
    output.write_text(doc, encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description="Screen a weather-station data pack.")
    parser.add_argument("data_folder", help="Folder containing data/, gps/, stations.csv")
    args = parser.parse_args()
    pack = Path(args.data_folder)
    data_dir = pack / "data"
    gps_dir = pack / "gps"
    stations_file = pack / "stations.csv"
    if not data_dir.is_dir() or not stations_file.exists():
        raise SystemExit("Error: expected data/ folder and stations.csv inside the data-pack folder.")

    stations = pd.read_csv(stations_file)
    if "station_id" not in stations.columns:
        raise SystemExit("Error: stations.csv must contain station_id.")
    flags = []
    details = {}
    for _, station in stations.iterrows():
        sid = str(station["station_id"])
        interval = int(station.get("logger_interval_min", 10))
        csv_path = data_dir / f"{sid}.csv"
        if not csv_path.exists():
            add_flag(flags, sid, "all", None, None, "Station data file missing",
                     "exclude", f"Expected file {csv_path.name} was not found.")
            details[sid] = {"records": 0, "missing_pct": 100.0, "status": "Data file missing"}
            continue
        try:
            df = load_station_file(csv_path)
            station_flags, info = analyze_station(sid, df, interval)
            flags.extend(station_flags)
            details[sid] = info
        except Exception as exc:
            add_flag(flags, sid, "all", None, None, "Could not read station file",
                     "exclude", f"Reader error: {type(exc).__name__}: {exc}")
            details[sid] = {"records": 0, "missing_pct": 100.0, "status": "Read error"}
        gps_flags, _ = parse_gps(gps_dir / f"{sid}.nmea", sid, station)
        flags.extend(gps_flags)

    flags_df = pd.DataFrame(flags, columns=REQUIRED_COLUMNS)
    flags_df.to_csv("flags.csv", index=False)
    maintenance = read_maintenance(pack)
    create_report({}, details, maintenance, flags_df, Path("report.html"))
    print(f"Processed {len(stations)} station(s).")
    print(f"Created flags.csv with {len(flags_df)} flag(s).")
    print("Created report.html.")
    print("Review flags and maintenance notes before deciding which data to exclude.")

if __name__ == "__main__":
    main()
