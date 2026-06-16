"""
Component 2 — Outbreak Zone Detector (Event Level)
Execution order: runs LAST — consumes outputs from Component 1 and Component 3.
Cross-file bridge: geo4 geohash prefix ONLY (no date joins across files).
"""

import numpy as np
import pandas as pd
import networkx as nx
from sklearn.preprocessing import MinMaxScaler
from data_loader import load_contact_tracing

# Sub-score weights from build spec
WEIGHTS = {
    "contact_score":  0.35,
    "exposure_score": 0.30,
    "vitals_score":   0.35,
}

# R0 seed user from EDA
R0_SEED = "U073"


def zone_alert_tier(score: float, dual_count: int) -> str:
    if dual_count > 0 and score > 50:
        return "RED"
    elif score > 65:
        return "RED"
    elif score > 40:
        return "AMBER"
    elif score > 15:
        return "YELLOW"
    else:
        return "GREEN"


def run_outbreak_zone(
    zone_exposure: pd.DataFrame,   # from Component 1
    zone_vitals:   pd.DataFrame,   # from Component 3
) -> dict:
    df_ct = load_contact_tracing()

    # ── Contact density sub-score (close + very close only) ───────────────────
    close_ct = df_ct[df_ct["is_close"]]
    contact_zone = (
        close_ct.groupby("geo4")
        .agg(
            close_pings=("user_id", "count"),
            unique_users=("user_id", "nunique"),
            latitude=("latitude", "mean"),
            longitude=("longitude", "mean"),
        )
        .reset_index()
    )
    cmax = contact_zone["close_pings"].max()
    contact_zone["contact_score"] = (
        (contact_zone["close_pings"] / cmax * 100).round(2) if cmax > 0 else 0.0
    )

    # ── Merge all three sub-scores on geo4 ────────────────────────────────────
    zone_risk = contact_zone.merge(
        zone_exposure[["geo4", "exposure_score_zone"]].rename(
            columns={"exposure_score_zone": "exposure_score"}
        ),
        on="geo4", how="outer"
    ).merge(
        zone_vitals[["geo4", "vitals_score", "dual_count", "device_count",
                     "fever_count", "high_hr_count"]],
        on="geo4", how="outer"
    )

    # Fill lat/lon from vitals or mobility where contact data is missing
    vit_geo = zone_vitals[["geo4", "latitude", "longitude"]].dropna()
    for idx, row in zone_risk[zone_risk["latitude"].isna()].iterrows():
        match = vit_geo[vit_geo["geo4"] == row["geo4"]]
        if not match.empty:
            zone_risk.at[idx, "latitude"]  = match.iloc[0]["latitude"]
            zone_risk.at[idx, "longitude"] = match.iloc[0]["longitude"]

    zone_risk = zone_risk.fillna(0)

    # ── Normalise all sub-scores to 0–100 with MinMaxScaler ──────────────────
    scaler = MinMaxScaler(feature_range=(0, 100))
    for col in ["contact_score", "exposure_score", "vitals_score"]:
        vals = zone_risk[col].values.reshape(-1, 1)
        zone_risk[col] = scaler.fit_transform(vals).flatten().round(2)

    # ── Weighted composite risk ────────────────────────────────────────────────
    zone_risk["composite_risk"] = (
        zone_risk["contact_score"]  * WEIGHTS["contact_score"]
        + zone_risk["exposure_score"] * WEIGHTS["exposure_score"]
        + zone_risk["vitals_score"]   * WEIGHTS["vitals_score"]
    ).round(2)

    # ── Alert tier ─────────────────────────────────────────────────────────────
    zone_risk["alert_tier"] = zone_risk.apply(
        lambda r: zone_alert_tier(r["composite_risk"], int(r["dual_count"])),
        axis=1,
    )

    # ── Add user counts from exposure data ────────────────────────────────────
    if "user_count" in zone_exposure.columns:
        zone_risk = zone_risk.merge(
            zone_exposure[["geo4", "user_count"]], on="geo4", how="left"
        )
    else:
        zone_risk["user_count"] = 0
    zone_risk["user_count"] = zone_risk["user_count"].fillna(0).astype(int)
    zone_risk["device_count"] = zone_risk["device_count"].fillna(0).astype(int)

    # ── Zone alerts ────────────────────────────────────────────────────────────
    zone_alerts = []
    for _, row in zone_risk[zone_risk["alert_tier"].isin(["RED", "AMBER"])].iterrows():
        severity = "CRITICAL" if row["alert_tier"] == "RED" else "HIGH"
        zone_alerts.append({
            "alert_type": "Zone Outbreak Risk",
            "severity": severity,
            "entity_id": row["geo4"],
            "entity_type": "zone",
            "description": (
                f"Zone {row['geo4']}: composite_risk={row['composite_risk']:.1f}, "
                f"tier={row['alert_tier']}, dual_anomaly_devices={int(row['dual_count'])}"
            ),
            "recommended_action": (
                "Deploy rapid response team and enforce movement restrictions"
                if row["alert_tier"] == "RED"
                else "Increase surveillance and activate community health workers"
            ),
            "geo4": row["geo4"],
        })

    # ── Contact network graph (close + very close edges only) ─────────────────
    network_result = _build_contact_network(df_ct, zone_risk)

    return {
        "zone_risk": zone_risk,
        "zone_alerts": zone_alerts,
        "network": network_result,
    }


