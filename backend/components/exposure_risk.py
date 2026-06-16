"""
Component 1 — Exposure Risk Scoring Engine (User Level)
Execution order: runs SECOND, after Component 3.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import LeaveOneOut
from sklearn.metrics import accuracy_score, confusion_matrix
from data_loader import load_mobility, load_contact_tracing

# Hard EDA constants from build spec — do not change
STAT_THRESHOLD = 2129.74   # mean + 2*std of daily_exposure across active users
Q75_THRESHOLD  = 394.91    # 75th percentile of daily_exposure across active users

RISK_FEATURES = ["exposure_score", "daily_exposure", "total_detections", "close_contacts"]


def assign_risk_tier(row) -> str:
    if row["daily_exposure"] > STAT_THRESHOLD:
        return "CRITICAL"
    elif row["daily_exposure"] >= Q75_THRESHOLD:
        return "HIGH"
    elif row["daily_exposure"] > 0:
        return "MODERATE"
    else:
        return "LOW"


def run_exposure_risk() -> dict:
    df_mob = load_mobility()
    df_ct  = load_contact_tracing()

    # ── Step 1: Per-user feature extraction ───────────────────────────────────
    user_profile = (
        df_mob.groupby("user_id")
        .agg(
            exposure_score=("exposure_score", "max"),
            daily_exposure=("daily_exposure", "max"),
            total_detections=("total_detections", "max"),
            close_contacts=("close_contacts", "max"),
            active_days=("date", "nunique"),
            total_pings=("user_id", "count"),
            geo4=("geo4", lambda x: x.mode()[0] if len(x) > 0 else None),
            latitude=("latitude", "mean"),
            longitude=("longitude", "mean"),
        )
        .reset_index()
    )

    # Split active (exposure_score > 0) vs inactive
    active   = user_profile[user_profile["exposure_score"] > 0].copy()
    inactive = user_profile[user_profile["exposure_score"] == 0].copy()

    # ── Step 2: Risk tier assignment ──────────────────────────────────────────
    active["risk_tier"]   = active.apply(assign_risk_tier, axis=1)
    inactive["risk_tier"] = "LOW"

    # ── Step 3: IsolationForest anomaly detection on active users ─────────────
    X = active[RISK_FEATURES].fillna(0).values
    X_scaled = StandardScaler().fit_transform(X)

    iso = IsolationForest(contamination=0.1, random_state=42)
    active["anomaly_flag"]  = iso.fit_predict(X_scaled)
    active["anomaly_score"] = iso.score_samples(X_scaled)

    inactive["anomaly_flag"]  = 1
    inactive["anomaly_score"] = 0.0

    # ── Step 4: Early-activity LOO-CV logistic classifier ─────────────────────
    # Predict final risk_tier from first 3 active days of daily_exposure
    loo_result = _run_loo_cv(df_mob, active)

    # ── Step 5: Regional exposure profile per geo4 zone ───────────────────────
    zone_exposure = (
        active.groupby("geo4")
        .agg(
            user_count=("user_id", "nunique"),
            max_daily_exposure=("daily_exposure", "max"),
            avg_exposure_score=("exposure_score", "mean"),
            total_close_contacts=("close_contacts", "sum"),
            ping_count=("total_pings", "sum"),
        )
        .reset_index()
    )

    # Exposure sub-score: max_daily_exp * 0.7 + ping_rate * 0.3 → normalise 0–100
    zone_exposure["exposure_raw"] = (
        zone_exposure["max_daily_exposure"] * 0.7
        + zone_exposure["ping_count"] / zone_exposure["ping_count"].max() * 100 * 0.3
    )
    emax = zone_exposure["exposure_raw"].max()
    zone_exposure["exposure_score_zone"] = (
        (zone_exposure["exposure_raw"] / emax * 100).round(2) if emax > 0 else 0.0
    )

    # ── Merge all users ────────────────────────────────────────────────────────
    all_users = pd.concat([active, inactive], ignore_index=True)

    # ── User-level alerts ──────────────────────────────────────────────────────
    user_alerts = []
    for _, row in all_users[all_users["risk_tier"].isin(["CRITICAL", "HIGH"])].iterrows():
        if row["risk_tier"] == "CRITICAL":
            severity = "CRITICAL"
            action   = "Immediate contact tracing and isolation required"
        else:
            severity = "HIGH"
            action   = "Prioritise for health monitoring and voluntary testing"
        user_alerts.append({
            "alert_type": "Exposure Risk",
            "severity": severity,
            "entity_id": row["user_id"],
            "entity_type": "user",
            "description": (
                f"User {row['user_id']}: daily_exp={row['daily_exposure']:.1f}, "
                f"tier={row['risk_tier']}, anomaly={row['anomaly_flag']}"
            ),
            "recommended_action": action,
            "geo4": row.get("geo4"),
        })

    return {
        "user_profiles": all_users,
        "active_users": active,
        "zone_exposure": zone_exposure,
        "user_alerts": user_alerts,
        "loo_result": loo_result,
        "iso_model": iso,
    }


def _run_loo_cv(df_mob: pd.DataFrame, active: pd.DataFrame) -> dict:
    """
    Early-activity classifier: use first-3-day daily_exposure stats to predict
    final risk tier (HIGH/CRITICAL vs MODERATE) via LogisticRegression with LOO-CV.
    """
    # Build per-user first-3-day feature
    records = []
    for uid, grp in df_mob.groupby("user_id"):
        if uid not in active["user_id"].values:
            continue
        grp_sorted = grp.sort_values("date")
        first3 = grp_sorted.head(3)
        records.append({
            "user_id": uid,
            "early_max_exp": first3["daily_exposure"].max(),
            "early_mean_exp": first3["daily_exposure"].mean(),
            "early_close_contacts": first3["close_contacts"].max(),
        })

    early_df = pd.DataFrame(records).merge(
        active[["user_id", "risk_tier"]], on="user_id", how="left"
    )
    early_df = early_df.dropna(subset=["risk_tier"])

    # Binary label: 1 = HIGH or CRITICAL, 0 = MODERATE
    early_df["label"] = (early_df["risk_tier"].isin(["HIGH", "CRITICAL"])).astype(int)

    if len(early_df) < 5:
        return {"accuracy": None, "n_samples": len(early_df), "confusion_matrix": [], "labels": []}

    X = StandardScaler().fit_transform(
        early_df[["early_max_exp", "early_mean_exp", "early_close_contacts"]].fillna(0)
    )
    y = early_df["label"].values

    loo = LeaveOneOut()
    clf = LogisticRegression(max_iter=1000, random_state=42)
    preds = []
    for train_idx, test_idx in loo.split(X):
        clf.fit(X[train_idx], y[train_idx])
        preds.append(clf.predict(X[test_idx])[0])

    acc = accuracy_score(y, preds)
    cm  = confusion_matrix(y, preds).tolist()

    return {
        "accuracy": round(acc, 4),
        "n_samples": len(early_df),
        "confusion_matrix": cm,
        "labels": ["MODERATE", "HIGH/CRITICAL"],
    }
