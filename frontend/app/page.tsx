"use client";

import { useEffect, useState, useCallback } from "react";
import axios from "axios";
import dynamic from "next/dynamic";
import SystemOverview  from "./components/SystemOverview";
import UserRiskPanel   from "./components/UserRiskPanel";
import VitalsMonitor   from "./components/VitalsMonitor";
import EvaluationPanel from "./components/EvaluationPanel";
import { NetworkGraph } from "./components/NetworkGraph";
import { RealTimeFeed } from "./components/RealTimeFeed";
import { useWebSocket } from "./hooks/useWebSocket";

// Leaflet-dependent components must be client-only (no SSR)
const OutbreakZoneMap = dynamic(() => import("./components/OutbreakZoneMap"), { ssr: false });
const HeatMapDensity = dynamic(
  () => import("./components/HeatMapDensity").then((m) => m.HeatMapDensity),
  { ssr: false }
);

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/stream";

const TABS = [
  { id: "overview",  label: "System Overview" },
  { id: "users",     label: "User Risk" },
  { id: "zones",     label: "Outbreak Zones" },
  { id: "vitals",    label: "Vitals Monitor" },
  { id: "eval",      label: "Evaluation" },
  { id: "heatmap",   label: "Interaction Heat Map" },
  { id: "network",   label: "User Network" },
  { id: "feed",      label: "Live Feed" },
] as const;

type TabId = typeof TABS[number]["id"];

