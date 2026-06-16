"use client";

import { useState } from "react";
import {
  ScatterChart, Scatter, XAxis, YAxis, Tooltip, ResponsiveContainer,
  CartesianGrid, Cell,
} from "recharts";

interface DeviceProfile {
  device_id: string;
  avg_temp: number;
  max_temp: number;
  avg_hr: number;
  max_hr: number;
  fever_count: number;
  high_hr_count: number;
  dual_anomaly_count: number;
  lof_anomaly_count: number;
  cluster_label: number;
  cluster_name: string;
  battery_avg: number;
  geo4?: string;
  alert: boolean;
  alert_severity?: string;
  recommended_action?: string;
}

const CLUSTER_COLOR = ["#3b82f6", "#22c55e", "#ef4444"];
const SEV_COLORS: Record<string, string> = {
  CRITICAL: "border-red-300 bg-red-50",
  HIGH:     "border-amber-300 bg-amber-50",
  MEDIUM:   "border-yellow-300 bg-yellow-50",
};

export default function VitalsMonitor({ devices }: { devices: DeviceProfile[] }) {
  const [filter, setFilter] = useState<"ALL" | "ALERT" | "DUAL">("ALL");
  const [clusterFilter, setClusterFilter] = useState<number | null>(null);

  const filtered = devices.filter((d) => {
    if (filter === "ALERT" && !d.alert) return false;
    if (filter === "DUAL" && (d.dual_anomaly_count ?? 0) === 0) return false;
    if (clusterFilter !== null && (d.cluster_label ?? 1) !== clusterFilter) return false;
    return true;
  });

  const dualDevices    = devices.filter((d) => (d.dual_anomaly_count ?? 0) > 0).length;
  const alertDevices   = devices.filter((d) => d.alert).length;
  const totalDevices   = devices.length;

  const scatterData = devices.map((d) => ({
    x: +(d.avg_temp ?? 0).toFixed(2),
    y: +(d.avg_hr ?? 0).toFixed(1),
    cluster: d.cluster_label ?? 1,
    id: d.device_id,
    dual: (d.dual_anomaly_count ?? 0) > 0,
  }));

  const clusterNames = ["Low Temp Profile", "Normal Profile", "Elevated Temp Profile"];

  return (
    <div className="space-y-5">
      {/* Summary row */}
      <div className="grid grid-cols-3 gap-3">
        <div className="bg-white border border-gray-200 rounded-xl p-4 text-center shadow-sm">
          <div className="text-3xl font-bold text-gray-900">{totalDevices}</div>
          <div className="text-xs text-gray-600 font-medium">Total Devices</div>
        </div>
        <div className={`border rounded-xl p-4 text-center shadow-sm ${
          alertDevices > 0 ? "bg-amber-50 border-amber-300" : "bg-white border-gray-200"
        }`}>
          <div className={`text-3xl font-bold ${
            alertDevices > 0 ? "text-amber-700" : "text-gray-900"
          }`}>
            {alertDevices}
          </div>
          <div className="text-xs text-gray-600 font-medium">Alert Devices</div>
        </div>
        <div className={`border rounded-xl p-4 text-center shadow-sm ${
          dualDevices > 0 ? "bg-red-50 border-red-300 zone-red-pulse" : "bg-white border-gray-200"
        }`}>
          <div className={`text-3xl font-bold ${
            dualDevices > 0 ? "text-red-700" : "text-gray-900"
          }`}>
            {dualDevices}
          </div>
          <div className="text-xs text-gray-600 font-medium">Dual Anomaly (Fever + High HR)</div>
        </div>
      </div>

      {/* Scatter: Temp vs HR coloured by cluster */}
      <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm">
        <h3 className="text-sm font-bold text-gray-900 mb-1">
          Temperature vs Heart Rate — Device Clusters
        </h3>
        <div className="flex gap-3 mb-3">
          {clusterNames.map((name, i) => (
            <button
              key={i}
              onClick={() => setClusterFilter(clusterFilter === i ? null : i)}
              className={`flex items-center gap-1.5 text-xs px-2 py-1 rounded border font-medium transition-colors ${
                clusterFilter === i ? "border-blue-500 bg-blue-50 text-blue-700" : "border-gray-300 bg-white text-gray-700 hover:border-gray-400"
              }`}
            >
              <span
                className="w-2 h-2 rounded-full inline-block"
                style={{ background: CLUSTER_COLOR[i] }}
              />
              {name}
            </button>
          ))}
        </div>
        <ResponsiveContainer width="100%" height={220}>
          <ScatterChart margin={{ top: 5, right: 20, left: -10, bottom: 5 }}>
            <CartesianGrid stroke="#e5e7eb" strokeDasharray="3 3" />
            <XAxis
              dataKey="x"
              name="Avg Temp (°C)"
              tick={{ fill: "#6b7280", fontSize: 10 }}
              label={{ value: "Avg Temp (°C)", fill: "#6b7280", fontSize: 11, position: "insideBottom", offset: -2 }}
            />
            <YAxis dataKey="y" name="Avg HR (BPM)" tick={{ fill: "#6b7280", fontSize: 10 }} />
            <Tooltip
              cursor={{ strokeDasharray: "3 3" }}
              contentStyle={{ background: "#f9fafb", border: "1px solid #e5e7eb" }}
              formatter={(v, name) => [v, name]}
            />
            <Scatter data={scatterData} shape="circle">
              {scatterData.map((d, i) => (
                <Cell
                  key={i}
                  fill={d.dual ? "#ef4444" : CLUSTER_COLOR[d.cluster] || "#6b7280"}
                  opacity={clusterFilter === null || clusterFilter === d.cluster ? 0.9 : 0.2}
                />
              ))}
            </Scatter>
          </ScatterChart>
        </ResponsiveContainer>
        <div className="text-xs text-gray-600 mt-1 font-medium">Red dots = dual fever + high-HR anomaly</div>
      </div>

      {/* Filter bar */}
      <div className="flex gap-2">
        {(["ALL", "ALERT", "DUAL"] as const).map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${
              filter === f
                ? "border-blue-600 bg-blue-600 text-white"
                : "border-gray-300 bg-white text-gray-700 hover:border-gray-400"
            }`}
          >
            {f === "ALL" ? `All (${totalDevices})` : f === "ALERT" ? `Alerts (${alertDevices})` : `Dual Anomaly (${dualDevices})`}
          </button>
        ))}
      </div>

      {/* Device cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {filtered.map((d) => (
          <div
            key={d.device_id}
            className={`border rounded-xl p-4 shadow-sm ${(d.dual_anomaly_count ?? 0) > 0 ? "border-red-500 bg-red-50 zone-red-pulse" : d.alert ? `${SEV_COLORS[d.alert_severity || "MEDIUM"]}` : "border-gray-200 bg-white"}`}
          >
            <div className="flex items-center justify-between mb-3">
              <div className="font-mono font-bold text-gray-900 text-sm">{d.device_id}</div>
              <div className="flex gap-1">
                <span
                  className="text-xs px-1.5 py-0.5 rounded font-medium"
                  style={{ background: (CLUSTER_COLOR[d.cluster_label ?? 1] ?? "#6b7280") + "33", color: CLUSTER_COLOR[d.cluster_label ?? 1] ?? "#6b7280" }}
                >
                  {d.cluster_name ?? "Normal Profile"}
                </span>
                {(d.dual_anomaly_count ?? 0) > 0 && (
                  <span className="text-xs px-1.5 py-0.5 rounded font-bold bg-red-600 text-white">
                    DUAL
                  </span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs mb-3">
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">Avg Temp</div>
                <div className={`font-bold ${(d.avg_temp ?? 0) > 37.5 ? "text-red-600" : "text-gray-900"}`}>
                  {(d.avg_temp ?? 0).toFixed(1)} °C
                </div>
              </div>
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">Avg HR</div>
                <div className={`font-bold ${(d.avg_hr ?? 0) > 100 ? "text-amber-600" : "text-gray-900"}`}>
                  {(d.avg_hr ?? 0).toFixed(0)} BPM
                </div>
              </div>
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">Fever Readings</div>
                <div className={`font-bold ${(d.fever_count ?? 0) > 0 ? "text-orange-600" : "text-gray-900"}`}>
                  {d.fever_count ?? 0}
                </div>
              </div>
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">High HR</div>
                <div className={`font-bold ${(d.high_hr_count ?? 0) > 0 ? "text-amber-600" : "text-gray-900"}`}>
                  {d.high_hr_count ?? 0}
                </div>
              </div>
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">LOF Anomalies</div>
                <div className={`font-bold ${(d.lof_anomaly_count ?? 0) > 0 ? "text-purple-600" : "text-gray-900"}`}>
                  {d.lof_anomaly_count ?? 0}
                </div>
              </div>
              <div className="bg-gray-100 rounded p-2 border border-gray-200">
                <div className="text-gray-700 font-semibold">Battery</div>
                <div className={`font-bold ${(d.battery_avg ?? 0) < 20 ? "text-red-600" : "text-gray-900"}`}>
                  {(d.battery_avg ?? 0).toFixed(0)}%
                </div>
              </div>
            </div>

            {d.alert && d.recommended_action && (
              <div className="text-xs text-gray-700 bg-gray-100 rounded p-2 border border-gray-300 font-medium">
                <span className="font-semibold text-amber-400">Action: </span>
                {d.recommended_action}
              </div>
            )}
            {d.geo4 && (
              <div className="text-xs text-gray-700 mt-2 font-mono font-semibold">Zone: {d.geo4}</div>
            )}
          </div>
        ))}
        {filtered.length === 0 && (
          <div className="col-span-3 text-gray-700 text-center py-10 font-medium">
            No devices match the current filter
          </div>
        )}
      </div>
    </div>
  );
}
