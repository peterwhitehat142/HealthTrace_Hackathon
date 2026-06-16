"use client";

import { useState } from "react";
import axios from "axios";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface SystemStatus {
  overall_status: string;
  total_users: number;
  active_users: number;
  critical_users: number;
  high_risk_users: number;
  red_zones: number;
  amber_zones: number;
  dual_anomaly_devices: number;
  total_alerts: number;
  data_sources_loaded: string[];
}

interface AlertItem {
  alert_type: string;
  severity: string;
  entity_id: string;
  entity_type: string;
  description: string;
  recommended_action: string;
  geo4?: string;
}

const STATUS_COLORS: Record<string, string> = {
  RED:   "bg-red-50 border-red-300 text-red-800",
  AMBER: "bg-amber-50 border-amber-300 text-amber-800",
  GREEN: "bg-green-50 border-green-300 text-green-800",
};

const SEV_COLORS: Record<string, string> = {
  CRITICAL: "bg-red-100 text-red-800 border-red-300",
  HIGH:     "bg-amber-100 text-amber-800 border-amber-300",
  MEDIUM:   "bg-yellow-100 text-yellow-800 border-yellow-300",
  LOW:      "bg-gray-100 text-gray-800 border-gray-300",
};

export default function SystemOverview({
  status,
  alerts,
}: {
  status: SystemStatus | null;
  alerts: AlertItem[];
}) {
  const [report, setReport]       = useState<string>("");
  const [loading, setLoading]     = useState(false);
  const [extraCtx, setExtraCtx]   = useState("");

  async function generateReport() {
    setLoading(true);
    try {
      const res = await axios.post(`${API}/api/situation-report`, {
        extra_context: extraCtx || null,
      });
      setReport(res.data.report);
    } catch (e) {
      setReport("Failed to generate report. Check that GROK_API_KEY is set on the backend.");
    } finally {
      setLoading(false);
    }
  }

  if (!status) return <div className="text-gray-700 p-8 font-semibold">Loading system status…</div>;

  const kpis = [
    { label: "Total Users",        value: status.total_users,          color: "text-gray-900" },
    { label: "Active Users",       value: status.active_users,         color: "text-blue-700" },
    { label: "Critical Risk",      value: status.critical_users,       color: "text-red-700" },
    { label: "High Risk",          value: status.high_risk_users,      color: "text-amber-700" },
    { label: "RED Zones",          value: status.red_zones,            color: "text-red-700" },
    { label: "AMBER Zones",        value: status.amber_zones,          color: "text-amber-700" },
    { label: "Dual Anomaly Devices", value: status.dual_anomaly_devices, color: "text-purple-700" },
    { label: "Total Alerts",       value: status.total_alerts,         color: "text-orange-700" },
  ];

  return (
    <div className="space-y-6">
      {/* Overall status banner */}
      <div
        className={`border rounded-xl p-5 flex items-center gap-4 ${STATUS_COLORS[status.overall_status] || STATUS_COLORS.GREEN} ${status.overall_status === "RED" ? "zone-red-pulse" : ""} shadow-md`}
      >
        <div className="text-4xl font-black tracking-widest">{status.overall_status}</div>
        <div>
          <div className="text-lg font-bold">System Alert Level</div>
          <div className="text-sm font-medium opacity-85">
            Data sources: {status.data_sources_loaded.join(" · ")}
          </div>
        </div>
      </div>

      {/* KPI grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {kpis.map((k) => (
          <div key={k.label} className="bg-white border border-gray-200 rounded-lg p-4 shadow-sm">
            <div className={`text-3xl font-bold ${k.color}`}>{k.value}</div>
            <div className="text-xs text-gray-700 mt-1 font-semibold">{k.label}</div>
          </div>
        ))}
      </div>

      {/* LLM Situation Report */}
      <div className="bg-white border border-gray-200 rounded-xl p-5 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-gray-900 font-bold text-lg">AI Situation Report (Grok)</h2>
          <button
            onClick={generateReport}
            disabled={loading}
            className="px-4 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm rounded-lg font-semibold transition-colors"
          >
            {loading ? "Generating…" : "Generate Report"}
          </button>
        </div>
        <textarea
          value={extraCtx}
          onChange={(e) => setExtraCtx(e.target.value)}
          placeholder="Optional: add extra context for the report (e.g. recent interventions, population size…)"
          className="w-full bg-gray-50 border border-gray-300 rounded-lg p-3 text-sm text-gray-900 placeholder-gray-500 resize-none h-20 mb-3 focus:outline-none focus:border-blue-500 font-medium"
        />
        {report ? (
          <div className="bg-gray-50 rounded-lg p-4 text-sm text-gray-800 leading-relaxed whitespace-pre-wrap font-medium border border-gray-200">
            {report}
          </div>
        ) : (
          <div className="text-gray-700 text-sm text-center py-6 font-semibold">
            Click "Generate Report" to get an AI-powered epidemiological situation report
          </div>
        )}
      </div>

      {/* Recent alerts */}
      <div className="bg-white border border-gray-200 rounded-xl p-5 shadow-sm">
        <h2 className="text-gray-900 font-bold text-lg mb-3">
          Active Alerts ({alerts.length})
        </h2>
        <div className="space-y-2 max-h-72 overflow-y-auto scrollbar-thin">
          {alerts.slice(0, 20).map((a, i) => (
            <div
              key={i}
              className={`border rounded-lg px-3 py-2 text-xs flex items-start gap-3 font-medium ${SEV_COLORS[a.severity] || SEV_COLORS.LOW}`}
            >
              <span className="font-bold whitespace-nowrap mt-0.5">{a.severity}</span>
              <div>
                <div className="font-semibold">{a.description}</div>
                <div className="opacity-85 mt-0.5">{a.recommended_action}</div>
              </div>
            </div>
          ))}
          {alerts.length === 0 && (
            <div className="text-gray-700 text-center py-4 font-semibold">No active alerts</div>
          )}
        </div>
      </div>
    </div>
  );
}
