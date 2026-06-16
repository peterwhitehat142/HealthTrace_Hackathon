'use client';
import { useEffect, useRef, useState, useCallback } from 'react';

export type LiveEventType =
  | 'contact_detected'
  | 'vitals_spike'
  | 'risk_update'
  | 'new_node';

export interface LiveEvent {
  id: string;
  type: LiveEventType;
  timestamp: string;
  event: Record<string, any>;
}

export interface LiveState {
  nodes: Array<{
    user_id: string;
    risk_tier: string;
    is_superspreader: boolean;
  }>;
  edges: Array<{
    source: string;
    target: string;
    weight: number;
    proximity: string;
    rssi_avg: number | null;
    shared_contacts: number;
  }>;
  anomaly_count: number;
  risk_count: number;
  alert_count: number;
  users?: any[];
  vitals?: any[];
  alerts?: any[];
}

interface UseLiveStreamReturn {
  isConnected: boolean;
  recentEvents: LiveEvent[];
  liveState: LiveState | null;
  spikedUsers: Set<string>;
}

const WS_LIVE =
  typeof window !== 'undefined'
    ? process.env.NEXT_PUBLIC_WS_LIVE_URL || 'ws://localhost:8000/ws/live'
    : '';

export function useLiveStream(enabled: boolean): UseLiveStreamReturn {
  const [isConnected, setIsConnected] = useState(false);
  const [recentEvents, setRecentEvents] = useState<LiveEvent[]>([]);
  const [liveState, setLiveState] = useState<LiveState | null>(null);
  const [spikedUsers, setSpikedUsers] = useState<Set<string>>(new Set());

  const wsRef         = useRef<WebSocket | null>(null);
  const reconnectRef  = useRef<ReturnType<typeof setTimeout> | null>(null);
  const eventIdRef    = useRef(0);
  const enabledRef    = useRef(enabled);
  useEffect(() => { enabledRef.current = enabled; }, [enabled]);

  const clearReconnect = () => {
    if (reconnectRef.current) {
      clearTimeout(reconnectRef.current);
      reconnectRef.current = null;
    }
  };

  const connect = useCallback(() => {
    if (!enabledRef.current || typeof window === 'undefined' || !WS_LIVE) return;

    const ws = new WebSocket(WS_LIVE);

    ws.onopen = () => setIsConnected(true);

    ws.onmessage = (evt) => {
      try {
        const payload = JSON.parse(evt.data as string);
        const id = `evt-${++eventIdRef.current}`;

        const liveEvt: LiveEvent = {
          id,
          type:      payload.type as LiveEventType,
          timestamp: payload.timestamp,
          event:     payload.event || {},
        };

        setRecentEvents((prev) => [liveEvt, ...prev].slice(0, 5));
        setLiveState(payload.state);

        if (payload.type === 'vitals_spike' && payload.event?.user_id) {
          const uid = payload.event.user_id as string;
          setSpikedUsers((prev) => new Set([...prev, uid]));
          setTimeout(() => {
            setSpikedUsers((prev) => {
              const next = new Set(prev);
              next.delete(uid);
              return next;
            });
          }, 3000);
        }
      } catch {
        // ignore parse errors
      }
    };

    ws.onerror = () => setIsConnected(false);

    ws.onclose = () => {
      setIsConnected(false);
      if (enabledRef.current) {
        reconnectRef.current = setTimeout(connect, 3000);
      }
    };

    wsRef.current = ws;
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (enabled) {
      connect();
    } else {
      wsRef.current?.close();
      wsRef.current = null;
      clearReconnect();
      setIsConnected(false);
      // liveState intentionally NOT reset — creates the "freeze" effect on toggle-off
    }

    return () => {
      wsRef.current?.close();
      clearReconnect();
    };
  }, [enabled, connect]);

  return { isConnected, recentEvents, liveState, spikedUsers };
}
