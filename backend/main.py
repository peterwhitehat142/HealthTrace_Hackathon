"""
Sentinel Mesh — FastAPI Backend
Startup sequence: Component 3 → Component 1 → Component 2 → cache payload
"""

import os
import asyncio
import json
import random
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from components.vitals_anomaly import run_vitals_anomaly
from components.exposure_risk   import run_exposure_risk
from components.outbreak_zone   import run_outbreak_zone
from evaluation                 import compute_evaluation_metrics
from llm_report                 import generate_situation_report, query_network
from data_loader                import clear_cache
from schemas import (
    SystemStatus, UserRiskProfile, ZoneRisk, DeviceProfile,
    NetworkGraph, NetworkNode, NetworkEdge, AlertItem,
    EvaluationMetrics, SituationReportRequest, SituationReportResponse,
    NetworkQueryRequest, NetworkQueryResponse,
)

# ── Global intelligence cache ─────────────────────────────────────────────────
_intel: dict[str, Any] = {}

# Shared live simulation state — seeded at startup, mutated by device pings and tick events
_sim_state: dict[str, Any] = {}

# Active /ws/live WebSocket connections — receives broadcasts from device pings and sim ticks
_active_ws: list[WebSocket] = []


def _build_intel():
    """Run all three components in correct order and cache results."""
    # Component 3 first — produces zone_vitals for Component 2
    vit_out  = run_vitals_anomaly()

    # Component 1 second — produces zone_exposure for Component 2
    exp_out  = run_exposure_risk()

    # Component 2 last — merges 1 + 3 outputs via geo4
    zone_out = run_outbreak_zone(
        zone_exposure=exp_out["zone_exposure"],
        zone_vitals=vit_out["zone_vitals"],
    )

    # Enrich network nodes with risk tiers
    user_tiers = dict(
        zip(exp_out["user_profiles"]["user_id"], exp_out["user_profiles"]["risk_tier"])
    )
    for node in zone_out["network"]["nodes"]:
        node["risk_tier"] = user_tiers.get(node["user_id"], "UNKNOWN")

    # Evaluation metrics
    eval_metrics = compute_evaluation_metrics(
        active_users=exp_out["active_users"],
        zone_risk=zone_out["zone_risk"],
        loo_result=exp_out["loo_result"],
        network_result=zone_out["network"],
        device_profiles=vit_out["device_profiles"],
    )

    _intel["vitals"]   = vit_out
    _intel["exposure"] = exp_out
    _intel["zones"]    = zone_out
    _intel["eval"]     = eval_metrics
    _intel["loaded_at"] = datetime.now(timezone.utc).isoformat()


def _init_sim_state() -> None:
    """Seed the global simulation state from the intelligence cache."""
    real_net = _intel["zones"]["network"]
    exp_df   = _intel["exposure"]["user_profiles"]
    vit_df   = _intel["vitals"]["device_profiles"]

    nodes: list[dict] = [
        {
            "user_id":          n["user_id"],
            "risk_tier":        n.get("risk_tier", "LOW"),
            "is_superspreader": bool(n.get("is_superspreader", False)),
        }
        for n in real_net["nodes"]
    ]
    edges: list[dict] = [
        {
            "source":          e["source"],
            "target":          e["target"],
            "weight":          int(e["weight"]),
            "proximity":       e.get("proximity", "close"),
            "rssi_avg":        float(e["rssi_avg"]) if e.get("rssi_avg") is not None else None,
            "shared_contacts": int(e.get("shared_contacts", 0)),
        }
        for e in real_net["edges"]
    ]
    users: list[dict] = []
    for _, row in exp_df.iterrows():
        lat = row.get("latitude")
        lon = row.get("longitude")
        users.append({
            "user_id":          str(row["user_id"]),
            "exposure_score":   _safe_float(row.get("exposure_score", 0)),
            "daily_exposure":   _safe_float(row.get("daily_exposure", 0)),
            "total_detections": _safe_int(row.get("total_detections", 0)),
            "close_contacts":   _safe_int(row.get("close_contacts", 0)),
            "active_days":      _safe_int(row.get("active_days", 0)),
            "total_pings":      _safe_int(row.get("total_pings", 0)),
            "anomaly_flag":     _safe_int(row.get("anomaly_flag", 1)),
            "anomaly_score":    _safe_float(row.get("anomaly_score", 0)),
            "risk_tier":        str(row.get("risk_tier", "LOW")),
            "geo4":             str(row["geo4"]) if row.get("geo4") else None,
            "latitude":         _safe_float(lat) if (lat == lat) else None,
            "longitude":        _safe_float(lon) if (lon == lon) else None,
        })
    vitals: list[dict] = []
    for _, row in vit_df.iterrows():
        vitals.append({
            "device_id":          str(row["device_id"]),
            "avg_temp":           _safe_float(row.get("avg_temp", 0)),
            "max_temp":           _safe_float(row.get("max_temp", 0)),
            "avg_hr":             _safe_float(row.get("avg_hr", 0)),
            "max_hr":             _safe_float(row.get("max_hr", 0)),
            "fever_count":        _safe_int(row.get("fever_count", 0)),
            "high_hr_count":      _safe_int(row.get("high_hr_count", 0)),
            "dual_anomaly_count": _safe_int(row.get("dual_anomaly_count", 0)),
            "lof_anomaly_count":  _safe_int(row.get("lof_anomaly_count", 0)),
            "cluster_label":      _safe_int(row.get("cluster_label", 1)),
            "cluster_name":       str(row.get("cluster_name", "Normal Profile")),
            "battery_avg":        _safe_float(row.get("battery_avg", 0)),
            "geo4":               str(row["geo4"]) if row.get("geo4") else None,
            "alert":              bool(row.get("alert", False)),
            "alert_severity":     str(row["alert_severity"]) if row.get("alert_severity") else None,
            "recommended_action": str(row["recommended_action"]) if row.get("recommended_action") else None,
        })
    all_alerts: list[dict] = [
        dict(a) for a in (
            _intel["exposure"]["user_alerts"]
            + _intel["vitals"]["vitals_alerts"]
            + _intel["zones"]["zone_alerts"]
        )
    ]
    _sim_state.update({
        "nodes":         nodes,
        "edges":         edges,
        "users":         users,
        "vitals":        vitals,
        "alerts":        all_alerts,
        "anomaly_count": int(_intel["eval"]["isolation_forest_anomaly_count"]),
        "risk_count":    int(exp_df["risk_tier"].isin(["HIGH", "CRITICAL"]).sum()),
        "alert_count":   len(all_alerts),
        # Internal helpers — not serialised in WS payloads
        "_users_map":    {u["user_id"]: u for u in users},
        "_vitals_map":   {v["device_id"]: v for v in vitals},
        "_edge_set":     {(e["source"], e["target"]) for e in edges},
        "_user_ids":     [n["user_id"] for n in nodes],
    })


