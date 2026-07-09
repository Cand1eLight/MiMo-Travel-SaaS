"use client";

import { useEffect, useRef, useState } from "react";
import AMapLoader from "@amap/amap-jsapi-loader";

interface RouteLeg {
  mode: string;
  dense_path: number[][];
  from_name?: string;
  to_name?: string;
}

interface MapEngineProps {
  routeLegs?: RouteLeg[];
}

const LIGHT_STYLE = "amap://styles/normal";
const DARK_STYLE  = "amap://styles/dark";

const MODE_COLOR: Record<string, string> = {
  driving: "#c084fc",
  walking: "#4ade80",
};

const MODE_OUTLINE: Record<string, string> = {
  driving: "#000000",
  walking: "#000000",
};

export default function MapEngine({ routeLegs = [] }: MapEngineProps) {
  const [theme, setTheme] = useState<"light" | "dark">("dark");

  const mapContainer = useRef<HTMLDivElement>(null);
  const mapInstance  = useRef<any>(null);
  const locaRef      = useRef<any>(null);
  const pulseLayerRef   = useRef<any>(null);
  const scatterLayerRef = useRef<any>(null);
  const flowMarkerRef   = useRef<any>(null);
  const markersRef      = useRef<any[]>([]);
  const polylinesRef    = useRef<any[]>([]);
  const infoWindowRef   = useRef<any>(null);
  const locaTimerRef    = useRef<any>(null);
  

  // ════════════════════════════════════════════════════════════════
  //  Mount Effect: 初始化地图 + Loca（含 StrictMode 防御）
  // ════════════════════════════════════════════════════════════════
  useEffect(() => {
    (window as any)._AMapSecurityConfig = {
      securityJsCode: process.env.NEXT_PUBLIC_AMAP_SECURITY_CODE || "",
    };

    const initMap = (AMap: any) => {
      if (!mapContainer.current) return;
      mapInstance.current = new AMap.Map(mapContainer.current, {
        viewMode: "3D", pitch: 45, rotation: 15, buildingAnimation: true,
        zoom: 11, center: [117.20, 29.27], mapStyle: DARK_STYLE,
      });
      mapInstance.current.addControl(new AMap.Scale());
      mapInstance.current.addControl(new AMap.ToolBar());
      try {
        locaRef.current = new (window as any).Loca.Container({ map: mapInstance.current });
      } catch (_) { console.warn("[MapEngine] Loca.Container init skipped"); }
      infoWindowRef.current = new AMap.InfoWindow({ isCustom: true, offset: new AMap.Pixel(0, -32) });
    };

    const loadMap = async () => {
      if ((window as any).AMap && (window as any).Loca) { initMap((window as any).AMap); return; }
      try {
        const AMap = await AMapLoader.load({
          key: process.env.NEXT_PUBLIC_AMAP_JS_KEY || "", version: "2.0",
          plugins: ["AMap.Scale", "AMap.ToolBar", "AMap.MoveAnimation"],
          Loca: { version: "2.0.0" },
        });
        initMap(AMap);
      } catch (e) {
        if (e === undefined && (window as any).AMap) {
          console.warn("[MapEngine] StrictMode ghost intercepted, reusing window.AMap");
          initMap((window as any).AMap);
        } else { console.error("[MapEngine] AMap/Loca load failed:", e); }
      }
    };
    loadMap();

    return () => {
      if (locaTimerRef.current) { clearInterval(locaTimerRef.current); locaTimerRef.current = null; }
      if (flowMarkerRef.current) { try { flowMarkerRef.current.stopMove(); } catch (_) {} flowMarkerRef.current = null; }
      if (pulseLayerRef.current) { try { pulseLayerRef.current.destroy(); } catch (_) {} pulseLayerRef.current = null; }
      if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} scatterLayerRef.current = null; }
      if (locaRef.current) { try { locaRef.current.destroy(); } catch (_) {} locaRef.current = null; }
      if (mapInstance.current) { mapInstance.current.destroy(); mapInstance.current = null; }
    };
  }, []);

  // ════════════════════════════════════════════════════════════════
  //  Theme Effect: 切换底图样式
  // ════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!mapInstance.current) return;
    mapInstance.current.setMapStyle(theme === "dark" ? DARK_STYLE : LIGHT_STYLE);
  }, [theme]);

  // ════════════════════════════════════════════════════════════════
  //  Render Effect: 双引擎条件分流
  // ════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!mapInstance.current || routeLegs.length === 0) return;
    const AMap = (window as any).AMap;
    if (!AMap) return;

    // ── 全局清场 ──
    if (locaTimerRef.current) { clearInterval(locaTimerRef.current); locaTimerRef.current = null; }
    if (flowMarkerRef.current) { try { flowMarkerRef.current.stopMove(); } catch (_) {} flowMarkerRef.current = null; }
    if (pulseLayerRef.current) { try { pulseLayerRef.current.destroy(); } catch (_) {} pulseLayerRef.current = null; }
    if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} scatterLayerRef.current = null; }
    mapInstance.current.clearMap();
    markersRef.current = [];
    polylinesRef.current = [];
    if (infoWindowRef.current) { try { infoWindowRef.current.close(); } catch (_) {} }

    // ── 公共：提取去重航点 ──
    const waypointMap = new Map<string, { coord: number[]; name: string }>();
    routeLegs.forEach((leg) => {
      if (!leg.dense_path || leg.dense_path.length === 0) return;
      const s = leg.dense_path[0], e = leg.dense_path[leg.dense_path.length - 1];
      const sk = s.join(","), ek = e.join(",");
      if (!waypointMap.has(sk)) waypointMap.set(sk, { coord: s, name: leg.from_name || "\u672a\u77e5\u822a\u70b9" });
      if (!waypointMap.has(ek)) waypointMap.set(ek, { coord: e, name: leg.to_name || "\u672a\u77e5\u822a\u70b9" });
    });
    const waypoints = Array.from(waypointMap.values());

    // ── 公共：毛玻璃 InfoWindow 点击回调 ──
    const openIW = (wp: { coord: number[]; name: string }, idx: number) => {
      if (!infoWindowRef.current) return;
      const [lng, lat] = wp.coord;
      infoWindowRef.current.setContent(
        '<div style="background:rgba(15,23,42,0.85);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border:1px solid rgba(34,211,238,0.35);border-radius:8px;padding:14px 18px;min-width:200px;font-family:JetBrains Mono,Fira Code,-apple-system,monospace;color:#e2e8f0;box-shadow:0 0 24px rgba(34,211,238,0.15),inset 0 1px 0 rgba(255,255,255,0.05);">' +
        '<div style="font-size:11px;letter-spacing:2px;color:#22d3ee;text-transform:uppercase;margin-bottom:8px;opacity:0.8;">STRATEGIC WAYPOINT</div>' +
        '<div style="font-size:15px;font-weight:700;color:#f0fdfa;margin-bottom:10px;">' + wp.name + '</div>' +
        '<div style="font-size:11px;color:#94a3b8;line-height:1.7;"><div>LNG: ' + lng.toFixed(6) + '</div><div>LAT: ' + lat.toFixed(6) + '</div></div>' +
        '<div style="margin-top:8px;height:1px;background:linear-gradient(90deg,transparent,rgba(34,211,238,0.3),transparent);"></div>' +
        '<div style="font-size:10px;color:#475569;margin-top:6px;letter-spacing:1px;">WAYPOINT #' + String(idx+1).padStart(2,'0') + '</div>' +
        '</div>'
      );
      infoWindowRef.current.open(mapInstance.current, wp.coord);
    };

    // ══════════════════════════════════════════════════════════════
    //  分支 A: Light Mode — 2D 矢量引擎
    // ══════════════════════════════════════════════════════════════
    if (theme === "light") {
      routeLegs.forEach((leg) => {
        if (!leg.dense_path || leg.dense_path.length < 2) return;
        const color = MODE_COLOR[leg.mode] || MODE_COLOR.driving;
        const polyline = new AMap.Polyline({
          path: leg.dense_path, strokeColor: color, strokeWeight: 6, strokeOpacity: 0.9,
          isOutline: true, outlineColor: MODE_OUTLINE[leg.mode] || "#000000",
          showDir: true, dirColor: "#ffffff", lineJoin: "round", lineCap: "round",
        });
        polylinesRef.current.push(polyline);
        mapInstance.current.add(polyline);
      });
      waypoints.forEach((wp, index) => {
        const marker = new AMap.Marker({
          position: wp.coord,
          content: '<div class="relative flex h-5 w-5 cursor-pointer hover:scale-125 transition-transform"><span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-gradient-to-r from-cyan-400 to-purple-500 opacity-75"></span><span class="relative inline-flex rounded-full h-5 w-5 bg-gradient-to-r from-cyan-500 to-purple-600 border border-neutral-900 shadow-[0_0_15px_rgba(192,132,252,0.8)]"></span></div>',
          offset: new AMap.Pixel(-10, -10), extData: { index, name: wp.name },
        });
        marker.on("click", () => openIW(wp, index));
        markersRef.current.push(marker);
        mapInstance.current.add(marker);
      });
      const flatPath: number[][] = [];
      routeLegs.forEach((leg) => { if (leg.dense_path?.length) flatPath.push(...leg.dense_path); });
      if (flatPath.length > 1) {
        flowMarkerRef.current = new AMap.Marker({
          map: mapInstance.current, position: flatPath[0],
          content: '<div style="width:12px;height:12px;border-radius:50%;background:radial-gradient(circle,#67e8f9 0%,#22d3ee 40%,transparent 70%);box-shadow:0 0 8px #22d3ee,0 0 20px #22d3ee,0 0 40px rgba(34,211,238,0.6),0 0 60px rgba(34,211,238,0.3);filter:drop-shadow(0 0 6px #a5f3fc);"></div>',
          offset: new AMap.Pixel(-6, -6),
        });
        flowMarkerRef.current.moveAlong(flatPath, { speed: 3000, circular: true });
      }

    // ══════════════════════════════════════════════════════════════
    //  分支 B: Dark Mode — 3D WebGL 引擎 (Loca)
    // ══════════════════════════════════════════════════════════════
    } else {
      const Loca = (window as any).Loca;
      if (!Loca || !locaRef.current) {
        routeLegs.forEach((leg) => {
          if (!leg.dense_path || leg.dense_path.length < 2) return;
          const polyline = new AMap.Polyline({
            path: leg.dense_path, strokeColor: leg.mode === "driving" ? "#c084fc" : "#4ade80",
            strokeWeight: 6, strokeOpacity: 0.9, isOutline: true, outlineColor: "#000000",
            showDir: true, dirColor: "#ffffff", lineJoin: "round", lineCap: "round",
          });
          mapInstance.current.add(polyline);
        });
        waypoints.forEach((wp, index) => {
          const marker = new AMap.Marker({
            position: wp.coord, content: '<div style="width:28px;height:28px;cursor:pointer;"></div>',
            offset: new AMap.Pixel(-14, -14), zIndex: 200,
          });
          marker.on("click", () => openIW(wp, index));
          markersRef.current.push(marker);
          mapInstance.current.add(marker);
        });
      } else {
        const lineFeatures = routeLegs
          .filter((l) => l.dense_path && l.dense_path.length >= 2)
          .map((l) => ({ type: "Feature", geometry: { type: "LineString", coordinates: l.dense_path }, properties: { mode: l.mode } }));
        try {
          pulseLayerRef.current = new Loca.PulseLinkLayer({
            loca: locaRef.current, zIndex: 12, opacity: 1, visible: true, zooms: [2, 22], depth: true,
          });
          pulseLayerRef.current.setSource(new Loca.GeoJSONSource({ data: { type: "FeatureCollection", features: lineFeatures } }), {
            unit: "px",
            headColor:  (_: any, f: any) => f.properties.mode === "driving" ? "#c084fc" : "#22d3ee",
            trailColor: (_: any, f: any) => f.properties.mode === "driving" ? "rgba(192,132,252,0.15)" : "rgba(34,211,238,0.15)",
            interval: 0.5, duration: 4000, borderWidth: 2, direction: 1,
          });
          locaRef.current.add(pulseLayerRef.current);
        } catch (e) { console.warn("[MapEngine] PulseLinkLayer fallback:", e); }
        try {
          scatterLayerRef.current = new Loca.ScatterLayer({
            loca: locaRef.current, zIndex: 13, opacity: 1, visible: true, zooms: [2, 22],
          });
          scatterLayerRef.current.setSource(new Loca.GeoJSONSource({
            data: { type: "FeatureCollection", features: waypoints.map((wp) => ({ type: "Feature", geometry: { type: "Point", coordinates: wp.coord }, properties: {} })) },
          }), { unit: "px", size: [20, 20], texture: "", borderWidth: 0, color: "#22d3ee" });
          scatterLayerRef.current.addAnimate({ key: "size", value: [0, 0], target: [20, 20], duration: 2000, easing: "CubicInOut", repeatCount: -1, transform: 1000 });
          locaRef.current.add(scatterLayerRef.current);
        } catch (e) { console.warn("[MapEngine] ScatterLayer fallback:", e); }
        waypoints.forEach((wp, index) => {
          const marker = new AMap.Marker({
            position: wp.coord, content: '<div style="width:28px;height:28px;cursor:pointer;"></div>',
            offset: new AMap.Pixel(-14, -14), zIndex: 200,
          });
          marker.on("click", () => openIW(wp, index));
          markersRef.current.push(marker);
          mapInstance.current.add(marker);
        });
        try {
          locaRef.current.animate.start();
          locaTimerRef.current = setInterval(() => { try { locaRef.current?.animate?.start(); } catch (_) {} }, 100);
        } catch (_) {}
      }
    }

    const fitTimer = setTimeout(() => {
      if (mapInstance.current) mapInstance.current.setFitView(null, false, [60, 60, 60, 60]);
    }, 500);

    return () => {
      clearTimeout(fitTimer);
      if (locaTimerRef.current) { clearInterval(locaTimerRef.current); locaTimerRef.current = null; }
      if (flowMarkerRef.current) { try { flowMarkerRef.current.stopMove(); } catch (_) {} flowMarkerRef.current = null; }
      if (pulseLayerRef.current) { try { pulseLayerRef.current.destroy(); } catch (_) {} pulseLayerRef.current = null; }
      if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} scatterLayerRef.current = null; }
      if (infoWindowRef.current) { try { infoWindowRef.current.close(); } catch (_) {} }
      if (mapInstance.current) { mapInstance.current.clearMap(); }
    };
  }, [routeLegs, theme]);

  return (
    <div className="relative w-full h-full">
      <div ref={mapContainer} className="w-full h-full bg-neutral-900" />
      <button
        onClick={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
        className="absolute top-4 right-4 z-[999] w-10 h-10 rounded-full flex items-center justify-center bg-white/10 backdrop-blur-md transition-all duration-300 cursor-pointer select-none"
        style={{
          background: theme === "dark" ? "rgba(15,23,42,0.7)" : "rgba(255,255,255,0.8)",
          border: theme === "dark" ? "1px solid rgba(34,211,238,0.4)" : "1px solid rgba(0,0,0,0.15)",
          boxShadow: theme === "dark" ? "0 0 12px rgba(34,211,238,0.2)" : "0 1px 4px rgba(0,0,0,0.1)",
          color: theme === "dark" ? "#22d3ee" : "#1e293b",
          fontSize: "18px",
        }}
        title={theme === "dark" ? "\u5207\u6362\u81f3\u767d\u5929\u6a21\u5f0f" : "\u5207\u6362\u81f3\u591c\u95f4\u6a21\u5f0f"}
      >
        {theme === "dark" ? "\u2600\ufe0f" : "\ud83c\udf19"}
      </button>
    </div>
  );
}
