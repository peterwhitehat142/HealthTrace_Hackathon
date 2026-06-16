'use client';

import { useEffect, useRef } from 'react';

interface HeatMapProps {
  users: Array<{
    latitude: number | null;
    longitude: number | null;
    exposure_score: number;
    daily_exposure: number;
  }>;
  isLive: boolean;
}

export function HeatMapDensity({ users, isLive }: HeatMapProps) {
  const mapRef = useRef<any>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const circleMarkersRef = useRef<any[]>([]);

  useEffect(() => {
    if (!containerRef.current) return;

    import('leaflet').then((leafletModule) => {
      const L = leafletModule.default ?? leafletModule;
      if (!containerRef.current) return;

      if (!mapRef.current) {
        mapRef.current = L.map(containerRef.current, { center: [7.25, 5.2], zoom: 12 });
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
          attribution: '© OpenStreetMap contributors',
          maxZoom: 18,
        }).addTo(mapRef.current);
      }

      const map = mapRef.current;

      circleMarkersRef.current.forEach((marker) => map.removeLayer(marker));
      circleMarkersRef.current = [];

      const userLocations = users.filter((u) => u.latitude && u.longitude);

      userLocations.forEach((user) => {
        const exposure = Math.min(user.daily_exposure / 100, 1);
        const radius = 5 + exposure * 20;

        const getColor = (value: number) => {
          if (value < 0.2) return '#0000ff';
          if (value < 0.4) return '#00ff00';
          if (value < 0.6) return '#ffff00';
          if (value < 0.8) return '#ff8800';
          return '#ff0000';
        };

        const marker = L.circleMarker(
          [user.latitude!, user.longitude!] as [number, number],
          {
            radius,
            fillColor: getColor(exposure),
            color: getColor(exposure),
            weight: 2,
            opacity: 0.7,
            fillOpacity: 0.5,
          }
        );

        marker.bindPopup(`Exposure: ${user.daily_exposure.toFixed(2)}`);
        marker.addTo(map);
        circleMarkersRef.current.push(marker);
      });

      if (userLocations.length > 0) {
        const bounds = L.latLngBounds(
          userLocations.map((u) => [u.latitude!, u.longitude!] as [number, number])
        );
        map.fitBounds(bounds, { padding: [50, 50] });
      }
    });
  }, [users]);

  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, []);

  const avgExposure =
    users.length > 0
      ? (users.reduce((sum, u) => sum + u.daily_exposure, 0) / users.length).toFixed(2)
      : '0.00';

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-gray-900">
            Interaction Density Heat Map
          </h3>
          <p className="text-sm text-gray-700">
            Geographic visualization of user interaction concentration
          </p>
        </div>
        {isLive && (
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 bg-green-500 rounded-full animate-pulse"></div>
            <span className="text-xs font-medium text-green-600">Live</span>
          </div>
        )}
      </div>

      <div
        ref={containerRef}
        className="w-full h-96 rounded-lg border-2 border-gray-200 shadow-md overflow-hidden"
      />

      <div className="grid grid-cols-2 gap-4">
        <div className="p-3 bg-blue-50 rounded-lg border border-blue-200">
          <p className="text-xs font-semibold text-blue-900">Low Density</p>
          <div className="h-2 rounded mt-2 bg-gradient-to-r from-blue-400 to-green-400"></div>
        </div>
        <div className="p-3 bg-red-50 rounded-lg border border-red-200">
          <p className="text-xs font-semibold text-red-900">High Density</p>
          <div className="h-2 rounded mt-2 bg-gradient-to-r from-yellow-400 to-red-600"></div>
        </div>
      </div>

      <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
        <p className="text-xs text-gray-700">
          <span className="font-semibold">Total Users:</span> {users.length}
        </p>
        <p className="text-xs text-gray-700 mt-1">
          <span className="font-semibold">Avg Exposure:</span> {avgExposure}
        </p>
      </div>
    </div>
  );
}