async def _broadcast(payload: dict) -> None:
    """Push a payload to every active /ws/live client, pruning dead connections."""
    dead: list[WebSocket] = []
    for ws in list(_active_ws):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in _active_ws:
            _active_ws.remove(ws)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _build_intel()
    _init_sim_state()
    yield


app = FastAPI(
    title="Sentinel Mesh API",
    description="AI-Powered Outbreak Intelligence System — Team Sentinel 8, HealthTrace Hackathon",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe_float(v) -> float:
    try:
        f = float(v)
        return 0.0 if (f != f) else f   # NaN check
    except Exception:
        return 0.0


def _safe_int(v) -> int:
    try:
        return int(v)
    except Exception:
        return 0


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/api/status", response_model=SystemStatus)
def get_status():
    exp  = _intel["exposure"]["user_profiles"]
    zones = _intel["zones"]["zone_risk"]
    vit  = _intel["vitals"]["device_profiles"]
    all_alerts = (
        _intel["exposure"]["user_alerts"]
        + _intel["vitals"]["vitals_alerts"]
        + _intel["zones"]["zone_alerts"]
    )

    red_zones   = int((zones["alert_tier"] == "RED").sum())
    amber_zones = int((zones["alert_tier"] == "AMBER").sum())
    dual_devs   = int((vit["dual_anomaly_count"] > 0).sum()) if len(vit) > 0 else 0

    # Overall status: RED if any RED zone or CRITICAL user; AMBER if HIGH risk; else GREEN
    critical_users = int((exp["risk_tier"] == "CRITICAL").sum())
    high_users     = int((exp["risk_tier"] == "HIGH").sum())
    if red_zones > 0 or critical_users > 0:
        overall = "RED"
    elif amber_zones > 0 or high_users > 0:
        overall = "AMBER"
    else:
        overall = "GREEN"

    return SystemStatus(
        overall_status=overall,
        total_users=int(len(exp)),
        active_users=int((exp["exposure_score"] > 0).sum()),
        critical_users=critical_users,
        high_risk_users=high_users,
        red_zones=red_zones,
        amber_zones=amber_zones,
        dual_anomaly_devices=dual_devs,
        total_alerts=len(all_alerts),
        data_sources_loaded=["contact_tracing.csv", "mobility.csv", "vitals.csv"],
    )


@app.get("/api/users", response_model=list[UserRiskProfile])
def get_users():
    df = _intel["exposure"]["user_profiles"]
    results = []
    for _, row in df.iterrows():
        results.append(UserRiskProfile(
            user_id=str(row["user_id"]),
            exposure_score=_safe_float(row.get("exposure_score", 0)),
            daily_exposure=_safe_float(row.get("daily_exposure", 0)),
            total_detections=_safe_int(row.get("total_detections", 0)),
            close_contacts=_safe_int(row.get("close_contacts", 0)),
            active_days=_safe_int(row.get("active_days", 0)),
            total_pings=_safe_int(row.get("total_pings", 0)),
            anomaly_flag=_safe_int(row.get("anomaly_flag", 1)),
            anomaly_score=_safe_float(row.get("anomaly_score", 0)),
            risk_tier=str(row.get("risk_tier", "LOW")),
            geo4=str(row["geo4"]) if row.get("geo4") else None,
            latitude=_safe_float(row.get("latitude")) if row.get("latitude") == row.get("latitude") else None,
            longitude=_safe_float(row.get("longitude")) if row.get("longitude") == row.get("longitude") else None,
        ))
    # Sort: CRITICAL first, then HIGH, MODERATE, LOW
    tier_order = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3}
    results.sort(key=lambda u: (tier_order.get(u.risk_tier, 4), -u.daily_exposure))
    return results


