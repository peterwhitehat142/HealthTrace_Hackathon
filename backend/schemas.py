from pydantic import BaseModel
from typing import Optional, List, Dict, Any


class UserRiskProfile(BaseModel):
    user_id: str
    exposure_score: float
    daily_exposure: float
    total_detections: int
    close_contacts: int
    active_days: int
    total_pings: int
    anomaly_flag: int          # -1 = anomaly, 1 = normal
    anomaly_score: float
    risk_tier: str             # CRITICAL / HIGH / MODERATE / LOW
    geo4: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class ZoneRisk(BaseModel):
    geo4: str
    contact_score: float
    exposure_score: float
    vitals_score: float
    composite_risk: float
    alert_tier: str            # RED / AMBER / YELLOW / GREEN
    dual_count: int
    user_count: int
    device_count: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class DeviceProfile(BaseModel):
    device_id: str
    avg_temp: float
    max_temp: float
    avg_hr: float
    max_hr: float
    fever_count: int
    high_hr_count: int
    dual_anomaly_count: int
    lof_anomaly_count: int
    cluster_label: int
    cluster_name: str          # Low / Normal / Elevated
    battery_avg: float
    geo4: Optional[str] = None
    alert: bool
    alert_severity: Optional[str] = None
    recommended_action: Optional[str] = None


class NetworkNode(BaseModel):
    user_id: str
    degree_centrality: float
    betweenness_centrality: float
    closeness_centrality: float
    risk_tier: str
    is_superspreader: bool


class NetworkEdge(BaseModel):
    source: str
    target: str
    proximity: str
    weight: int
    rssi_avg: Optional[float] = None
    shared_contacts: Optional[int] = None


class NetworkGraph(BaseModel):
    nodes: List[NetworkNode]
    edges: List[NetworkEdge]
    superspreaders: List[str]
    r0_seed: str
    r0_hop1: int
    r0_hop2: int


class AlertItem(BaseModel):
    alert_type: str
    severity: str              # CRITICAL / HIGH / MEDIUM / LOW
    entity_id: str
    entity_type: str           # user / device / zone
    description: str
    recommended_action: str
    geo4: Optional[str] = None


class SystemStatus(BaseModel):
    overall_status: str        # RED / AMBER / GREEN
    total_users: int
    active_users: int
    critical_users: int
    high_risk_users: int
    red_zones: int
    amber_zones: int
    dual_anomaly_devices: int
    total_alerts: int
    data_sources_loaded: List[str]


class EvaluationMetrics(BaseModel):
    silhouette_score: float
    loo_cv_accuracy: float
    loo_cv_n_samples: int
    confusion_matrix: List[List[int]]
    confusion_labels: List[str]
    isolation_forest_anomaly_count: int
    isolation_forest_contamination: float
    zone_coverage_pct: float
    zones_assessed: int
    dual_anomaly_alert_pct: float
    r0_seed_user: str
    r0_hop1_reach: int
    r0_hop2_reach: int
    component_checklist: Dict[str, bool]


class SituationReportRequest(BaseModel):
    extra_context: Optional[str] = None


class SituationReportResponse(BaseModel):
    report: str
    generated_at: str


class NetworkQueryRequest(BaseModel):
    question: str


class NetworkQueryResponse(BaseModel):
    answer: str
    highlight_nodes: List[str]
    highlight_edges: List[Dict[str, str]]
    focus_note: str
