"""Presentation helpers for aggregate dashboard values."""
import re

import pandas as pd


def format_percent(value):
    return "Unavailable" if value is None or pd.isna(value) else f"{value:.1%}"


def age_order(value):
    if value is None or pd.isna(value):
        return (1, 0, "")
    match = re.search(r"\d+", str(value))
    return (0, int(match.group()), str(value)) if match else (1, 0, str(value))


def chart_frame(rows, key):
    frame = pd.DataFrame(rows)
    columns = [key, "eligible_encounters", "early_readmission_encounters", "early_readmission_rate"]
    if frame.empty or not set(columns).issubset(frame.columns):
        return pd.DataFrame(columns=columns + ["Readmission (%)"])
    frame = frame[columns].copy()
    if key == "age_band":
        frame = frame.sort_values(key, key=lambda s: s.map(age_order))
    elif key == "length_of_stay_days":
        frame = frame.sort_values(key, key=lambda s: pd.to_numeric(s, errors="coerce"), na_position="last")
    else:
        frame = frame.sort_values(key, na_position="last")
    frame["Readmission (%)"] = pd.to_numeric(frame["early_readmission_rate"], errors="coerce") * 100
    return frame


def display_value(value, kind):
    if value is None or pd.isna(value):
        return "Unavailable"
    if kind == "rate":
        return format_percent(value)
    if kind == "days":
        return f"{value:,.1f} days"
    return f"{int(value):,}"