@app.get("/api/zones", response_model=list[ZoneRisk])
def get_zones():
    df = _intel["zones"]["zone_risk"]
    results = []
    for _, row in df.iterrows():
        results.append(ZoneRisk(
            geo4=str(row["geo4"]),
            contact_score=_safe_float(row.get("contact_score", 0)),
            exposure_score=_safe_float(row.get("exposure_score", 0)),
            vitals_score=_safe_float(row.get("vitals_score", 0)),
            composite_risk=_safe_float(row.get("composite_risk", 0)),
            alert_tier=str(row.get("alert_tier", "GREEN")),
            dual_count=_safe_int(row.get("dual_count", 0)),
            user_count=_safe_int(row.get("user_count", 0)),
            device_count=_safe_int(row.get("device_count", 0)),
            latitude=_safe_float(row["latitude"]) if _safe_float(row.get("latitude", 0)) != 0 else None,
            longitude=_safe_float(row["longitude"]) if _safe_float(row.get("longitude", 0)) != 0 else None,
        ))
    results.sort(key=lambda z: -z.composite_risk)
    return results


@app.get("/api/vitals", response_model=list[DeviceProfile])
def get_vitals():
    df = _intel["vitals"]["device_profiles"]
    results = []
    for _, row in df.iterrows():
        results.append(DeviceProfile(
            device_id=str(row["device_id"]),
            avg_temp=_safe_float(row.get("avg_temp", 0)),
            max_temp=_safe_float(row.get("max_temp", 0)),
            avg_hr=_safe_float(row.get("avg_hr", 0)),
            max_hr=_safe_float(row.get("max_hr", 0)),
            fever_count=_safe_int(row.get("fever_count", 0)),
            high_hr_count=_safe_int(row.get("high_hr_count", 0)),
            dual_anomaly_count=_safe_int(row.get("dual_anomaly_count", 0)),
            lof_anomaly_count=_safe_int(row.get("lof_anomaly_count", 0)),
            cluster_label=_safe_int(row.get("cluster_label", 1)),
            cluster_name=str(row.get("cluster_name", "Normal Profile")),
            battery_avg=_safe_float(row.get("battery_avg", 0)),
            geo4=str(row["geo4"]) if row.get("geo4") else None,
            alert=bool(row.get("alert", False)),
            alert_severity=str(row["alert_severity"]) if row.get("alert_severity") else None,
            recommended_action=str(row["recommended_action"]) if row.get("recommended_action") else None,
        ))
    # Dual anomaly devices first
    results.sort(key=lambda d: (-d.dual_anomaly_count, -d.fever_count))
    return results


@app.get("/api/network", response_model=NetworkGraph)
def get_network():
    net = _intel["zones"]["network"]
    nodes = [NetworkNode(**n) for n in net["nodes"]]
    edges = [NetworkEdge(**e) for e in net["edges"]]
    return NetworkGraph(
        nodes=nodes,
        edges=edges,
        superspreaders=net["superspreaders"],
        r0_seed=net["r0_seed"],
        r0_hop1=net["r0_hop1"],
        r0_hop2=net["r0_hop2"],
    )


@app.get("/api/alerts", response_model=list[AlertItem])
def get_alerts():
    all_alerts = (
        _intel["exposure"]["user_alerts"]
        + _intel["vitals"]["vitals_alerts"]
        + _intel["zones"]["zone_alerts"]
    )
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    all_alerts.sort(key=lambda a: severity_order.get(a["severity"], 4))
    return [AlertItem(**a) for a in all_alerts]


@app.get("/api/evaluation", response_model=EvaluationMetrics)
def get_evaluation():
    return EvaluationMetrics(**_intel["eval"])


@app.post("/api/situation-report", response_model=SituationReportResponse)
def get_situation_report(request: SituationReportRequest):
    status = get_status()
    system_summary = {
        "overall_status": status.overall_status,
        "total_users": status.total_users,
        "active_users": status.active_users,
        "critical_users": status.critical_users,
        "high_risk_users": status.high_risk_users,
        "red_zones": status.red_zones,
        "amber_zones": status.amber_zones,
        "dual_anomaly_devices": status.dual_anomaly_devices,
        "total_alerts": status.total_alerts,
    }
    result = generate_situation_report(system_summary, request.extra_context)
    return SituationReportResponse(**result)


