"use client";

import { useEffect, useRef, useState } from "react";
import {
  RadarChart, Radar, PolarGrid, PolarAngleAxis, ResponsiveContainer, Tooltip,
  BarChart, Bar, XAxis, YAxis, Cell,
} from "recharts";

interface ZoneRisk {
  geo4: string;
  contact_score: number;
  exposure_score: number;
  vitals_score: number;
  composite_risk: number;
  alert_tier: string;
  dual_count: number;
  user_count: number;
  device_count: number;
  latitude?: number;
  longitude?: number;
}

interface NetworkGraph {
  nodes: { user_id: string; degree_centrality: number; betweenness_centrality: number; closeness_centrality: number; risk_tier: string; is_superspreader: boolean }[];
  edges: { source: string; target: string; proximity: string; weight: number }[];
  superspreaders: string[];
  r0_seed: string;
  r0_hop1: number;
  r0_hop2: number;
}

const TIER_COLORS: Record<string, string> = {
  RED: "#ef4444", AMBER: "#f59e0b", YELLOW: "#eab308", GREEN: "#22c55e",
};

const TIER_BG: Record<string, string> = {
  RED: "bg-red-100 border-red-300", AMBER: "bg-amber-100 border-amber-300",
  YELLOW: "bg-yellow-100 border-yellow-300", GREEN: "bg-green-100 border-green-300",
};

function LeafletMap({ zones }: { zones: ZoneRisk[] }) {
  const mapRef = useRef<HTMLDivElement>(null);
  const instanceRef = useRef<any>(null);

  useEffect(() => {
    if (typeof window === "undefined" || !mapRef.current || instanceRef.current) return;

    // Dynamic import to avoid SSR issues
    import("leaflet").then((L) => {
      const map = L.map(mapRef.current!, { center: [7.25, 5.2], zoom: 12 });

      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "© OpenStreetMap contributors",
      }).addTo(map);

      zones.forEach((zone) => {
        if (!zone.latitude || !zone.longitude) return;
        const color  = TIER_COLORS[zone.alert_tier] || "#64748b";
        const radius = 300 + zone.composite_risk * 8;

        const circle = L.circle([zone.latitude, zone.longitude], {
          color,
          fillColor: color,
          fillOpacity: 0.35,
          weight: zone.alert_tier === "RED" ? 3 : 1.5,
          radius,
        }).addTo(map);

        circle.bindPopup(`
          <div style="font-family:monospace;min-width:180px">
            <b>${zone.geo4}</b> <span style="color:${color}">${zone.alert_tier}</span><br/>
            Composite Risk: <b>${(zone.composite_risk ?? 0).toFixed(1)}</b><br/>
            Contact Score: ${(zone.contact_score ?? 0).toFixed(1)}<br/>
            Exposure Score: ${(zone.exposure_score ?? 0).toFixed(1)}<br/>
            Vitals Score: ${(zone.vitals_score ?? 0).toFixed(1)}<br/>
            Users: ${zone.user_count ?? 0} | Devices: ${zone.device_count ?? 0}<br/>
            Dual Anomaly Devices: <b style="color:#ef4444">${zone.dual_count ?? 0}</b>
          </div>
        `);
      });

      instanceRef.current = map;
    });

    return () => {
      if (instanceRef.current) {
        instanceRef.current.remove();
        instanceRef.current = null;
      }
    };
  }, [zones]);

  return <div ref={mapRef} className="w-full h-full rounded-xl" />;
}