export default function Dashboard() {
  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [loading,   setLoading]   = useState(true);
  const [error,     setError]     = useState<string | null>(null);

  const [status,   setStatus]   = useState(null);
  const [users,    setUsers]    = useState([]);
  const [zones,    setZones]    = useState([]);
  const [vitals,   setVitals]   = useState([]);
  const [network,  setNetwork]  = useState(null);
  const [alerts,   setAlerts]   = useState([]);
  const [evalData, setEvalData] = useState(null);

  // WebSocket streaming data
  const { data: streamData, isConnected, error: wsError } = useWebSocket(WS_URL);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, u, z, v, net, al, ev] = await Promise.all([
        axios.get(`${API}/api/status`),
        axios.get(`${API}/api/users`),
        axios.get(`${API}/api/zones`),
        axios.get(`${API}/api/vitals`),
        axios.get(`${API}/api/network`),
        axios.get(`${API}/api/alerts`),
        axios.get(`${API}/api/evaluation`),
      ]);
      setStatus(s.data);
      setUsers(u.data);
      setZones(z.data);
      setVitals(v.data);
      setNetwork(net.data);
      setAlerts(al.data);
      setEvalData(ev.data);
    } catch (e: any) {
      setError(
        e?.response?.data?.detail || e?.message || "Failed to connect to Sentinel Mesh API"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  // Update data from WebSocket stream
  useEffect(() => {
    if (streamData?.data) {
      setUsers(streamData.data.users as any[]);
      setZones(streamData.data.zones as any[]);
      setVitals(streamData.data.vitals as any[]);
      setAlerts(streamData.data.alerts as any[]);
      if (streamData.data.network) {
        const net = streamData.data.network;
        setNetwork((prev: any) => ({
          nodes: net.nodes,
          edges: net.edges,
          superspreaders: net.superspreaders ?? prev?.superspreaders ?? [],
          r0_seed: net.r0_seed ?? prev?.r0_seed ?? "",
          r0_hop1: net.r0_hop1 ?? prev?.r0_hop1 ?? 0,
          r0_hop2: net.r0_hop2 ?? prev?.r0_hop2 ?? 0,
        }));
      }
    }
  }, [streamData]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const overallStatus: string = (status as any)?.overall_status || "LOADING";
  const statusColor: Record<string, string> = {
    RED:     "text-red-600",
    AMBER:   "text-amber-600",
    GREEN:   "text-green-600",
    LOADING: "text-gray-700",
  };

  return (
    <div className="min-h-screen bg-white flex flex-col">
      {/* Top header */}
      <header className="bg-white border-b border-gray-200 px-6 py-3 flex items-center justify-between shadow-sm">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 bg-blue-600 rounded-lg flex items-center justify-center">
            <svg className="w-5 h-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
            </svg>
          </div>
          <div>
            <div className="text-gray-900 font-bold text-base leading-tight">Sentinel Mesh</div>
            <div className="text-gray-700 text-xs font-medium">AI-Powered Outbreak Intelligence · Team Sentinel 8</div>
          </div>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-xs text-gray-700">
            Status:{" "}
            <span className={`font-bold ${statusColor[overallStatus]}`}>{overallStatus}</span>
          </div>
          {isConnected && (
            <div className="flex items-center gap-1.5 text-xs text-green-600 font-medium">
              <div className="w-2 h-2 bg-green-600 rounded-full animate-pulse"></div>
              Live Stream
            </div>
          )}
          <button
            onClick={fetchAll}
            disabled={loading}
            className="px-3 py-1.5 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 text-gray-700 text-xs rounded-lg transition-colors flex items-center gap-1.5 font-medium"
          >
            <svg className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            {loading ? "Loading…" : "Refresh"}
          </button>
        </div>
      </header>

      {/* Error banner */}
      {error && (
        <div className="bg-red-50 border-b border-red-200 px-6 py-3 text-red-800 text-sm flex items-center gap-2">
          <svg className="w-4 h-4 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
          </svg>
          <span>{error}</span>
          <span className="text-red-700 ml-2 font-medium">
            — Make sure the backend is running: <code className="font-mono">uvicorn main:app --reload</code>
          </span>
        </div>
      )}

      {/* Tab navigation */}
      <nav className="bg-white border-b border-gray-200 px-6 overflow-x-auto">
        <div className="flex gap-0">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-5 py-3 text-sm font-semibold border-b-2 transition-colors whitespace-nowrap ${
                activeTab === tab.id
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-gray-700 hover:text-gray-900 font-medium"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </nav>

      {/* Main content */}
      <main className="flex-1 overflow-auto p-6 bg-gray-50">
        {loading && !status ? (
          <div className="flex items-center justify-center h-64">
            <div className="text-center">
              <div className="w-10 h-10 border-2 border-blue-600 border-t-transparent rounded-full animate-spin mx-auto mb-3" />
              <div className="text-gray-700 text-sm font-semibold">Loading intelligence data…</div>
            </div>
          </div>
        ) : (
          <>
            {activeTab === "overview" && (
              <SystemOverview status={status} alerts={alerts} />
            )}
            {activeTab === "users" && (
              <UserRiskPanel users={users} />
            )}
            {activeTab === "zones" && (
              <OutbreakZoneMap zones={zones} network={network} />
            )}
            {activeTab === "vitals" && (
              <VitalsMonitor devices={vitals} />
            )}
            {activeTab === "eval" && (
              <EvaluationPanel metrics={evalData} />
            )}
            {activeTab === "heatmap" && (
              <HeatMapDensity 
                users={users} 
                isLive={isConnected}
              />
            )}
            {activeTab === "network" && network && (
              <NetworkGraph
                nodes={network.nodes || []}
                edges={network.edges || []}
                users={users}
                isLive={isConnected}
                superspreaders={network.superspreaders || []}
                r0_seed={network.r0_seed || ''}
                r0_hop1={network.r0_hop1 || 0}
                r0_hop2={network.r0_hop2 || 0}
              />
            )}
            {activeTab === "feed" && (
              <RealTimeFeed 
                alerts={alerts} 
                isLive={isConnected}
              />
            )}
          </>
        )}
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-gray-200 px-6 py-2 text-xs text-gray-700 flex justify-between font-medium">
        <span>Sentinel Mesh — HealthTrace Hackathon 2024 · Team Sentinel 8 · Track 3</span>
        <span>Data: contact_tracing.csv · mobility.csv · vitals.csv · Region: Akure, Ondo State</span>
      </footer>
    </div>
  );
}
