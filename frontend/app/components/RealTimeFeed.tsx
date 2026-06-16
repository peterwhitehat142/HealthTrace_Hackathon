'use client';

import { useState, useEffect } from 'react';

interface Alert {
  alert_type: string;
  severity: string;
  entity_id: string;
  entity_type: string;
  description: string;
  recommended_action: string;
  geo4?: string;
}

interface RealTimeFeedProps {
  alerts: Alert[];
  isLive: boolean;
}

export function RealTimeFeed({ alerts, isLive }: RealTimeFeedProps) {
  const [displayAlerts, setDisplayAlerts] = useState<(Alert & { id: string })[]>([]);
  const [filter, setFilter] = useState<'ALL' | 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'>('ALL');

  useEffect(() => {
    const filtered = alerts
      .filter((a) => filter === 'ALL' || a.severity === filter)
      .map((a) => ({ ...a, id: `${a.entity_id}-${a.alert_type}-${Date.now()}` }))
      .slice(0, 50);
    setDisplayAlerts(filtered);
  }, [alerts, filter]);

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return 'bg-red-50 border-red-300 text-red-900';
      case 'HIGH':
        return 'bg-orange-50 border-orange-300 text-orange-900';
      case 'MEDIUM':
        return 'bg-yellow-50 border-yellow-300 text-yellow-900';
      case 'LOW':
        return 'bg-green-50 border-green-300 text-green-900';
      default:
        return 'bg-gray-50 border-gray-300 text-gray-900';
    }
  };

  const getSeverityBadgeColor = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return 'bg-red-200 text-red-800';
      case 'HIGH':
        return 'bg-orange-200 text-orange-800';
      case 'MEDIUM':
        return 'bg-yellow-200 text-yellow-800';
      case 'LOW':
        return 'bg-green-200 text-green-800';
      default:
        return 'bg-gray-200 text-gray-800';
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-gray-900">
            Real-Time Event Feed
          </h3>
          <p className="text-sm text-gray-700">
            Live exposure and alert stream
          </p>
        </div>
        {isLive && (
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 bg-green-500 rounded-full animate-pulse"></div>
            <span className="text-xs font-medium text-green-600">Live</span>
          </div>
        )}
      </div>

      {/* Filter Buttons */}
      <div className="flex gap-2 flex-wrap">
        {(['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const).map((sev) => (
          <button
            key={sev}
            onClick={() => setFilter(sev)}
            className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${
              filter === sev
                ? 'border-blue-600 bg-blue-600 text-white'
                : 'border-gray-300 bg-white text-gray-700 hover:border-gray-400'
            }`}
          >
            {sev}
          </button>
        ))}
      </div>

      {/* Alert Feed */}
      <div className="space-y-2 max-h-96 overflow-y-auto">
        {displayAlerts.length > 0 ? (
          displayAlerts.map((alert) => (
            <div
              key={alert.id}
              className={`p-3 rounded-lg border-2 ${getSeverityColor(alert.severity)}`}
            >
              <div className="flex items-start justify-between">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className={`px-2 py-0.5 rounded-full text-xs font-bold ${getSeverityBadgeColor(alert.severity)}`}>
                      {alert.severity}
                    </span>
                    <span className="text-xs font-medium text-gray-600 uppercase">
                      {alert.entity_type} · {alert.entity_id}
                    </span>
                  </div>
                  <p className="text-sm font-semibold">{alert.description}</p>
                </div>
              </div>
              <p className="text-xs text-gray-600 mt-2 italic">{alert.recommended_action}</p>
              {alert.geo4 && (
                <p className="text-xs font-mono text-gray-500 mt-1">Zone: {alert.geo4}</p>
              )}
            </div>
          ))
        ) : (
          <div className="p-8 text-center text-gray-500">
            <p className="text-sm">No alerts matching filter</p>
          </div>
        )}
      </div>

      {/* Statistics */}
      <div className="grid grid-cols-2 gap-4">
        <div className="p-3 bg-red-50 rounded-lg border border-red-200">
          <p className="text-xs text-red-900">
            <span className="font-semibold">Critical:</span>{' '}
            {alerts.filter((a) => a.severity === 'CRITICAL').length}
          </p>
        </div>
        <div className="p-3 bg-orange-50 rounded-lg border border-orange-200">
          <p className="text-xs text-orange-900">
            <span className="font-semibold">High:</span>{' '}
            {alerts.filter((a) => a.severity === 'HIGH').length}
          </p>
        </div>
        <div className="p-3 bg-yellow-50 rounded-lg border border-yellow-200">
          <p className="text-xs text-yellow-900">
            <span className="font-semibold">Medium:</span>{' '}
            {alerts.filter((a) => a.severity === 'MEDIUM').length}
          </p>
        </div>
        <div className="p-3 bg-green-50 rounded-lg border border-green-200">
          <p className="text-xs text-green-900">
            <span className="font-semibold">Low:</span>{' '}
            {alerts.filter((a) => a.severity === 'LOW').length}
          </p>
        </div>
      </div>
    </div>
  );
}
