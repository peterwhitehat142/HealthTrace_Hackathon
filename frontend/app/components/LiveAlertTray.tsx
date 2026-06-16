'use client';

import { useEffect, useState } from 'react';
import type { LiveEvent } from '../hooks/useLiveStream';

function eventIcon(type: string): string {
  switch (type) {
    case 'contact_detected': return '🔗';
    case 'vitals_spike':     return '❤️‍🔥';
    case 'risk_update':      return '⚠️';
    case 'new_node':         return '👤';
    default:                 return '📡';
  }
}

function eventMessage(evt: LiveEvent): string {
  const { type, event: e } = evt;
  switch (type) {
    case 'contact_detected':
      return `New contact: ${e.source} → ${e.target} (${e.proximity})`;
    case 'vitals_spike':
      return `${e.user_id} HR spiked to ${e.heart_rate} BPM · ${e.temperature}°C`;
    case 'risk_update':
      return e.old_tier !== e.new_tier
        ? `${e.user_id} escalated ${e.old_tier} → ${e.new_tier}`
        : `${e.user_id} remains at ${e.new_tier}`;
    case 'new_node':
      return `New case detected: ${e.user_id} [${e.risk_tier}]`;
    default:
      return 'System update received';
  }
}

function alertBg(type: string): string {
  switch (type) {
    case 'vitals_spike':
    case 'risk_update':      return 'bg-red-950/95 border-red-500';
    case 'contact_detected': return 'bg-orange-950/95 border-orange-500';
    case 'new_node':         return 'bg-blue-950/95 border-blue-500';
    default:                 return 'bg-gray-900/95 border-gray-600';
  }
}

interface LiveAlertTrayProps {
  events: LiveEvent[];
  visible: boolean;
}

export function LiveAlertTray({ events, visible }: LiveAlertTrayProps) {
  const [hasMounted, setHasMounted] = useState(false);

  useEffect(() => {
    if (visible) setHasMounted(true);
  }, [visible]);

  if (!hasMounted) return null;

  return (
    <div
      className={`fixed bottom-14 right-4 z-50 space-y-2 transition-all duration-500 ${
        visible
          ? 'translate-x-0 opacity-100'
          : 'translate-x-[110%] opacity-0 pointer-events-none'
      }`}
      style={{ width: 304 }}
    >
      {events.length === 0 && visible && (
        <div className="bg-gray-900/90 border border-gray-600 rounded-xl p-3 text-white">
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 bg-red-500 rounded-full animate-pulse flex-shrink-0" />
            <p className="text-xs font-semibold text-white/80">Awaiting live events…</p>
          </div>
        </div>
      )}

      {events.map((evt, i) => (
        <div
          key={evt.id}
          className={`border rounded-xl p-3 text-white shadow-2xl ${alertBg(evt.type)}`}
          style={{ animationDelay: `${i * 40}ms` }}
        >
          <div className="flex items-start gap-2">
            <span className="text-base leading-none mt-0.5 flex-shrink-0">
              {eventIcon(evt.type)}
            </span>
            <div className="flex-1 min-w-0">
              <p className="text-xs font-semibold leading-snug text-white">
                {eventMessage(evt)}
              </p>
              <p className="text-[10px] text-white/50 mt-0.5">
                {new Date(evt.timestamp).toLocaleTimeString()}
              </p>
            </div>
          </div>
        </div>
      ))}

      {visible && (
        <div className="text-[10px] text-gray-500 text-right pr-1">
          Showing last 5 events
        </div>
      )}
    </div>
  );
}
