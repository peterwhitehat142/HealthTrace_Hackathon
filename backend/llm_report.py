"""
LLM Situation Report Generator — uses Groq API (official SDK).
API key loaded from GROQ_API_KEY environment variable.
"""

import os
import json
from datetime import datetime, timezone
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

GROQ_MODEL = "llama-3.3-70b-versatile"


def _build_prompt(system_summary: dict, extra_context: str | None) -> str:
    s = system_summary

    lines = [
        "You are Sentinel Mesh, an AI-powered outbreak intelligence system.",
        "Generate a concise, authoritative epidemiological situation report (3–4 paragraphs) based on the following system intelligence data.",
        "",
        "=== CURRENT SYSTEM STATUS ===",
        f"Overall Status: {s.get('overall_status', 'UNKNOWN')}",
        f"Active Users Under Surveillance: {s.get('active_users', 0)} of {s.get('total_users', 0)}",
        f"Critical Risk Users: {s.get('critical_users', 0)}",
        f"High Risk Users: {s.get('high_risk_users', 0)}",
        f"RED Alert Zones: {s.get('red_zones', 0)}",
        f"AMBER Alert Zones: {s.get('amber_zones', 0)}",
        f"Devices with Dual Fever+High-HR Anomaly: {s.get('dual_anomaly_devices', 0)}",
        f"Total Active Alerts: {s.get('total_alerts', 0)}",
        f"Primary Outbreak Region: Akure, Ondo State (geohash prefix s179)",
        "",
        "=== INTELLIGENCE LAYER FINDINGS ===",
        "- Exposure Risk Engine: IsolationForest anomaly detection applied to 31 active mobile users",
        "- Critical user U073 recorded daily_exposure of 4589.75 (2× the statistical anomaly threshold)",
        "- Contact network analysis shows concentration of close-range detections in zone s179",
        "- Vitals monitoring detected dual fever+high-heartrate anomalies, highest density in geohash s179t230f",
        "- Outbreak zone composite risk scores computed from contact density (35%), exposure score (30%), vitals anomaly (35%)",
    ]

    if extra_context:
        lines += ["", "=== ADDITIONAL CONTEXT PROVIDED ===", extra_context]

    lines += [
        "",
        "=== INSTRUCTIONS ===",
        "Write the situation report as a health intelligence officer would. Be specific about locations, risk tiers, and recommended actions.",
        "Use clear, non-technical language for public health officials.",
        "Do NOT use bullet points.",
        "Conclude with a brief recommended response priority list (numbered, embedded in final paragraph).",
    ]

    return "\n".join(lines)


def generate_situation_report(system_summary: dict, extra_context: str | None = None) -> dict:
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        return {
            "report": "[Situation report unavailable — GROQ_API_KEY not set. Please set it and restart backend.]",
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    client = Groq(api_key=api_key)
    prompt = _build_prompt(system_summary, extra_context)

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": "You are a precise outbreak intelligence assistant."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.4,
        max_tokens=800,
    )

    report_text = response.choices[0].message.content.strip()

    return {
        "report": report_text,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def query_network(question: str, network_context: dict) -> dict:
    """Answer a natural-language question about the contact network using Groq.
    Returns structured JSON with the answer + nodes/edges to highlight.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {
            "answer": "[Network query unavailable — GROQ_API_KEY not set.]",
            "highlight_nodes": [],
            "highlight_edges": [],
            "focus_note": "",
        }

    nodes         = network_context.get("nodes", [])
    edges         = network_context.get("edges", [])
    zones         = network_context.get("zones", [])
    alerts        = network_context.get("alerts", [])
    superspreaders = network_context.get("superspreaders", [])
    r0_seed       = network_context.get("r0_seed", "")
    r0_hop1       = network_context.get("r0_hop1", 0)
    r0_hop2       = network_context.get("r0_hop2", 0)

    node_lines = [
        f"  {n['user_id']}: tier={n.get('risk_tier','?')}, "
        f"superspreader={n.get('is_superspreader', False)}, "
        f"exposure_score={n.get('exposure_score', 0):.1f}, "
        f"daily_exposure={n.get('daily_exposure', 0):.1f}, "
        f"geo4={n.get('geo4') or '?'}"
        for n in nodes[:40]
    ]
    edge_lines = [
        f"  {e['source']} <-> {e['target']}: weight={e.get('weight', 0)}, proximity={e.get('proximity', '?')}"
        for e in edges[:60]
    ]
    zone_lines = [
        f"  {z['geo4']}: tier={z.get('alert_tier','?')}, risk={z.get('composite_risk', 0):.1f}, "
        f"users={z.get('user_count', 0)}, dual_anomaly_devices={z.get('dual_count', 0)}"
        for z in zones[:10]
    ]

    prompt = f"""You are Sentinel Mesh, an AI outbreak intelligence system for Akure, Ondo State.
Answer the following question about the contact network and outbreak situation.

QUESTION: {question}

=== NETWORK SUMMARY ===
Total users (nodes): {len(nodes)}
Total contact edges: {len(edges)}
Critical risk users: {sum(1 for n in nodes if n.get('risk_tier') == 'CRITICAL')}
High risk users: {sum(1 for n in nodes if n.get('risk_tier') == 'HIGH')}
Superspreaders: {', '.join(superspreaders) if superspreaders else 'None identified'}
Transmission seed: {r0_seed}  Hop-1 reach: {r0_hop1}  Hop-2 reach: {r0_hop2}

=== USER NODES ===
{chr(10).join(node_lines)}

=== CONTACT EDGES (top 60) ===
{chr(10).join(edge_lines)}

=== OUTBREAK ZONES ===
{chr(10).join(zone_lines)}

=== ALERTS ===
Total: {len(alerts)}  Critical: {sum(1 for a in alerts if a.get('severity') == 'CRITICAL')}

=== RESPONSE FORMAT ===
Respond ONLY with a valid JSON object — no markdown, no extra text:
{{
  "answer": "2-4 sentence answer citing specific user IDs, zones, and scores",
  "highlight_nodes": ["U_id1", "U_id2"],
  "highlight_edges": [{{"source": "U_id1", "target": "U_id2"}}],
  "focus_note": "one sentence describing what the highlighted subgraph shows"
}}

Rules:
- highlight_nodes: 2-8 users most relevant to the answer (must exist in node list above)
- highlight_edges: key edges between highlighted users (must exist in edge list above)
- answer must cite real user IDs, exposure scores, and zone codes from the data
- Return ONLY the JSON object"""

    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": "You are a precise outbreak intelligence assistant. Always respond with valid JSON only, no markdown."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        max_tokens=500,
    )

    raw = response.choices[0].message.content.strip()

    # Strip markdown fences if model adds them anyway
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json"):
            raw = raw[4:]

    try:
        result = json.loads(raw)
        return {
            "answer":          result.get("answer", ""),
            "highlight_nodes": result.get("highlight_nodes", []),
            "highlight_edges": result.get("highlight_edges", []),
            "focus_note":      result.get("focus_note", ""),
        }
    except json.JSONDecodeError:
        # Fallback: return raw text, no highlights
        return {
            "answer":          raw,
            "highlight_nodes": [],
            "highlight_edges": [],
            "focus_note":      "",
        }