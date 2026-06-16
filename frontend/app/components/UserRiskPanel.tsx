"use client";

import { useState } from "react";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
} from "recharts";

interface UserRiskProfile {
  user_id: string;
  exposure_score: number;
  daily_exposure: number;
  total_detections: number;
  close_contacts: number;
  active_days: number;
  total_pings: number;
  anomaly_flag: number;
  anomaly_score: number;
  risk_tier: string;
  geo4?: string;
  latitude?: number;
  longitude?: number;
}

const TIER_BADGE: Record<string, string> = {
  CRITICAL: "bg-red-600 text-white",
  HIGH:     "bg-amber-600 text-white",
  MODERATE: "bg-yellow-600 text-white",
  LOW:      "bg-gray-400 text-white",
};

const TIER_BAR_COLOR: Record<string, string> = {
  CRITICAL: "#ef4444",
  HIGH:     "#f59e0b",
  MODERATE: "#eab308",
  LOW:      "#64748b",
};

type SortKey = "daily_exposure" | "active_days" | "close_contacts" | "risk_tier";

export default function UserRiskPanel({ users }: { users: UserRiskProfile[] }) {
  const [sortKey, setSortKey]     = useState<SortKey>("daily_exposure");
  const [filterTier, setFilter]   = useState<string>("ALL");
  const [selected, setSelected]   = useState<UserRiskProfile | null>(null);

  const filtered = users
    .filter((u) => filterTier === "ALL" || u.risk_tier === filterTier)
    .sort((a, b) => {
      if (sortKey === "risk_tier") {
        const order = { CRITICAL: 0, HIGH: 1, MODERATE: 2, LOW: 3 };
        return (order[a.risk_tier as keyof typeof order] ?? 4) - (order[b.risk_tier as keyof typeof order] ?? 4);
      }
      return (b[sortKey] as number) - (a[sortKey] as number);
    });

  const chartData = filtered.slice(0, 20).map((u) => ({
    name: u.user_id,
    daily_exposure: +(u.daily_exposure ?? 0).toFixed(1),
    tier: u.risk_tier,
  }));

  const tierCounts = users.reduce<Record<string, number>>((acc, u) => {
    acc[u.risk_tier] = (acc[u.risk_tier] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-5">
      {/* Tier summary pills */}
      <div className="flex flex-wrap gap-2">
        {["ALL", "CRITICAL", "HIGH", "MODERATE", "LOW"].map((t) => (
          <button
            key={t}
            onClick={() => setFilter(t)}
            className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${
              filterTier === t
                ? "border-blue-600 bg-blue-600 text-white"
                : "border-gray-300 bg-white text-gray-700 hover:border-gray-400"
            }`}
          >
            {t} {t !== "ALL" && `(${tierCounts[t] || 0})`}
          </button>
        ))}
        <div className="ml-auto flex items-center gap-2">
          <span className="text-xs text-gray-700 font-medium">Sort by:</span>
          {(["daily_exposure", "active_days", "close_contacts", "risk_tier"] as SortKey[]).map((k) => (
            <button
              key={k}
              onClick={() => setSortKey(k)}
              className={`px-2 py-1 rounded text-xs border font-medium transition-colors ${
                sortKey === k
                  ? "border-blue-600 text-blue-600 bg-blue-50"
                  : "border-gray-300 text-gray-600 hover:border-gray-400"
              }`}
            >
              {k.replace("_", " ")}
            </button>
          ))}
        </div>
      </div>

      {/* Exposure bar chart */}
      <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm">
        <h3 className="text-sm font-bold text-gray-900 mb-3">
          Daily Exposure — Top {Math.min(20, filtered.length)} Users
        </h3>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={chartData} margin={{ top: 0, right: 10, left: -10, bottom: 40 }}>
            <XAxis
              dataKey="name"
              tick={{ fill: "#6b7280", fontSize: 10 }}
              angle={-45}
              textAnchor="end"
              interval={0}
            />
            <YAxis tick={{ fill: "#6b7280", fontSize: 10 }} />
            <Tooltip
              contentStyle={{ background: "#f9fafb", border: "1px solid #e5e7eb", borderRadius: 8 }}
              labelStyle={{ color: "#1f2937" }}
              itemStyle={{ color: "#4b5563" }}
            />
            <Bar dataKey="daily_exposure" radius={[3, 3, 0, 0]}>
              {chartData.map((entry, index) => (
                <Cell key={index} fill={TIER_BAR_COLOR[entry.tier] || "#6b7280"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* User table */}
      <div className="bg-white border border-gray-200 rounded-xl overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-700 text-xs uppercase tracking-wide font-semibold">
              <tr>
                {["User ID", "Risk Tier", "Daily Exp", "Exp Score", "Close Contacts",
                  "Active Days", "Pings", "Anomaly", "Zone"].map((h) => (
                  <th key={h} className="px-3 py-3 text-left whitespace-nowrap">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map((u) => (
                <tr
                  key={u.user_id}
                  onClick={() => setSelected(u)}
                  className="border-t border-gray-200 hover:bg-gray-50 cursor-pointer transition-colors"
                >
                  <td className="px-3 py-2 font-mono font-medium text-gray-900">{u.user_id}</td>
                  <td className="px-3 py-2">
                    <span className={`px-2 py-0.5 rounded text-xs font-bold ${TIER_BADGE[u.risk_tier]}`}>
                      {u.risk_tier}
                    </span>
                  </td>
                  <td className={`px-3 py-2 font-semibold ${(u.daily_exposure ?? 0) > 2129 ? "text-red-700" : (u.daily_exposure ?? 0) > 394 ? "text-amber-700" : "text-gray-900"}`}>
                    {(u.daily_exposure ?? 0).toFixed(1)}
                  </td>
                  <td className="px-3 py-2 text-gray-800 font-medium">{(u.exposure_score ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2 text-gray-800 font-medium">{u.close_contacts}</td>
                  <td className="px-3 py-2 text-gray-800 font-medium">{u.active_days}</td>
                  <td className="px-3 py-2 text-gray-800 font-medium">{u.total_pings}</td>
                  <td className="px-3 py-2">
                    {u.anomaly_flag === -1 ? (
                      <span className="text-red-400 font-bold text-xs">ANOMALY</span>
                    ) : (
                      <span className="text-gray-700 text-xs font-medium">normal</span>
                    )}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-gray-700 font-semibold">{u.geo4 || "—"}</td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-3 py-8 text-center text-gray-600 font-medium">
                    No users match the current filter
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Detail modal */}
      {selected && (
        <div
          className="fixed inset-0 bg-black/30 flex items-center justify-center z-50"
          onClick={() => setSelected(null)}
        >
          <div
            className="bg-white border border-gray-300 rounded-xl p-6 max-w-md w-full mx-4 shadow-lg"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-gray-900">{selected.user_id}</h3>
              <span className={`px-2 py-1 rounded text-sm font-bold ${TIER_BADGE[selected.risk_tier]}`}>
                {selected.risk_tier}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              {[
                ["Daily Exposure", (selected.daily_exposure ?? 0).toFixed(2)],
                ["Exposure Score", (selected.exposure_score ?? 0).toFixed(2)],
                ["Total Detections", selected.total_detections ?? "—"],
                ["Close Contacts", selected.close_contacts ?? "—"],
                ["Active Days", selected.active_days ?? "—"],
                ["Total Pings", selected.total_pings ?? "—"],
                ["Anomaly Flag", selected.anomaly_flag === -1 ? "ANOMALY" : "Normal"],
                ["Anomaly Score", (selected.anomaly_score ?? 0).toFixed(4)],
                ["Zone (geo4)", selected.geo4 || "—"],
                ["Lat / Lon", selected.latitude ? `${selected.latitude?.toFixed(4)}, ${selected.longitude?.toFixed(4)}` : "—"],
              ].map(([label, value]) => (
                <div key={String(label)} className="bg-gray-50 rounded-lg p-3 border border-gray-200">
                  <div className="text-xs text-gray-600 font-medium">{label}</div>
                  <div className="text-gray-900 font-semibold mt-1">{value}</div>
                </div>
              ))}
            </div>
            <button
              onClick={() => setSelected(null)}
              className="mt-4 w-full py-2 bg-gray-200 hover:bg-gray-300 rounded-lg text-sm text-gray-900 transition-colors font-medium"
            >
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
