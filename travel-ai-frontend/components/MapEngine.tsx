"use client";

import { useEffect, useRef, useState } from "react";
import AMapLoader from "@amap/amap-jsapi-loader";

interface RouteLeg {
  mode: string;
  dense_path: number[][];
  from_name?: string;
  to_name?: string;
  distance_m?: number;
  duration_min?: number;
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
  const [mapReady, setMapReady] = useState(false);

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
  const lastRenderKeyRef = useRef<string>("");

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
      setMapReady(true);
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
  //  Render Effect: 双引擎条件分流（指纹防抖 + 主题隔离）
  // ════════════════════════════════════════════════════════════════
  useEffect(() => {
    const AMap = (window as any).AMap;
    const Loca = (window as any).Loca;
    if (!AMap || !mapInstance.current) return;

    // ── 指纹防抖：防止高频 setMessages re-render 触发无意义的 clearMap + 重绘 ──
    const getLegPoints = (leg: any): number[][] => (leg.points || leg.dense_path || [])
      .map((p: any) => [
        Number(p.lng !== undefined ? p.lng : p[0]),
        Number(p.lat !== undefined ? p.lat : p[1]),
      ])
      .filter(([lng, lat]: number[]) => Number.isFinite(lng) && Number.isFinite(lat));
    const renderKey = theme + "|" + JSON.stringify(routeLegs);
    if (renderKey === lastRenderKeyRef.current) return;

    // 【1】最高优先级：切换底图主题。放在最前面，保证绝对不卡死！
    try {
      const styleUrl = theme === "dark" ? "amap://styles/dark" : "amap://styles/normal";
      mapInstance.current.setMapStyle(styleUrl);
    } catch (error) {
      console.error("底图切换失败:", error);
    }

    // 【2】物理级图层清理：防止残影和管线交织
    if (locaTimerRef.current) { clearInterval(locaTimerRef.current); locaTimerRef.current = null; }
    if (flowMarkerRef.current) { try { flowMarkerRef.current.stopMove(); } catch (_) {} flowMarkerRef.current = null; }
    if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} scatterLayerRef.current = null; }
    if (infoWindowRef.current) { try { infoWindowRef.current.close(); } catch (_) {} }
    // 清除 2D Polyline
    polylinesRef.current.forEach((polyline: any) => { try { polyline?.setMap(null); } catch (_) {} });
    polylinesRef.current = [];
    markersRef.current.forEach((marker: any) => { try { marker?.setMap(null); } catch (_) {} });
    markersRef.current = [];
    // 清除 3D Loca 脉冲层数据（不销毁图层对象，只清空数据源）
    if (pulseLayerRef.current) {
      try {
        pulseLayerRef.current.setSource(
          new Loca.GeoJSONSource({ data: { type: "FeatureCollection", features: [] } })
        );
      } catch (_) {}
    }

    // 数据存在性校验
    if (!routeLegs || routeLegs.length === 0) return;

    // ── 公共：提取去重航点 ──
    const waypointMap = new Map<string, { coord: number[]; name: string }>();
    routeLegs.forEach((leg) => {
      if (!getLegPoints(leg) || getLegPoints(leg).length === 0) return;
      const s = getLegPoints(leg)[0], e = getLegPoints(leg)[getLegPoints(leg).length - 1];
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
        '<div style="font-size:15px;font-weight:700;color:#f0fdfa;margin-bottom:10px">' + wp.name + '</div>' +
        '<div style="font-size:11px;color:#94a3b8;line-height:1.7;"><div>LNG: ' + lng.toFixed(6) + '</div><div>LAT: ' + lat.toFixed(6) + '</div></div>' +
        '<div style="margin-top:8px;height:1px;background:linear-gradient(90deg,transparent,rgba(34,211,238,0.3),transparent);"></div>' +
        '<div style="font-size:10px;color:#475569;margin-top:6px;letter-spacing:1px;">WAYPOINT #' + String(idx+1).padStart(2,'0') + '</div>' +
        '</div>'
      );
      infoWindowRef.current.open(mapInstance.current, wp.coord);
    };

