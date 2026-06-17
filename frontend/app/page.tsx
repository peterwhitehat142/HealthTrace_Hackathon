"use client";

import { useEffect, useState, useCallback, useRef } from "react";
import Link from "next/link";
import axios from "axios";
import dynamic from "next/dynamic";
import SystemOverview  from "./components/SystemOverview";
import UserRiskPanel   from "./components/UserRiskPanel";
import VitalsMonitor   from "./components/VitalsMonitor";
import EvaluationPanel from "./components/EvaluationPanel";
import { NetworkGraph } from "./components/NetworkGraph";
import { RealTimeFeed } from "./components/RealTimeFeed";
import { useWebSocket } from "./hooks/useWebSocket";
import { useLiveStream } from "./hooks/useLiveStream";
import { LiveAlertTray } from "./components/LiveAlertTray";

// Leaflet-dependent components must be client-only (no SSR)
const OutbreakZoneMap = dynamic(() => import("./components/OutbreakZoneMap"), { ssr: false });
const HeatMapDensity  = dynamic(
  () => import("./components/HeatMapDensity").then((m) => m.HeatMapDensity),
  { ssr: false }
);

const API    = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const WS_URL = process.env.NEXT_PUBLIC_WS_URL  || "ws://localhost:8000/ws/stream";

const TABS = [
  { id: "overview", label: "System Overview"      },
  { id: "users",    label: "User Risk"             },
  { id: "zones",    label: "Outbreak Zones"        },
  { id: "vitals",   label: "Vitals Monitor"        },
  { id: "eval",     label: "Evaluation"            },
  { id: "heatmap",  label: "Interaction Heat Map"  },
  { id: "network",  label: "User Network"          },
  { id: "feed",     label: "Live Feed"             },
] as const;

type TabId = typeof TABS[number]["id"];

