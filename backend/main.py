"""
Sentinel Mesh — FastAPI Backend
Startup sequence: Component 3 → Component 1 → Component 2 → cache payload
"""

import os
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    _build_intel()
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