@app.post("/api/network/query", response_model=NetworkQueryResponse)
def network_query(request: NetworkQueryRequest):
    """Answer a natural-language question about the contact network using the LLM."""
    network  = get_network()
    zones    = get_zones()
    alerts   = get_alerts()
    users    = get_users()

    user_map = {u.user_id: u for u in users}

    nodes_ctx = [
        {
            "user_id":         n.user_id,
            "risk_tier":       n.risk_tier,
            "is_superspreader": n.is_superspreader,
            "exposure_score":  user_map[n.user_id].exposure_score  if n.user_id in user_map else 0,
            "daily_exposure":  user_map[n.user_id].daily_exposure  if n.user_id in user_map else 0,
            "geo4":            user_map[n.user_id].geo4            if n.user_id in user_map else None,
        }
        for n in network.nodes
    ]
    edges_ctx = [
        {
            "source":          e.source,
            "target":          e.target,
            "weight":          e.weight,
            "proximity":       e.proximity,
            "rssi_avg":        e.rssi_avg,
            "shared_contacts": e.shared_contacts,
        }
        for e in network.edges
    ]
    zones_ctx = [
        {"geo4": z.geo4, "alert_tier": z.alert_tier, "composite_risk": z.composite_risk,
         "user_count": z.user_count, "dual_count": z.dual_count}
        for z in zones
    ]
    alerts_ctx = [
        {"severity": a.severity, "entity_id": a.entity_id, "description": a.description}
        for a in alerts
    ]

    result = query_network(request.question, {
        "nodes":          nodes_ctx,
        "edges":          edges_ctx,
        "zones":          zones_ctx,
        "alerts":         alerts_ctx,
        "superspreaders": network.superspreaders,
        "r0_seed":        network.r0_seed,
        "r0_hop1":        network.r0_hop1,
        "r0_hop2":        network.r0_hop2,
    })
    return NetworkQueryResponse(**result)


@app.get("/api/reload")
def reload_intel():
    """Re-run all intelligence components and refresh cache."""
    _intel.clear()
    clear_cache()
    _build_intel()
    return {"status": "reloaded", "loaded_at": _intel["loaded_at"]}


@app.get("/health")
def health():
    return {"status": "ok", "loaded_at": _intel.get("loaded_at")}


# ── Device Simulator Endpoint ─────────────────────────────────────────────────