export default function Dashboard() {
  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [loading,   setLoading]   = useState(true);
  const [error,     setError]     = useState<string | null>(null);

  const [status,   setStatus]   = useState<any>(null);
  const [users,    setUsers]    = useState<any[]>([]);
  const [zones,    setZones]    = useState<any[]>([]);
  const [vitals,   setVitals]   = useState<any[]>([]);
  const [network,  setNetwork]  = useState<any>(null);
  const [alerts,   setAlerts]   = useState<any[]>([]);
  const [evalData, setEvalData] = useState<any>(null);

  // Live mode toggle
  const [isLiveMode, setIsLiveMode] = useState(false);
  const isLiveModeRef = useRef(false);
  useEffect(() => { isLiveModeRef.current = isLiveMode; }, [isLiveMode]);

  // Background WebSocket for real data (always on)
  const { data: streamData, isConnected } = useWebSocket(WS_URL);

  // Live simulation stream (only connects when isLiveMode = true)
  const {
    isConnected: liveConnected,
    recentEvents,
    liveState,
    spikedUsers,
  } = useLiveStream(isLiveMode);

  // ── Derived display values ────────────────────────────────────────────────────
  // Other panels: use live-mutated arrays when available, frozen on toggle-off
  const displayUsers  = (isLiveMode && liveState?.users)  ? liveState.users  : users;
  const displayVitals = (isLiveMode && liveState?.vitals) ? liveState.vitals : vitals;
  const displayAlerts = (isLiveMode && liveState?.alerts) ? liveState.alerts : alerts;

  // In live mode, recompute all status KPIs from live data so every field updates
  const displayStatus = (() => {
    if (!isLiveMode || !liveState || !status) return status;
    const liveUsers: any[] = liveState.users ?? displayUsers;
    const liveCritical = liveUsers.filter((u: any) => u.risk_tier === "CRITICAL").length;
    const liveHigh     = liveUsers.filter((u: any) => u.risk_tier === "HIGH").length;
    const liveActive   = liveUsers.filter((u: any) => u.risk_tier !== "LOW").length;
    const liveTotal    = liveUsers.length;
    const liveOverall  = liveCritical > 0 ? "RED" : liveHigh > 5 ? "AMBER" : "GREEN";
    return {
      ...status,
      overall_status:       liveOverall,
      total_users:          liveTotal,
      active_users:         liveActive,
      critical_users:       liveCritical,
      high_risk_users:      liveState.risk_count,
      dual_anomaly_devices: liveState.anomaly_count,
      total_alerts:         liveState.alert_count,
    };
  })();

  // Network graph data: prefer live simulation; fall back to static.
  // liveState persists after toggling off so the graph stays "frozen".
  const displayNodes = liveState?.nodes ?? network?.nodes ?? [];
  const displayEdges = liveState?.edges ?? network?.edges ?? [];

  // ── Initial data fetch ────────────────────────────────────────────────────────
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

  // Apply background stream data; skip network update when live mode is active
  useEffect(() => {
    if (streamData?.data) {
      setUsers(streamData.data.users as any[]);
      setZones(streamData.data.zones as any[]);
      setVitals(streamData.data.vitals as any[]);
      setAlerts(streamData.data.alerts as any[]);
      if (!isLiveModeRef.current && streamData.data.network) {
        const net = streamData.data.network;
        setNetwork((prev: any) => ({
          nodes:          net.nodes,
          edges:          net.edges,
          superspreaders: net.superspreaders ?? prev?.superspreaders ?? [],
          r0_seed:        net.r0_seed        ?? prev?.r0_seed        ?? "",
          r0_hop1:        net.r0_hop1        ?? prev?.r0_hop1        ?? 0,
          r0_hop2:        net.r0_hop2        ?? prev?.r0_hop2        ?? 0,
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

      {/* ── Top header ──────────────────────────────────────────────────────── */}
      <header className="bg-white border-b border-gray-200 px-6 py-3 flex items-center justify-between shadow-sm">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 bg-blue-600 rounded-lg flex items-center justify-center">
            <svg className="w-5 h-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
            </svg>
          </div>
          <div>
            <div className="text-gray-900 font-bold text-base leading-tight">Sentinel Mesh</div>
            <div className="text-gray-700 text-xs font-medium">
              AI-Powered Outbreak Intelligence · Team Sentinel 8
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="text-xs text-gray-700">
            Status:{" "}
            <span className={`font-bold ${statusColor[overallStatus]}`}>{overallStatus}</span>
          </div>

          {/* Live / Snapshot mode badge */}
          {isLiveMode ? (
            <div className="flex items-center gap-1.5 text-xs font-bold text-red-600 bg-red-50 border border-red-200 px-2.5 py-1 rounded-full">
              <div className="w-2 h-2 bg-red-600 rounded-full animate-pulse" />
              LIVE
            </div>
          ) : (
            <div className="flex items-center gap-1.5 text-xs font-medium text-gray-500 bg-gray-100 border border-gray-200 px-2.5 py-1 rounded-full">
              <div className="w-2 h-2 bg-gray-400 rounded-full" />
              SNAPSHOT
            </div>
          )}

          {/* Live Mode toggle button */}
          <button
            onClick={() => setIsLiveMode((v) => !v)}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all duration-200 border shadow-sm ${
              isLiveMode
                ? "bg-red-600 text-white border-red-700 hover:bg-red-700"
                : "bg-white text-gray-700 border-gray-300 hover:bg-gray-50 hover:border-gray-400"
            }`}
          >
            {/* Toggle pill */}
            <div className={`relative w-8 h-4 rounded-full transition-colors duration-200 ${
              isLiveMode ? "bg-red-400" : "bg-gray-300"
            }`}>
              <div className={`absolute top-0.5 w-3 h-3 rounded-full bg-white shadow transition-all duration-200 ${
                isLiveMode ? "left-4" : "left-0.5"
              }`} />
            </div>
            {isLiveMode ? "Live Mode ON" : "Go Live"}
          </button>

          {/* Background stream indicator (only when not in live mode) */}
          {isConnected && !isLiveMode && (
            <div className="flex items-center gap-1.5 text-xs text-green-600 font-medium">
              <div className="w-2 h-2 bg-green-600 rounded-full animate-pulse" />
              Stream
            </div>
          )}

          {/* Device Simulator link */}
          <Link
            href="/simulator"
            className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-50 hover:bg-blue-100 border border-blue-200 text-blue-700 text-xs rounded-lg transition-colors font-semibold"
          >
            <svg className="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24">
              <path d="M17 1H7c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-2-2-2zm-5 20c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1zm5-4H7V4h10v13z"/>
            </svg>
            Device Sim
          </Link>

          <button
            onClick={fetchAll}
            disabled={loading}
            className="px-3 py-1.5 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 text-gray-700 text-xs rounded-lg transition-colors flex items-center gap-1.5 font-medium"
          >
            <svg
              className={`w-3 h-3 ${loading ? "animate-spin" : ""}`}
              fill="none" viewBox="0 0 24 24" stroke="currentColor"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            {loading ? "Loading…" : "Refresh"}
          </button>
        </div>
      </header>

      {/* ── Error banner ─────────────────────────────────────────────────────── */}
      {error && (
        <div className="bg-red-50 border-b border-red-200 px-6 py-3 text-red-800 text-sm flex items-center gap-2">
          <svg className="w-4 h-4 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
              d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
          </svg>
          <span>{error}</span>
          <span className="text-red-700 ml-2 font-medium">
            — Make sure the backend is running:{" "}
            <code className="font-mono">uvicorn main:app --reload</code>
          </span>
        </div>
      )}

      {/* ── Tab navigation ───────────────────────────────────────────────────── */}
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

      {/* ── Main content ─────────────────────────────────────────────────────── */}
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
              <SystemOverview status={displayStatus} alerts={displayAlerts} />
            )}
            {activeTab === "users" && (
              <UserRiskPanel users={displayUsers} />
            )}
            {activeTab === "zones" && (
              <OutbreakZoneMap zones={zones} network={network} />
            )}
            {activeTab === "vitals" && (
              <VitalsMonitor devices={displayVitals} />
            )}
            {activeTab === "eval" && (
              <EvaluationPanel metrics={evalData} />
            )}
            {activeTab === "heatmap" && (
              <HeatMapDensity
                users={displayUsers}
                isLive={isConnected || liveConnected}
              />
            )}
            {activeTab === "network" && (
              <NetworkGraph
                nodes={displayNodes}
                edges={displayEdges}
                users={displayUsers}
                isLive={liveConnected}
                superspreaders={network?.superspreaders ?? []}
                r0_seed={network?.r0_seed ?? ""}
                r0_hop1={network?.r0_hop1 ?? 0}
                r0_hop2={network?.r0_hop2 ?? 0}
                spikedUsers={spikedUsers}
              />
            )}
            {activeTab === "feed" && (
              <RealTimeFeed
                alerts={displayAlerts}
                isLive={isConnected || liveConnected}
              />
            )}
          </>
        )}
      </main>

      {/* ── Footer ───────────────────────────────────────────────────────────── */}
      <footer className="bg-white border-t border-gray-200 px-6 py-2 text-xs text-gray-700 flex justify-between font-medium">
        <span>Sentinel Mesh — HealthTrace Hackathon 2024 · Team Sentinel 8 · Track 3</span>
        <span>Data: contact_tracing.csv · mobility.csv · vitals.csv · Region: Akure, Ondo State</span>
      </footer>

      {/* ── Live alert tray (slides in from right in live mode) ──────────────── */}
      <LiveAlertTray events={recentEvents} visible={isLiveMode} />
    </div>
  );
}