    // 【3】统一构建安全的 GeoJSON 数据
    const lineFeatures = routeLegs.map((leg: any) => {
      const points = getLegPoints(leg);
      return {
        type: "Feature",
        properties: { mode: leg.mode || "driving" },
        geometry: {
          type: "LineString",
          coordinates: points.map((p: any) => [
            Number(p.lng !== undefined ? p.lng : p[0]),
            Number(p.lat !== undefined ? p.lat : p[1])
          ])
        }
      };
    }).filter((feature) => feature.geometry.coordinates.length >= 2);
    // 【4】双主题渲染物理隔离
    if (theme === "light") {
      // ☀️ 明亮主题：2D 路线 (AMap.Polyline)
      try {
        routeLegs.forEach((leg) => {
          if (!getLegPoints(leg) || getLegPoints(leg).length < 2) return;
          const strokeColor = leg.mode === "walking" ? "#4ade80" : "#c084fc";
          const polyline = new AMap.Polyline({
            path: getLegPoints(leg), strokeColor, strokeOpacity: 1, strokeWeight: 5,
            strokeStyle: "solid", lineJoin: "round", lineCap: "round",
            isOutline: true, outlineColor: "#000000", showDir: true, dirColor: "#ffffff",
          });
          polylinesRef.current.push(polyline);
          mapInstance.current.add(polyline);
        });
        // 流动光标
        const flatPath: number[][] = [];
        routeLegs.forEach((leg) => { if (getLegPoints(leg)?.length) flatPath.push(...getLegPoints(leg).map((p: any) => [Number(p.lng !== undefined ? p.lng : p[0]), Number(p.lat !== undefined ? p.lat : p[1])])); });
        if (flatPath.length > 1) {
          flowMarkerRef.current = new AMap.Marker({
            map: mapInstance.current, position: flatPath[0],
            content: '<div style="width:12px;height:12px;border-radius:50%;background:radial-gradient(circle,#67e8f9 0%,#22d3ee 40%,transparent 70%);box-shadow:0 0 8px #22d3ee,0 0 20px #22d3ee,0 0 40px rgba(34,211,238,0.6),0 0 60px rgba(34,211,238,0.3);filter:drop-shadow(0 0 6px #a5f3fc);"></div>',
            offset: new AMap.Pixel(-6, -6),
          });
          flowMarkerRef.current.moveAlong(flatPath, { speed: 3000, circular: true });
        }
      } catch (error) { console.error("白天 2D 划线异常:", error); }
    } else {
      // 🌙 暗黑主题：3D 脉冲飞线 (Loca.PulseLinkLayer)
      // AMap 路径兜底：Loca/WebGL 静默失败时仍保留黑夜主题的真实路线。
      try {
        routeLegs.forEach((leg) => {
          const points = getLegPoints(leg);
          if (points.length < 2) return;
          const polyline = new AMap.Polyline({
            path: points,
            strokeColor: leg.mode === "walking" ? "#4ade80" : "#c084fc",
            strokeOpacity: 0.9,
            strokeWeight: 4,
            strokeStyle: "solid",
            lineJoin: "round",
            lineCap: "round",
          });
          polylinesRef.current.push(polyline);
          mapInstance.current.add(polyline);
        });
      } catch (error) {
        console.error("黑夜路径兜底渲染异常:", error);
      }
      try {
        if (!locaRef.current || !Loca) return;
        if (!pulseLayerRef.current) {
          pulseLayerRef.current = new Loca.PulseLinkLayer({
            loca: locaRef.current, zIndex: 12, opacity: 1, visible: true, zooms: [2, 22], depth: true,
          });
          locaRef.current.add(pulseLayerRef.current);
        }
        pulseLayerRef.current.setSource(
          new Loca.GeoJSONSource({ data: { type: "FeatureCollection", features: lineFeatures } })
        );
        pulseLayerRef.current.setStyle({
          unit: "px", lineWidth: 3, interval: 0.5, duration: 4000, borderWidth: 2, direction: 1,
          headColor: (...args: any[]) => {
            const feature = args.find((arg: any) => arg && arg?.properties);
            return feature?.properties?.mode === "walking" ? "#4ade80" : "#c084fc";
          },
          trailColor: (...args: any[]) => {
            const feature = args.find((arg: any) => arg && arg?.properties);
            return feature?.properties?.mode === "walking" ? "rgba(74,222,128,0.15)" : "rgba(192,132,252,0.15)";
          },
        });
        // ScatterLayer 航点
        if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} }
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
        locaRef.current.animate.start();
        locaTimerRef.current = setInterval(() => { try { locaRef.current?.animate?.start(); } catch (_) {} }, 100);
      } catch (error) { console.error("黑夜 3D 划线异常:", error); }
    }

    // ── 公共：添加航点标记 ──
    waypoints.forEach((wp, index) => {
      const marker = new AMap.Marker({
        position: wp.coord, content: '<div style="width:18px;height:18px;border-radius:50%;background:#22d3ee;border:2px solid #0f172a;box-shadow:0 0 12px rgba(34,211,238,0.9);cursor:pointer;"></div>',
        offset: new AMap.Pixel(-14, -14), zIndex: 200,
      });
      marker.on("click", () => openIW(wp, index));
      markersRef.current.push(marker);
      mapInstance.current.add(marker);
    });

    // ── 指纹写入：仅在成功渲染后更新 ──
    lastRenderKeyRef.current = renderKey;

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
      lastRenderKeyRef.current = "";
    };
  }, [routeLegs, theme, mapReady]);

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