def _build_contact_network(df_ct: pd.DataFrame, zone_risk: pd.DataFrame) -> dict:
    """
    Build a user-user contact graph from close/very-close Bluetooth detections.

    Step 1: Build bipartite graph  user_id ↔ mac_XXXXX
    Step 2: Project to user-user graph — two users who detected the same MAC
            were co-located and are therefore linked.
    Step 3: Augment with geo5+date co-presence edges when the projection is sparse.
    """
    from networkx.algorithms.bipartite import weighted_projected_graph

    close_ct = df_ct[df_ct["is_close"]].copy()

    if close_ct.empty:
        return {
            "nodes": [], "edges": [], "superspreaders": [],
            "r0_seed": R0_SEED, "r0_hop1": 0, "r0_hop2": 0,
        }

    # ── Step 1: Bipartite graph user ↔ mac ────────────────────────────────────
    G_bi = nx.Graph()
    for uid in close_ct["user_id"].unique():
        G_bi.add_node(uid, bipartite=0)

    per_edge = (
        close_ct.groupby(["user_id", "mac"])
        .agg(
            weight=("rssi", "count"),
            rssi_avg=("rssi", "mean"),
            proximity=("proximity", lambda x: x.mode()[0]),
        )
        .reset_index()
    )
    for _, row in per_edge.iterrows():
        mac_node = f"mac_{row['mac']}"
        if mac_node not in G_bi:
            G_bi.add_node(mac_node, bipartite=1)
        G_bi.add_edge(
            row["user_id"], mac_node,
            weight=int(row["weight"]),
            rssi_avg=float(row["rssi_avg"]),
            proximity=str(row["proximity"]),
        )

    user_nodes_set = {n for n, d in G_bi.nodes(data=True) if d.get("bipartite") == 0}

    # ── Step 2: Project to user-user graph ────────────────────────────────────
    try:
        G = weighted_projected_graph(G_bi, user_nodes_set)
    except Exception:
        G = nx.Graph()
        for uid in user_nodes_set:
            G.add_node(uid)

    # ── Step 3: Augment with geo5 co-presence if graph is still sparse ────────
    if G.number_of_edges() < max(3, len(user_nodes_set) // 3):
        _augment_colocation(G, close_ct)

    # Ensure every user who appears in close_ct is a node
    for uid in close_ct["user_id"].unique():
        if uid not in G:
            G.add_node(uid)

    # ── Centrality on the user-user graph ─────────────────────────────────────
    dc = nx.degree_centrality(G)
    bc = nx.betweenness_centrality(G, normalized=True)
    cc = nx.closeness_centrality(G)

    dc_values = sorted(dc.values(), reverse=True)
    threshold = dc_values[max(0, len(dc_values) // 10 - 1)] if dc_values else 0
    superspreaders = [n for n, v in dc.items() if v >= threshold and v > 0][:10]

    # ── Transmission chain from seed U073 ─────────────────────────────────────
    r0_hop1, r0_hop2 = 0, 0
    if R0_SEED in G:
        hop1 = set(G.neighbors(R0_SEED))
        r0_hop1 = len(hop1)
        hop2 = set()
        for n in hop1:
            hop2.update(G.neighbors(n))
        hop2 -= hop1
        hop2.discard(R0_SEED)
        r0_hop2 = len(hop2)

    # ── Nodes output ──────────────────────────────────────────────────────────
    nodes_out = [
        {
            "user_id": uid,
            "degree_centrality":     round(dc.get(uid, 0), 4),
            "betweenness_centrality": round(bc.get(uid, 0), 4),
            "closeness_centrality":  round(cc.get(uid, 0), 4),
            "risk_tier":             "UNKNOWN",
            "is_superspreader":      uid in superspreaders,
        }
        for uid in G.nodes()
    ]

    # ── Edges output — enrich with RSSI from shared-mac paths ─────────────────
    edges_out = []
    for u, v, data in G.edges(data=True):
        u_nbrs = set(G_bi.neighbors(u)) if u in G_bi else set()
        v_nbrs = set(G_bi.neighbors(v)) if v in G_bi else set()
        shared = u_nbrs & v_nbrs  # shared mac neighbours = shared co-location events

        if shared:
            rssi_vals, prox_vals = [], []
            for mac_node in shared:
                eu = G_bi.get_edge_data(u, mac_node, {})
                ev = G_bi.get_edge_data(v, mac_node, {})
                for ed in (eu, ev):
                    if ed.get("rssi_avg") is not None:
                        rssi_vals.append(ed["rssi_avg"])
                    if ed.get("proximity"):
                        prox_vals.append(ed["proximity"])
            rssi_avg = round(float(np.mean(rssi_vals)), 1) if rssi_vals else None
            prox     = pd.Series(prox_vals).mode()[0] if prox_vals else "close"
        else:
            # Co-location fallback edge — use stored attributes
            rssi_avg = data.get("rssi_avg")
            prox     = data.get("proximity", "close")

        edges_out.append({
            "source":          u,
            "target":          v,
            "proximity":       str(prox),
            "weight":          int(data.get("weight", 1)),
            "rssi_avg":        rssi_avg,
            "shared_contacts": len(shared),
        })

    return {
        "nodes":         nodes_out,
        "edges":         edges_out,
        "superspreaders": superspreaders,
        "r0_seed":       R0_SEED,
        "r0_hop1":       r0_hop1,
        "r0_hop2":       r0_hop2,
    }


def _augment_colocation(G: nx.Graph, close_ct: pd.DataFrame) -> None:
    """Add geo5+date co-presence edges for user pairs not yet connected."""
    if "geo5" not in close_ct.columns:
        return
    daily = close_ct[["user_id", "geo5", "date", "rssi"]].copy()
    daily["date_str"] = daily["date"].dt.date.astype(str)

    pairs = daily.merge(
        daily[["user_id", "geo5", "date_str"]].rename(columns={"user_id": "user_id_b"}),
        on=["geo5", "date_str"],
    )
    pairs = pairs[pairs["user_id"] < pairs["user_id_b"]]
    if pairs.empty:
        return

    agg = (
        pairs.groupby(["user_id", "user_id_b"])
        .agg(weight=("user_id", "count"), rssi_avg=("rssi", "mean"))
        .reset_index()
    )
    for _, row in agg.iterrows():
        u, v = row["user_id"], row["user_id_b"]
        if not G.has_edge(u, v):
            G.add_edge(
                u, v,
                weight=int(row["weight"]),
                rssi_avg=round(float(row["rssi_avg"]), 1) if pd.notna(row["rssi_avg"]) else None,
                proximity="close",
            )