@app.post("/api/device/ping")
async def device_ping(payload: dict = Body(...)):
    """Receive vitals from the device simulator, analyse them, update live state, and broadcast to all dashboard clients."""
    dev_user     = str(payload.get("user_id", "WATCH_001"))
    dev_hr       = float(payload.get("heart_rate", 75))
    dev_temp     = float(payload.get("temperature", 36.8))
    dev_spo2     = float(payload.get("spo2", 98))
    dev_steps    = int(payload.get("steps", 0))
    dev_battery  = float(payload.get("battery", 80))
    dev_contacts = [str(c) for c in payload.get("nearby_contacts", [])]
    dev_geo4     = payload.get("geo4")
    dev_ts       = datetime.now(timezone.utc).isoformat()

    # ── Inline vitals analysis (mirrors Component 3 thresholds) ──────────────
    fever        = dev_temp > 37.5
    high_hr      = dev_hr > 100
    critical_hr  = dev_hr > 120
    dual_anomaly = fever and high_hr
    is_anomaly   = high_hr or dev_temp > 38.5

    dev_tier = (
        "CRITICAL" if (critical_hr or dev_temp > 39.0) else
        "HIGH"     if (high_hr or dev_temp >= 38.5)    else
        "MODERATE" if (dev_hr > 85 or fever)           else
        "LOW"
    )
    cluster = (
        "Critical Alert Profile"  if dev_tier == "CRITICAL" else
        "Elevated Risk Profile"   if dev_tier == "HIGH"     else
        "Moderate Activity Profile" if dev_tier == "MODERATE" else
        "Normal Profile"
    )
    alert_severity = (
        "CRITICAL" if (critical_hr or dev_temp > 39.0) else
        "HIGH"     if is_anomaly else
        "NORMAL"
    )

    nodes      = _sim_state["nodes"]
    edges      = _sim_state["edges"]
    users      = _sim_state["users"]
    vitals     = _sim_state["vitals"]
    alerts     = _sim_state["alerts"]
    users_map  = _sim_state["_users_map"]
    vitals_map = _sim_state["_vitals_map"]
    edge_set   = _sim_state["_edge_set"]
    user_ids   = _sim_state["_user_ids"]

    # ── Register device if new ────────────────────────────────────────────────
    if dev_user not in {n["user_id"] for n in nodes}:
        nodes.append({"user_id": dev_user, "risk_tier": dev_tier, "is_superspreader": False})
        user_ids.append(dev_user)
        new_u: dict = {
            "user_id": dev_user, "exposure_score": 0.0, "daily_exposure": 0.0,
            "total_detections": 0, "close_contacts": len(dev_contacts),
            "active_days": 1, "total_pings": 1,
            "anomaly_flag": int(is_anomaly), "anomaly_score": 0.0,
            "risk_tier": dev_tier, "geo4": dev_geo4, "latitude": None, "longitude": None,
        }
        users.append(new_u)
        users_map[dev_user] = new_u
        new_v: dict = {
            "device_id": dev_user,
            "avg_hr": dev_hr, "max_hr": dev_hr,
            "avg_temp": dev_temp, "max_temp": dev_temp,
            "fever_count": int(fever), "high_hr_count": int(high_hr),
            "dual_anomaly_count": int(dual_anomaly), "lof_anomaly_count": 0,
            "cluster_label": 0 if is_anomaly else 1,
            "cluster_name": cluster,
            "battery_avg": dev_battery, "geo4": dev_geo4,
            "alert": is_anomaly,
            "alert_severity": alert_severity if is_anomaly else None,
            "recommended_action": "Immediate assessment" if critical_hr else ("Monitor wearable" if is_anomaly else None),
        }
        vitals.append(new_v)
        vitals_map[dev_user] = new_v
        alerts.append({
            "alert_type": "new_case",
            "severity": "HIGH" if dev_tier in ("HIGH", "CRITICAL") else "MEDIUM",
            "entity_id": dev_user, "entity_type": "user",
            "description": f"[WATCH] New device registered: {dev_user} · Risk: {dev_tier}",
            "recommended_action": "Begin monitoring", "geo4": dev_geo4,
        })
        _sim_state["alert_count"] += 1

    # ── Update existing state ─────────────────────────────────────────────────
    node = next((n for n in nodes if n["user_id"] == dev_user), None)
    if node:
        node["risk_tier"] = dev_tier
    if dev_user in users_map:
        u = users_map[dev_user]
        u["risk_tier"]    = dev_tier
        u["total_pings"]  = u.get("total_pings", 0) + 1
        u["anomaly_flag"] = int(is_anomaly)
        if is_anomaly:
            u["anomaly_score"] = round(min(1.0, u.get("anomaly_score", 0.0) + 0.05), 3)
    if dev_user in vitals_map:
        v = vitals_map[dev_user]
        v["avg_hr"]            = round(v["avg_hr"]   * 0.7 + dev_hr   * 0.3, 1)
        v["max_hr"]            = max(v["max_hr"],  dev_hr)
        v["avg_temp"]          = round(v["avg_temp"] * 0.7 + dev_temp * 0.3, 1)
        v["max_temp"]          = max(v["max_temp"], dev_temp)
        v["battery_avg"]       = dev_battery
        v["cluster_name"]      = cluster
        v["alert"]             = is_anomaly
        v["alert_severity"]    = alert_severity if is_anomaly else None
        v["recommended_action"] = "Immediate assessment" if critical_hr else ("Monitor wearable" if is_anomaly else None)
        if high_hr:      v["high_hr_count"]     += 1
        if fever:        v["fever_count"]        += 1
        if dual_anomaly: v["dual_anomaly_count"] += 1

    # ── Register Bluetooth contact edges ─────────────────────────────────────
    registered_contacts = 0
    known_node_ids = {n["user_id"] for n in nodes}
    for contact_uid in dev_contacts:
        if contact_uid in known_node_ids:
            if (dev_user, contact_uid) not in edge_set and (contact_uid, dev_user) not in edge_set:
                edges.append({
                    "source": dev_user, "target": contact_uid,
                    "weight": 5, "proximity": "very close",
                    "rssi_avg": round(random.uniform(-65.0, -45.0), 1), "shared_contacts": 1,
                })
                edge_set.add((dev_user, contact_uid))
                registered_contacts += 1
                if contact_uid in users_map:
                    users_map[contact_uid]["close_contacts"]   = users_map[contact_uid].get("close_contacts", 0) + 1
                    users_map[contact_uid]["total_detections"] = users_map[contact_uid].get("total_detections", 0) + 1

    # ── Generate alert for anomalous reading ─────────────────────────────────
    ev_type = "vitals_spike" if is_anomaly else ("contact_detected" if dev_contacts else "risk_update")
    if is_anomaly:
        _sim_state["anomaly_count"] += 1
        alerts.append({
            "alert_type": "device_vitals",
            "severity": "CRITICAL" if (critical_hr or dev_temp > 39.0) else "HIGH",
            "entity_id": dev_user, "entity_type": "user",
            "description": (
                f"[WATCH] HR={round(dev_hr)} bpm · Temp={dev_temp:.1f}°C · SpO₂={round(dev_spo2)}%"
                + (" · Dual anomaly" if dual_anomaly else "")
            ),
            "recommended_action": "Immediate clinical assessment required",
            "geo4": dev_geo4,
        })
        _sim_state["alert_count"] += 1
    if dev_tier in ("HIGH", "CRITICAL"):
        _sim_state["risk_count"] += 1

    if len(alerts) > 60:
        _sim_state["alerts"] = alerts[-60:]
    if len(edges) > 400:
        removed = edges.pop(0)
        edge_set.discard((removed["source"], removed["target"]))

    # ── Broadcast analysed state to all connected dashboard clients ───────────
    ws_payload = {
        "timestamp": dev_ts,
        "type":  ev_type,
        "event": {
            "user_id":     dev_user,
            "heart_rate":  round(dev_hr),
            "temperature": dev_temp,
            "spo2":        round(dev_spo2),
            "risk_tier":   dev_tier,
            "is_anomaly":  is_anomaly,
            "source":      "device",
        },
        "state": {
            "nodes":         nodes,
            "edges":         edges,
            "anomaly_count": _sim_state["anomaly_count"],
            "risk_count":    _sim_state["risk_count"],
            "alert_count":   _sim_state["alert_count"],
            "users":         users,
            "vitals":        vitals,
            "alerts":        list(reversed(_sim_state["alerts"][-40:])),
        },
    }
    await _broadcast(ws_payload)

    return {
        "status":    "analyzed",
        "device_id": dev_user,
        "timestamp": dev_ts,
        "analysis": {
            "risk_tier":                  dev_tier,
            "is_anomaly":                 is_anomaly,
            "dual_anomaly":               dual_anomaly,
            "alert_severity":             alert_severity,
            "cluster":                    cluster,
            "nearby_contacts_registered": registered_contacts,
        },
    }


