import os
import pandas as pd
import numpy as np
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", r"C:\Users\Godbless\Downloads"))

CONTACT_TRACING_PATH = DATA_DIR / "contact_tracing.csv"
MOBILITY_PATH        = DATA_DIR / "mobility.csv"
VITALS_PATH          = DATA_DIR / "vitals.csv"

_cache: dict = {}


def load_contact_tracing() -> pd.DataFrame:
    if "ct" in _cache:
        return _cache["ct"]

    df = pd.read_csv(CONTACT_TRACING_PATH, low_memory=False)
    df.columns = df.columns.str.strip().str.lower()

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["rssi"] = pd.to_numeric(df["rssi"], errors="coerce")
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")

    # geo4 prefix for cross-file joins
    df["geo4"] = df["geohash"].str[:4]
    df["geo5"] = df["geohash"].str[:5]

    # Only close / very close for network & scoring
    df["is_close"] = df["proximity"].isin(["close", "very close"])

    _cache["ct"] = df
    return df


def load_mobility() -> pd.DataFrame:
    if "mob" in _cache:
        return _cache["mob"]

    df = pd.read_csv(MOBILITY_PATH, low_memory=False)
    df.columns = df.columns.str.strip().str.lower()

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["exposure_score"]  = pd.to_numeric(df["exposure_score"],  errors="coerce").fillna(0)
    df["daily_exposure"]  = pd.to_numeric(df["daily_exposure"],  errors="coerce").fillna(0)
    df["total_detections"]= pd.to_numeric(df["total_detections"],errors="coerce").fillna(0)
    df["close_contacts"]  = pd.to_numeric(df["close_contacts"],  errors="coerce").fillna(0)
    df["latitude"]  = pd.to_numeric(df["latitude"],  errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")

    df["geo4"] = df["geohash"].str[:4]
    df["geo5"] = df["geohash"].str[:5]

    # has_contact is a geographic marker ONLY — never use as risk feature
    _cache["mob"] = df
    return df


def load_vitals() -> pd.DataFrame:
    if "vit" in _cache:
        return _cache["vit"]

    df = pd.read_csv(VITALS_PATH, low_memory=False)
    df.columns = df.columns.str.strip().str.lower()

    df["temperature"] = pd.to_numeric(df["temperature"], errors="coerce")
    df["heartbeat"]   = pd.to_numeric(df["heartbeat"],   errors="coerce")
    df["battery"]     = pd.to_numeric(df["battery"],     errors="coerce")
    df["latitude"]    = pd.to_numeric(df["latitude"],    errors="coerce")
    df["longitude"]   = pd.to_numeric(df["longitude"],   errors="coerce")

    df["geo4"] = df["geohash"].str[:4]
    df["geo5"] = df["geohash"].str[:5]

    # Derived columns
    df["is_fever"]          = df["temp_status"].str.lower() == "high"
    df["is_high_hr"]        = df["hr_status"].str.lower()  == "high"
    df["dual_anomaly"]      = df["is_fever"] & df["is_high_hr"]
    df["estimated_core_temp"] = df["temperature"] + 1.5

    _cache["vit"] = df
    return df


def clear_cache():
    _cache.clear()


def get_geo_centroid(df: pd.DataFrame, geo4: str) -> tuple[float, float]:
    sub = df[df["geo4"] == geo4].dropna(subset=["latitude", "longitude"])
    if sub.empty:
        return (0.0, 0.0)
    return (sub["latitude"].mean(), sub["longitude"].mean())