export default function OutbreakZoneMap({
  zones,
  network,
}: {
  zones: ZoneRisk[];
  network: NetworkGraph | null;
}) {
  const [selected, setSelected] = useState<ZoneRisk | null>(null);

  const redZones    = zones.filter((z) => z.alert_tier === "RED");
  const amberZones  = zones.filter((z) => z.alert_tier === "AMBER");
  const yellowZones = zones.filter((z) => z.alert_tier === "YELLOW");
  const greenZones  = zones.filter((z) => z.alert_tier === "GREEN");

  const radarData = selected
    ? [
        { subject: "Contact", value: selected.contact_score ?? 0 },
        { subject: "Exposure", value: selected.exposure_score ?? 0 },
        { subject: "Vitals",  value: selected.vitals_score ?? 0 },
      ]
    : [];

  const topZones = [...zones].sort((a, b) => b.composite_risk - a.composite_risk).slice(0, 10);

  return (
    <div className="space-y-5">
      {/* Alert tier summary */}
      <div className="grid grid-cols-4 gap-3">
        {[
          { tier: "RED",    count: redZones.length,    label: "Critical" },
          { tier: "AMBER",  count: amberZones.length,  label: "High Risk" },
          { tier: "YELLOW", count: yellowZones.length, label: "Moderate" },
          { tier: "GREEN",  count: greenZones.length,  label: "Monitored" },
        ].map(({ tier, count, label }) => (
          <div
            key={tier}
            className={`border rounded-xl p-3 text-center shadow-sm ${TIER_BG[tier]} ${tier === "RED" && count > 0 ? "zone-red-pulse" : ""}`}
          >
            <div className={`text-3xl font-black tier-${tier}`}>{count}</div>
            <div className={`text-xs font-bold tier-${tier}`}>{tier}</div>
            <div className="text-xs text-gray-700 font-medium">{label}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Leaflet Map */}
        <div className="bg-white border border-gray-200 rounded-xl overflow-hidden shadow-sm" style={{ height: 420 }}>
          <LeafletMap zones={zones} />
        </div>

        {/* Zone list + detail */}
        <div className="space-y-3">
          <div className="bg-white border border-gray-200 rounded-xl overflow-hidden max-h-72 shadow-sm">
            <div className="overflow-y-auto scrollbar-thin max-h-72">
              <table className="w-full text-xs">
                <thead className="bg-gray-100 text-gray-700 uppercase sticky top-0 font-semibold">
                  <tr>
                    {["Zone", "Tier", "Risk", "Contact", "Exposure", "Vitals", "Dual"].map((h) => (
                      <th key={h} className="px-2 py-2 text-left">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {zones.map((z) => (
                    <tr
                      key={z.geo4}
                      onClick={() => setSelected(z)}
                      className={`border-t border-gray-200 hover:bg-gray-50 cursor-pointer font-medium ${selected?.geo4 === z.geo4 ? "bg-blue-50" : ""}`}
                    >
                      <td className="px-2 py-1.5 font-mono text-gray-900">{z.geo4}</td>
                      <td className={`px-2 py-1.5 font-bold tier-${z.alert_tier}`}>{z.alert_tier}</td>
                      <td className="px-2 py-1.5 text-gray-800">{(z.composite_risk ?? 0).toFixed(1)}</td>
                      <td className="px-2 py-1.5 text-gray-800">{(z.contact_score ?? 0).toFixed(1)}</td>
                      <td className="px-2 py-1.5 text-gray-800">{(z.exposure_score ?? 0).toFixed(1)}</td>
                      <td className="px-2 py-1.5 text-gray-800">{(z.vitals_score ?? 0).toFixed(1)}</td>
                      <td className={`px-2 py-1.5 font-bold ${(z.dual_count ?? 0) > 0 ? "text-red-700" : "text-gray-700"}`}>{z.dual_count ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Zone detail radar */}
          {selected && (
            <div className={`border rounded-xl p-4 shadow-sm ${TIER_BG[selected.alert_tier]}`}>
              <div className="flex items-center justify-between mb-2">
                <span className="font-mono font-bold text-gray-900">{selected.geo4}</span>
                <span className={`font-black tier-${selected.alert_tier}`}>{selected.alert_tier}</span>
              </div>
              <ResponsiveContainer width="100%" height={160}>
                <RadarChart data={radarData}>
                  <PolarGrid stroke="#e5e7eb" />
                  <PolarAngleAxis dataKey="subject" tick={{ fill: "#6b7280", fontSize: 11 }} />
                  <Radar
                    name="Score"
                    dataKey="value"
                    stroke={TIER_COLORS[selected.alert_tier]}
                    fill={TIER_COLORS[selected.alert_tier]}
                    fillOpacity={0.2}
                  />
                  <Tooltip
                    contentStyle={{ background: "#f9fafb", border: "1px solid #e5e7eb" }}
                    itemStyle={{ color: "#1f2937" }}
                  />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Composite risk bar chart */}
      <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm">
        <h3 className="text-sm font-bold text-gray-900 mb-3">Top 10 Zone Composite Risk Scores</h3>
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={topZones.map((z) => ({ name: z.geo4, risk: z.composite_risk, tier: z.alert_tier }))}
            margin={{ top: 0, right: 10, left: -10, bottom: 40 }}>
            <XAxis dataKey="name" tick={{ fill: "#6b7280", fontSize: 10 }} angle={-45} textAnchor="end" interval={0} />
            <YAxis tick={{ fill: "#6b7280", fontSize: 10 }} domain={[0, 100]} />
            <Tooltip
              contentStyle={{ background: "#f9fafb", border: "1px solid #e5e7eb", borderRadius: 8 }}
              labelStyle={{ color: "#1f2937" }}
            />
            <Bar dataKey="risk" radius={[3, 3, 0, 0]}>
              {topZones.map((z, i) => (
                <Cell key={i} fill={TIER_COLORS[z.alert_tier] || "#6b7280"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Transmission chain */}
      {network && (
        <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm">
          <h3 className="text-sm font-bold text-gray-900 mb-3">
            Transmission Chain Analysis (Seed: {network.r0_seed})
          </h3>
          <div className="grid grid-cols-3 gap-3 mb-3">
            <div className="bg-gray-50 rounded-lg p-3 text-center border border-gray-200">
              <div className="text-2xl font-bold text-red-700">{network.r0_hop1}</div>
              <div className="text-xs text-gray-600 font-medium">Hop-1 Users</div>
            </div>
            <div className="bg-gray-50 rounded-lg p-3 text-center border border-gray-200">
              <div className="text-2xl font-bold text-amber-700">{network.r0_hop2}</div>
              <div className="text-xs text-gray-600 font-medium">Hop-2 Reach</div>
            </div>
            <div className="bg-gray-50 rounded-lg p-3 text-center border border-gray-200">
              <div className="text-2xl font-bold text-purple-700">{network.superspreaders.length}</div>
              <div className="text-xs text-gray-600 font-medium">Superspreaders</div>
            </div>
          </div>
          {network.superspreaders.length > 0 && (
            <div className="text-xs text-gray-700 font-medium">
              Superspreader candidates:{" "}
              {network.superspreaders.map((s) => (
                <span key={s} className="font-mono bg-gray-100 px-1.5 py-0.5 rounded text-amber-800 mr-1 border border-amber-200">
                  {s}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