# ── WebSocket Streaming ───────────────────────────────────────────────────────

@app.websocket("/ws/stream")
async def websocket_stream(websocket: WebSocket):
    """Stream real-time updates to frontend every 5 seconds."""
    await websocket.accept()
    try:
        while True:
            # Get current data
            users = get_users()
            vitals = get_vitals()
            zones = get_zones()
            alerts = get_alerts()
            network = get_network()
            
            # Build stream payload
            payload = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "update",
                "data": {
                    "users": [
                        {
                            "user_id": u.user_id,
                            "risk_tier": u.risk_tier,
                            "exposure_score": u.exposure_score,
                            "daily_exposure": u.daily_exposure,
                            "total_detections": u.total_detections,
                            "close_contacts": u.close_contacts,
                            "active_days": u.active_days,
                            "total_pings": u.total_pings,
                            "anomaly_flag": u.anomaly_flag,
                            "anomaly_score": u.anomaly_score,
                            "geo4": u.geo4,
                            "latitude": u.latitude,
                            "longitude": u.longitude,
                        }
                        for u in users
                    ],
                    "vitals": [
                        {
                            "device_id": v.device_id,
                            "avg_temp": v.avg_temp,
                            "max_temp": v.max_temp,
                            "avg_hr": v.avg_hr,
                            "max_hr": v.max_hr,
                            "fever_count": v.fever_count,
                            "high_hr_count": v.high_hr_count,
                            "dual_anomaly_count": v.dual_anomaly_count,
                            "lof_anomaly_count": v.lof_anomaly_count,
                            "cluster_label": v.cluster_label,
                            "cluster_name": v.cluster_name,
                            "battery_avg": v.battery_avg,
                            "geo4": v.geo4,
                            "alert": v.alert,
                            "alert_severity": v.alert_severity,
                            "recommended_action": v.recommended_action,
                        }
                        for v in vitals
                    ],
                    "zones": [
                        {
                            "geo4": z.geo4,
                            "contact_score": z.contact_score,
                            "exposure_score": z.exposure_score,
                            "vitals_score": z.vitals_score,
                            "composite_risk": z.composite_risk,
                            "alert_tier": z.alert_tier,
                            "dual_count": z.dual_count,
                            "user_count": z.user_count,
                            "device_count": z.device_count,
                            "latitude": z.latitude,
                            "longitude": z.longitude,
                        }
                        for z in zones
                    ],
                    "alerts": [
                        {
                            "alert_type": a.alert_type,
                            "severity": a.severity,
                            "entity_id": a.entity_id,
                            "entity_type": a.entity_type,
                            "description": a.description,
                            "recommended_action": a.recommended_action,
                            "geo4": a.geo4,
                        }
                        for a in alerts
                    ],
                    "network": {
                        "nodes": [
                            {
                                "user_id": n.user_id,
                                "risk_tier": n.risk_tier,
                                "is_superspreader": n.is_superspreader,
                            }
                            for n in network.nodes
                        ],
                        "edges": [
                            {
                                "source":          e.source,
                                "target":          e.target,
                                "weight":          e.weight,
                                "proximity":       e.proximity,
                                "rssi_avg":        e.rssi_avg,
                                "shared_contacts": e.shared_contacts,
                            }
                            for e in network.edges
                        ],
                        "superspreaders": network.superspreaders,
                        "r0_seed": network.r0_seed,
                        "r0_hop1": network.r0_hop1,
                        "r0_hop2": network.r0_hop2,
                    },
                },
            }
            
            await websocket.send_json(payload)
            await asyncio.sleep(5)  # Stream every 5 seconds
            
    except WebSocketDisconnect:
        pass
    except Exception as e:
        await websocket.close(code=1011, reason=str(e))


# ── Live Mode Simulator ───────────────────────────────────────────────────────

