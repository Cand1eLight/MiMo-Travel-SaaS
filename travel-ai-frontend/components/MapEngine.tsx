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

  // 闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳
  //  Mount Effect: 闁告帗绻傞～鎰板礌閺嵮勫嬀闁?+ Loca闁挎稑鐗嗛幆?StrictMode 闂傚啯褰冪亸浠嬫晬?
  // 闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳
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

  // 闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳
  //  Render Effect: 闁告瑥鑻槐鈺呭箼鎼淬垺钂嬪ù鐘烘硾閸ㄥ骸霉娓氬﹦绀勯柟绋挎川濮规姊奸崣澶婎潔 + 濞戞挸顭烽。浠嬫⒕閺冨偆鐎查柨?
  // 闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳闁崇儤鍔忛弲鏌ュ煛閹般劍娅滈柍鐑樺姀閺呮煡鍩￠幇銊︽珳
  useEffect(() => {
    const AMap = (window as any).AMap;
    const Loca = (window as any).Loca;
    if (!AMap || !mapInstance.current) return;

    // 闁冲厜鍋撻柍鍏夊亾 闁圭娲ㄥЧ妤呮⒓閸欏顫嶉柨娑欏哺濡茶顫㈤姀銈囧蒋濡?setMessages re-render 閻熸瑱绠戣ぐ鍌炲籍閻樺啿澹堝☉鏂款槺濞?clearMap + 闂佹彃绉剁划?闁冲厜鍋撻柍鍏夊亾
    const getLegPoints = (leg: any): number[][] => (leg.points || leg.dense_path || [])
      .map((p: any) => [
        Number(p.lng !== undefined ? p.lng : p[0]),
        Number(p.lat !== undefined ? p.lat : p[1]),
      ])
      .filter(([lng, lat]: number[]) => Number.isFinite(lng) && Number.isFinite(lat));
    const renderKey = theme + "|" + JSON.stringify(routeLegs);
    if (renderKey === lastRenderKeyRef.current) return;

    // 闁?闁靛棙鍨跺〒鑸殿殗濡湱鍠橀柛蹇撶墢妤犲洭鏁嶅顒€鐎奸柟骞垮灩缁ㄦ娊宕堕崣銉ョ槣濡増菧閳ь剙鍊归弬渚€宕烽妸锔戒粯闁告挸绉瑰浼存晬鐏炶偐绠介悹鍥﹁兌缁鈧敻鈧稓鐟濋柛妞诲墲椤掓挳鏁?
    try {
      const styleUrl = theme === "dark" ? "amap://styles/dark" : "amap://styles/normal";
      mapInstance.current.setMapStyle(styleUrl);
    } catch (error) {
      console.error("閹煎瓨娲栧ù姗€宕氶崶銊ュ簥濠㈡儼绮剧憴?", error);
    }

    // 闁?闁靛棙鍨规晶鍧楁偠閸℃瑩鐛撻柛銉﹀劤閻澘銆掗崨顖涘€為柨娑欏哺濡茶顫㈤姀锛勬殭鐟滄澘宕幏鎵不閿涘嫬娈犲ù婧垮€楃划?
    if (locaTimerRef.current) { clearInterval(locaTimerRef.current); locaTimerRef.current = null; }
    if (flowMarkerRef.current) { try { flowMarkerRef.current.stopMove(); } catch (_) {} flowMarkerRef.current = null; }
    if (scatterLayerRef.current) { try { scatterLayerRef.current.destroy(); } catch (_) {} scatterLayerRef.current = null; }
    if (infoWindowRef.current) { try { infoWindowRef.current.close(); } catch (_) {} }
    // 婵炴挸鎳樺▍?2D Polyline
    polylinesRef.current.forEach((polyline: any) => { try { polyline?.setMap(null); } catch (_) {} });
    polylinesRef.current = [];
    markersRef.current.forEach((marker: any) => { try { marker?.setMap(null); } catch (_) {} });
    markersRef.current = [];
    // 婵炴挸鎳樺▍?3D Loca 闁兼潙顦崯璺ㄤ沪閸屾稒娈堕柟璇″櫙缁辨瑦绋夊澶嬫晿婵絼绀佸ù妯间沪閸屾凹鍤犻悹鐐╂缁辨繈宕ｉ鍛伕缂佸瞼鍎ら弳鐔煎箲椤旂晫鐖遍柨?
    if (pulseLayerRef.current) {
      try {
        pulseLayerRef.current.setSource(
          new Loca.GeoJSONSource({ data: { type: "FeatureCollection", features: [] } })
        );
      } catch (_) {}
    }

    // 闁轰胶澧楀畵浣衡偓娑櫭﹢顏堝箑瑜庨悧搴㈩殽?
    if (!routeLegs || routeLegs.length === 0) return;

    // 闁冲厜鍋撻柍鍏夊亾 闁稿浚鍓欓崣锟犳晬濮橆厼绲归柛娆愮墪楠炴捇鏌屽鍫濈劵闁?闁冲厜鍋撻柍鍏夊亾
    const waypointMap = new Map<string, { coord: number[]; name: string }>();
    routeLegs.forEach((leg) => {
      if (!getLegPoints(leg) || getLegPoints(leg).length === 0) return;
      const s = getLegPoints(leg)[0], e = getLegPoints(leg)[getLegPoints(leg).length - 1];
      const sk = s.join(","), ek = e.join(",");
      if (!waypointMap.has(sk)) waypointMap.set(sk, { coord: s, name: leg.from_name || "\u672a\u77e5\u822a\u70b9" });
      if (!waypointMap.has(ek)) waypointMap.set(ek, { coord: e, name: leg.to_name || "\u672a\u77e5\u822a\u70b9" });
    });
    const waypoints = Array.from(waypointMap.values());

    // 闁冲厜鍋撻柍鍏夊亾 闁稿浚鍓欓崣锟犳晬濮橆厾妯呴柣婊嗗吹閹?InfoWindow 闁绘劗鎳撻崵顕€宕堕悙鍓佹 闁冲厜鍋撻柍鍏夊亾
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

    // 闁?闁靛棙鍨圭划鐑樼▔閳ь剟寮搁崟顐ょ处閻庣懓顦崣蹇涙儍?GeoJSON 闁轰胶澧楀畵?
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
    // 闁?闁靛棙鍨靛缁樼▔婵犳凹鏆繛鎾冲级閻撳鎮ч埡鍐╁€為梻鍛⒒椤?
    if (theme === "light") {
      // 闁宠В鍋撻柨?闁哄嫬绨肩€垫帗绋夋繝姘兼毌闁?D 閻犱警鍨抽崵?(AMap.Polyline)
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
        // 婵炵繝绀佹慨鈺呭礂婢跺鍨?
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
      } catch (error) { console.error("闁谎嗘閵?2D 闁告帗甯為崵搴☆嚕閸屾氨鍩?", error); }
    } else {
      // 妫ｅ啫顕?闁哄棙顨婄划锔界▔婵犳凹鏆柨?D 闁兼潙顦崯鎸庮槹閻愰潧娈?(Loca.PulseLinkLayer)
      // AMap 閻犱警鍨扮欢鐐哄礂濠婂啰淇洪柨娑欑搱oca/WebGL 闂傚牊鐟╃划顖涘緞鏉堫偉袝闁哄啯婀圭划娑欑┍濠靛牊娈屽娑欏灥椤т焦绋夋繝姘兼毌闁汇劌瀚﹢锛勨偓鍦仩閻墽鐥憗銈傚亾?
      try {
        routeLegs.forEach((leg) => {
          const points = getLegPoints(leg);
          if (points.length < 2) return;
          const polyline = new AMap.Polyline({
            path: points,
            strokeColor: leg.mode === "walking" ? "#4ade80" : "#c084fc",
            strokeOpacity: 1,
            strokeWeight: 5,
            strokeStyle: "solid",
            lineJoin: "round",
            lineCap: "round",
            isOutline: true,
            outlineColor: "#0f172a",
            showDir: true,
            dirColor: "#ffffff",
          });
          polylinesRef.current.push(polyline);
          mapInstance.current.add(polyline);
        });
      } catch (error) {
        console.error("濮掓稒鍨甸¨浣烘崉椤栨氨绐為柛蹇旂矊缁ㄥ啿銆掗崣澶屽帬鐎殿喖鍊搁悥?", error);
      }
      // Dark mode tracer keeps the route visibly animated if Loca is unavailable.
      try {
        const flatPath: number[][] = [];
        routeLegs.forEach((leg) => flatPath.push(...getLegPoints(leg)));
        if (flatPath.length > 1) {
          flowMarkerRef.current = new AMap.Marker({
            map: mapInstance.current,
            position: flatPath[0],
            zIndex: 250,
            content: '<div style="width:14px;height:14px;border-radius:50%;background:#e9d5ff;border:2px solid #c084fc;box-shadow:0 0 8px #c084fc,0 0 20px #c084fc,0 0 34px rgba(192,132,252,.8);"></div>',
            offset: new AMap.Pixel(-7, -7),
          });
          flowMarkerRef.current.moveAlong(flatPath, { speed: 2200, circular: true });
        }
      } catch (error) {
        console.error("Dark mode tracer error:", error);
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
        // ScatterLayer 闁煎壊浜為崑?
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
      } catch (error) { console.error("濮掓稒鍨甸¨?3D 闁告帗甯為崵搴☆嚕閸屾氨鍩?", error); }
    }

    // 闁冲厜鍋撻柍鍏夊亾 闁稿浚鍓欓崣锟犳晬濮橆厼娼戦柛鏃傚Ь閸╁懘鎮欑憴鍕灱閻?闁冲厜鍋撻柍鍏夊亾
    waypoints.forEach((wp, index) => {
      const marker = new AMap.Marker({
        position: wp.coord, content: '<div style="width:18px;height:18px;border-radius:50%;background:#22d3ee;border:2px solid #0f172a;box-shadow:0 0 12px rgba(34,211,238,0.9);cursor:pointer;"></div>',
        offset: new AMap.Pixel(-14, -14), zIndex: 200,
      });
      marker.on("click", () => openIW(wp, index));
      markersRef.current.push(marker);
      mapInstance.current.add(marker);
    });

    // 闁冲厜鍋撻柍鍏夊亾 闁圭娲ㄥЧ妤呭礃濞嗗繐寮抽柨娑欑煯缁酣宕烽妸锕€鐏囬柛鏃傚枑鐟曞棝寮婚幘铏€甸柡鍥х摠閺?闁冲厜鍋撻柍鍏夊亾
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
