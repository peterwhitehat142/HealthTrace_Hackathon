"""
Component 3 — Fever & Vitals Anomaly Detector
Execution order: runs FIRST, its zone-level vitals_score feeds Component 2.
"""

import numpy as np
import pandas as pd
from sklearn.neighbors import LocalOutlierFactor
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from data_loader import load_vitals, get_geo_centroid


CLUSTER_NAMES = {0: "Low Temp Profile", 1: "Normal Profile", 2: "Elevated Temp Profile"}


def run_vitals_anomaly() -> dict:
    df = load_vitals()

    # ── Per-device LOF anomaly detection ──────────────────────────────────────
    lof_results: dict[str, np.ndarray] = {}
    for device_id, grp in df.groupby("device_id"):
        if len(grp) < 5:
            lof_results[device_id] = np.ones(len(grp))   # not enough data → mark normal
            continue
        feats = grp[["temperature", "heartbeat"]].fillna(0).values
        lof = LocalOutlierFactor(n_neighbors=min(5, len(grp) - 1), contamination="auto")
        lof_results[device_id] = lof.fit_predict(feats)   # -1 = outlier, 1 = inlier

    df["lof_label"] = df.apply(
        lambda row: lof_results[row["device_id"]][
            df[df["device_id"] == row["device_id"]].index.get_loc(row.name)
        ],
        axis=1,
    )

    # ── KMeans-3 device clustering ─────────────────────────────────────────────
    device_feats = (
        df.groupby("device_id")
        .agg(avg_temp=("temperature", "mean"), avg_hr=("heartbeat", "mean"))
        .fillna(0)
        .reset_index()
    )
    scaler = StandardScaler()
    X_cluster = scaler.fit_transform(device_feats[["avg_temp", "avg_hr"]])
    km = KMeans(n_clusters=3, random_state=42, n_init=10)
    device_feats["cluster_label"] = km.fit_predict(X_cluster)

    # Assign meaningful names: lowest avg_temp cluster → "Low Temp Profile", etc.
    cluster_means = device_feats.groupby("cluster_label")["avg_temp"].mean().sort_values()
    label_map = {
        cluster_means.index[0]: 0,   # 0 = Low
        cluster_means.index[1]: 1,   # 1 = Normal
        cluster_means.index[2]: 2,   # 2 = Elevated
    }
    device_feats["cluster_label"] = device_feats["cluster_label"].map(label_map)

    # ── Per-device profile aggregation ────────────────────────────────────────
    lof_agg = (
        df.groupby("device_id")["lof_label"]
        .apply(lambda x: (x == -1).sum())
        .rename("lof_anomaly_count")
        .reset_index()
    )

    profile = (
        df.groupby("device_id")
        .agg(
            avg_temp=("temperature", "mean"),
            max_temp=("temperature", "max"),
            avg_hr=("heartbeat", "mean"),
            max_hr=("heartbeat", "max"),
            fever_count=("is_fever", "sum"),
            high_hr_count=("is_high_hr", "sum"),
            dual_anomaly_count=("dual_anomaly", "sum"),
            battery_avg=("battery", "mean"),
            geo4=("geo4", lambda x: x.mode()[0] if len(x) > 0 else None),
            latitude=("latitude", "mean"),
            longitude=("longitude", "mean"),
        )
        .reset_index()
    )
    profile = profile.merge(device_feats[["device_id", "cluster_label"]], on="device_id", how="left")
    profile = profile.merge(lof_agg, on="device_id", how="left")
    profile["lof_anomaly_count"] = profile["lof_anomaly_count"].fillna(0).astype(int)
    profile["cluster_name"] = profile["cluster_label"].map(CLUSTER_NAMES).fillna("Normal Profile")

    # ── Alert generation ───────────────────────────────────────────────────────
    def _classify_alert(row):
        if row["dual_anomaly_count"] > 0:
            return True, "CRITICAL", "Isolate device user immediately and notify health response team"
        elif row["fever_count"] > 2:
            return True, "HIGH", "Flag user for follow-up fever screening"
        elif row["high_hr_count"] > 2:
            return True, "HIGH", "Monitor for cardiac stress; recommend medical assessment"
        elif row["lof_anomaly_count"] > 0:
            return True, "MEDIUM", "Unusual vitals pattern detected; recommend re-screening"
        return False, None, None

    alerts_list = []
    for _, row in profile.iterrows():
        flagged, severity, action = _classify_alert(row)
        profile.loc[profile["device_id"] == row["device_id"], "alert"] = flagged
        profile.loc[profile["device_id"] == row["device_id"], "alert_severity"] = severity
        profile.loc[profile["device_id"] == row["device_id"], "recommended_action"] = action
        if flagged:
            alerts_list.append({
                "alert_type": "Vitals Anomaly",
                "severity": severity,
                "entity_id": row["device_id"],
                "entity_type": "device",
                "description": (
                    f"Device {row['device_id']}: fever={int(row['fever_count'])}, "
                    f"high_hr={int(row['high_hr_count'])}, dual={int(row['dual_anomaly_count'])}"
                ),
                "recommended_action": action,
                "geo4": row.get("geo4"),
            })

    # ── Zone-level vitals sub-score (feeds Component 2) ───────────────────────
    vit_zone = (
        df.groupby("geo4")
        .agg(
            fever_count=("is_fever", "sum"),
            high_hr_count=("is_high_hr", "sum"),
            dual_count=("dual_anomaly", "sum"),
            device_count=("device_id", "nunique"),
            latitude=("latitude", "mean"),
            longitude=("longitude", "mean"),
        )
        .reset_index()
    )
    # Dual anomaly carries 3x weight
    vit_zone["vitals_raw"] = (
        vit_zone["fever_count"]
        + vit_zone["high_hr_count"]
        + vit_zone["dual_count"] * 3
    )
    # Normalise to 0–100
    vmax = vit_zone["vitals_raw"].max()
    vit_zone["vitals_score"] = (
        (vit_zone["vitals_raw"] / vmax * 100).round(2) if vmax > 0 else 0.0
    )

    return {
        "device_profiles": profile,
        "vitals_alerts": alerts_list,
        "zone_vitals": vit_zone[["geo4", "vitals_score", "dual_count", "device_count",
                                  "fever_count", "high_hr_count", "latitude", "longitude"]],
        "raw_df": df,
    }