@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """Live simulation — pushes random outbreak events every 1-3 seconds.
    Device pings arrive via POST /api/device/ping and are broadcast here immediately."""
    await websocket.accept()
    _active_ws.append(websocket)

    # Send current shared state immediately on connect so dashboard populates instantly
    await websocket.send_json({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "type":  "init",
        "event": {},
        "state": {
            "nodes":         _sim_state["nodes"],
            "edges":         _sim_state["edges"],
            "anomaly_count": _sim_state["anomaly_count"],
            "risk_count":    _sim_state["risk_count"],
            "alert_count":   _sim_state["alert_count"],
            "users":         _sim_state["users"],
            "vitals":        _sim_state["vitals"],
            "alerts":        list(reversed(_sim_state["alerts"][-40:])),
        },
    })

    PROXIMITIES = ["very close", "close", "moderate", "far"]
    RISK_TIERS  = ["LOW", "MODERATE", "HIGH", "CRITICAL"]
    sim_counter = 0

    try:
        while True:
            sim_counter += 1

            # Pull live references — device_ping mutates these same objects
            nodes      = _sim_state["nodes"]
            edges      = _sim_state["edges"]
            users      = _sim_state["users"]
            vitals     = _sim_state["vitals"]
            alerts     = _sim_state["alerts"]
            users_map  = _sim_state["_users_map"]
            vitals_map = _sim_state["_vitals_map"]
            edge_set   = _sim_state["_edge_set"]
            user_ids   = _sim_state["_user_ids"]

            event_type = random.choices(
                ["contact_detected", "vitals_spike", "risk_update", "new_node"],
                weights=[45, 30, 15, 10],
                k=1,
            )[0]
            event_data: dict = {}

            if event_type == "contact_detected" and len(user_ids) >= 2:
                u1, u2 = random.sample(user_ids, 2)
                if (u1, u2) not in edge_set and (u2, u1) not in edge_set:
                    prox = random.choices(PROXIMITIES, weights=[15, 40, 30, 15], k=1)[0]
                    edges.append({
                        "source":          u1,
                        "target":          u2,
                        "weight":          random.randint(1, 20),
                        "proximity":       prox,
                        "rssi_avg":        round(random.uniform(-90.0, -40.0), 1),
                        "shared_contacts": random.randint(0, 8),
                    })
                    edge_set.add((u1, u2))
                    for uid in (u1, u2):
                        if uid in users_map:
                            users_map[uid]["close_contacts"]   += 1
                            users_map[uid]["total_detections"] += 1
                            users_map[uid]["daily_exposure"]    = round(
                                min(users_map[uid]["daily_exposure"] + random.uniform(0.1, 0.5), 24.0), 2
                            )
                    sev = "HIGH" if prox in ("very close", "close") else "MEDIUM"
                    alerts.append({
                        "alert_type": "contact_detected", "severity": sev,
                        "entity_id": u1, "entity_type": "user",
                        "description": f"New contact: {u1} → {u2} ({prox})",
                        "recommended_action": "Log in contact register",
                        "geo4": users_map.get(u1, {}).get("geo4"),
                    })
                    _sim_state["alert_count"] += 1
                    event_data = {"source": u1, "target": u2, "proximity": prox}
                else:
                    event_data = {"source": u1, "target": u2, "proximity": "close"}

            elif event_type == "vitals_spike" and user_ids:
                user        = random.choice(user_ids)
                heart_rate  = random.randint(102, 148)
                temperature = round(random.uniform(37.6, 40.2), 1)
                node = next((n for n in nodes if n["user_id"] == user), None)
                if node and node["risk_tier"] in ("LOW", "MODERATE"):
                    idx = RISK_TIERS.index(node["risk_tier"])
                    node["risk_tier"] = RISK_TIERS[min(idx + 1, 3)]
                if user in users_map:
                    users_map[user]["risk_tier"]   = node["risk_tier"] if node else "HIGH"
                    users_map[user]["anomaly_flag"] = 1
                    users_map[user]["anomaly_score"] = round(
                        users_map[user]["anomaly_score"] + random.uniform(0.05, 0.15), 3
                    )
                if user in vitals_map:
                    v = vitals_map[user]
                    v["avg_hr"]   = round(v["avg_hr"]  * 0.8 + heart_rate  * 0.2, 1)
                    v["max_hr"]   = max(v["max_hr"],  heart_rate)
                    v["avg_temp"] = round(v["avg_temp"] * 0.8 + temperature * 0.2, 1)
                    v["max_temp"] = max(v["max_temp"], temperature)
                    v["high_hr_count"]      += 1
                    v["dual_anomaly_count"] += 1
                    if temperature > 37.5:
                        v["fever_count"] += 1
                    v["alert"]          = True
                    v["alert_severity"] = "CRITICAL"
                alerts.append({
                    "alert_type": "vitals_anomaly", "severity": "HIGH",
                    "entity_id": user, "entity_type": "user",
                    "description": f"Vitals spike: HR={heart_rate} bpm, Temp={temperature}°C",
                    "recommended_action": "Immediate assessment required",
                    "geo4": users_map.get(user, {}).get("geo4"),
                })
                _sim_state["anomaly_count"] += 1
                _sim_state["alert_count"]   += 1
                event_data = {"user_id": user, "heart_rate": heart_rate, "temperature": temperature}

            elif event_type == "risk_update" and user_ids:
                user = random.choice(user_ids)
                node = next((n for n in nodes if n["user_id"] == user), None)
                if node:
                    old_tier = node["risk_tier"]
                    idx      = RISK_TIERS.index(old_tier) if old_tier in RISK_TIERS else 0
                    new_tier = RISK_TIERS[min(idx + 1, 3)]
                    if old_tier != new_tier:
                        node["risk_tier"] = new_tier
                        _sim_state["risk_count"] += 1
                        if user in users_map:
                            users_map[user]["risk_tier"]     = new_tier
                            users_map[user]["exposure_score"] = round(
                                min(users_map[user]["exposure_score"] + random.uniform(0.03, 0.12), 1.0), 3
                            )
                        alerts.append({
                            "alert_type": "risk_escalation",
                            "severity": "HIGH" if new_tier == "CRITICAL" else "MEDIUM",
                            "entity_id": user, "entity_type": "user",
                            "description": f"Risk escalated: {old_tier} → {new_tier} for {user}",
                            "recommended_action": "Quarantine recommended" if new_tier == "CRITICAL" else "Monitor closely",
                            "geo4": users_map.get(user, {}).get("geo4"),
                        })
                        _sim_state["alert_count"] += 1
                    event_data = {"user_id": user, "old_tier": old_tier, "new_tier": new_tier}

            elif event_type == "new_node" and len(nodes) < 150:
                new_id   = f"SIM{sim_counter:04d}"
                new_tier = random.choices(RISK_TIERS, weights=[50, 30, 15, 5], k=1)[0]
                nodes.append({"user_id": new_id, "risk_tier": new_tier, "is_superspreader": False})
                user_ids.append(new_id)
                new_user: dict = {
                    "user_id":          new_id,
                    "exposure_score":   round(random.uniform(0.1, 0.7), 3),
                    "daily_exposure":   round(random.uniform(0.5, 8.0), 2),
                    "total_detections": random.randint(1, 50),
                    "close_contacts":   random.randint(1, 10),
                    "active_days":      random.randint(1, 14),
                    "total_pings":      random.randint(10, 200),
                    "anomaly_flag":     0,
                    "anomaly_score":    round(random.uniform(-0.5, 0.2), 3),
                    "risk_tier":        new_tier,
                    "geo4": None, "latitude": None, "longitude": None,
                }
                users.append(new_user)
                users_map[new_id] = new_user
                new_vitals: dict = {
                    "device_id":          new_id,
                    "avg_temp":           round(random.uniform(36.4, 38.2), 1),
                    "max_temp":           round(random.uniform(37.5, 40.0), 1),
                    "avg_hr":             round(random.uniform(65.0, 95.0), 1),
                    "max_hr":             round(random.uniform(90.0, 130.0), 1),
                    "fever_count":        random.randint(0, 3),
                    "high_hr_count":      random.randint(0, 5),
                    "dual_anomaly_count": 0, "lof_anomaly_count": 0,
                    "cluster_label": 1, "cluster_name": "Normal Profile",
                    "battery_avg": round(random.uniform(20.0, 95.0), 1),
                    "geo4": None,
                    "alert": new_tier in ("HIGH", "CRITICAL"),
                    "alert_severity": "HIGH" if new_tier == "CRITICAL" else None,
                    "recommended_action": "Monitor" if new_tier in ("HIGH", "CRITICAL") else None,
                }
                vitals.append(new_vitals)
                vitals_map[new_id] = new_vitals
                if len(user_ids) > 1:
                    target = random.choice(user_ids[:-1])
                    prox   = random.choice(PROXIMITIES)
                    edges.append({
                        "source": new_id, "target": target,
                        "weight": random.randint(1, 10), "proximity": prox,
                        "rssi_avg": round(random.uniform(-85.0, -45.0), 1), "shared_contacts": 0,
                    })
                    edge_set.add((new_id, target))
                alerts.append({
                    "alert_type": "new_case",
                    "severity": "HIGH" if new_tier in ("HIGH", "CRITICAL") else "MEDIUM",
                    "entity_id": new_id, "entity_type": "user",
                    "description": f"New case detected: {new_id} [Risk: {new_tier}]",
                    "recommended_action": "Begin contact tracing", "geo4": None,
                })
                _sim_state["alert_count"] += 1
                event_data = {"user_id": new_id, "risk_tier": new_tier}

            if len(edges) > 400:
                removed = edges.pop(0)
                edge_set.discard((removed["source"], removed["target"]))
            if len(alerts) > 60:
                _sim_state["alerts"] = alerts[-60:]

            payload = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type":  event_type,
                "event": event_data,
                "state": {
                    "nodes":         nodes,
                    "edges":         edges,
                    "anomaly_count": _sim_state["anomaly_count"],
                    "risk_count":    _sim_state["risk_count"],
                    "alert_count":   _sim_state["alert_count"],
                    "users":         users,
                    "vitals":        vitals,
                    "alerts":        list(reversed(_sim_state["alerts"][-40:])),
                },
            }

            await _broadcast(payload)
            await asyncio.sleep(random.uniform(1.0, 3.0))

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.close(code=1011, reason=str(e))
        except Exception:
            pass
    finally:
        if websocket in _active_ws:
            _active_ws.remove(websocket)
