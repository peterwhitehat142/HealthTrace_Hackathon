import { useEffect, useState, useRef } from 'react';

interface StreamData {
  timestamp: string;
  type: string;
  data: {
    users: Array<{
      user_id: string;
      risk_tier: string;
      exposure_score: number;
      daily_exposure: number;
      geo4: string | null;
      latitude: number | null;
      longitude: number | null;
    }>;
    vitals: Array<{
      device_id: string;
      avg_temp: number;
      avg_hr: number;
      dual_anomaly_count: number;
      geo4: string | null;
      alert: boolean;
      alert_severity: string | null;
    }>;
    zones: Array<{
      geo4: string;
      composite_risk: number;
      alert_tier: string;
      latitude: number | null;
      longitude: number | null;
      user_count: number;
    }>;
    alerts: Array<{
      alert_type: string;
      severity: string;
      entity_id: string;
      entity_type: string;
      description: string;
      recommended_action: string;
      geo4?: string;
    }>;
    network: {
      nodes: Array<{
        user_id: string;
        risk_tier: string;
        is_superspreader: boolean;
      }>;
      edges: Array<{
        source: string;
        target: string;
        weight: number;
      }>;
      superspreaders: string[];
      r0_seed: string;
      r0_hop1: number;
      r0_hop2: number;
    };
  };
}

interface UseWebSocketReturn {
  data: StreamData | null;
  isConnected: boolean;
  error: string | null;
}

export function useWebSocket(url: string = 'ws://localhost:8000/ws/stream'): UseWebSocketReturn {
  const [data, setData] = useState<StreamData | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect(() => {
    if (typeof window === 'undefined') {
      return;
    }

    const connectWebSocket = () => {
      try {
        if (typeof WebSocket === 'undefined') {
          setError('WebSocket not supported in this browser');
          return;
        }

        const ws = new WebSocket(url);

        ws.onopen = () => {
          setIsConnected(true);
          setError(null);
        };

        ws.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data) as StreamData;
            setData(payload);
          } catch (err) {
            setError('Failed to parse WebSocket message');
          }
        };

        ws.onerror = () => {
          setError('WebSocket connection error');
          setIsConnected(false);
        };

        ws.onclose = () => {
          setIsConnected(false);
          reconnectTimeoutRef.current = setTimeout(connectWebSocket, 3000);
        };

        wsRef.current = ws;
      } catch (err) {
        setError('Failed to establish WebSocket connection');
      }
    };

    connectWebSocket();

    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
    };
  }, [url]);

  return { data, isConnected, error };
}
