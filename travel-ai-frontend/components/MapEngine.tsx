"use client";

import { useEffect, useMemo, useState } from "react";
import Map, { Layer, NavigationControl, Popup, Source, type MapRef } from "react-map-gl/maplibre";
import type { Feature, FeatureCollection, LineString, Point } from "geojson";
import gcoord from "gcoord";
import "maplibre-gl/dist/maplibre-gl.css";

interface PoiInfo {
  name?: string;
  lng?: number | string;
  lat?: number | string;
  address?: string;
  type?: string;
  website?: string;
  photos?: Array<{ url?: string; title?: string }>;
  encyclopedia?: string;
  gallery_url?: string;
  summary?: string;
}

interface RouteLeg {
  mode: string;
  dense_path?: Array<[number, number]>;
  points?: Array<[number, number] | { lng?: number | string; lat?: number | string }>;
  from_name?: string;
  to_name?: string;
  from_poi?: PoiInfo;
  to_poi?: PoiInfo;
  distance_m?: number;
  duration_min?: number;
  cost_yuan?: number | string | null;
  transit_lines?: string[];
}

interface MapEngineProps {
  routeLegs?: RouteLeg[];
  theme?: "light" | "dark";
}
type Coordinate = [number, number];
type PopupState = { longitude: number; latitude: number; title: string; body: string[]; links: Array<{ label: string; url: string }>; photos: string[] } | null;

const LIGHT_STYLE = "https://tiles.openfreemap.org/styles/liberty";
const DARK_STYLE = "https://tiles.openfreemap.org/styles/dark";
const INITIAL_VIEW = { longitude: 121.47, latitude: 31.23, zoom: 11, pitch: 60, bearing: -20 };

function toWgs84(point: Coordinate): Coordinate | null {
  try {
    const [longitude, latitude] = gcoord.transform(point, gcoord.AMap, gcoord.WGS84) as Coordinate;
    const result: Coordinate = [Number(longitude), Number(latitude)];
    return result.every(Number.isFinite) ? result : null;
  } catch {
    return null;
  }
}

function legPoints(leg: RouteLeg): Coordinate[] {
  const raw = Array.isArray(leg.points) && leg.points.length ? leg.points : leg.dense_path || [];
  return raw.map((point: any) => [Number(point?.lng !== undefined ? point.lng : point?.[0]), Number(point?.lat !== undefined ? point.lat : point?.[1])] as Coordinate).filter(([lng, lat]) => Number.isFinite(lng) && Number.isFinite(lat)).map(toWgs84).filter((point): point is Coordinate => Boolean(point));
}

function validCoordinate(longitude: unknown, latitude: unknown): Coordinate | null {
  const result: Coordinate = [Number(longitude), Number(latitude)];
  return result.every(Number.isFinite) ? result : null;
}

function fallbackPoiLinks(name: string) {
  const query = encodeURIComponent(`${name} 百科`);
  const galleryQuery = encodeURIComponent(`${name} 图片`);
  return [{ label: "百科资料", url: `https://www.baidu.com/s?wd=${query}` }, { label: "景点图集", url: `https://image.baidu.com/search/index?tn=baiduimage&word=${galleryQuery}` }];
}

function modeLabel(mode: unknown) {
  if (mode === "walking") return "步行";
  if (mode === "transit") return "公共交通（公交/地铁）";
  return "驾车";
}

function distanceLabel(value: unknown) {
  const distance = Number(value);
  if (!Number.isFinite(distance) || distance < 0) return "未知";
  return distance >= 1000 ? `${(distance / 1000).toFixed(2)} km` : `${Math.round(distance)} m`;
}

export default function MapEngine({ routeLegs = [], theme = "light" }: MapEngineProps) {
  const [mapRef, setMapRef] = useState<MapRef | null>(null);
  const [popup, setPopup] = useState<PopupState>(null);
  const dark = theme === "dark";

  const routeData = useMemo<FeatureCollection<LineString>>(() => ({
    type: "FeatureCollection",
    features: routeLegs.map<Feature<LineString>>((leg, index) => ({
      type: "Feature",
      id: `route-${index}`,
      properties: { mode: leg.mode || "driving", distance_m: leg.distance_m ?? null, duration_min: leg.duration_min ?? null, cost_yuan: leg.cost_yuan ?? null, transit_lines: (leg.transit_lines || []).join(", ") },
      geometry: { type: "LineString", coordinates: legPoints(leg) },
    })).filter((feature) => feature.geometry.coordinates.length > 1),
  }), [routeLegs]);

  const waypointData = useMemo<FeatureCollection<Point>>(() => ({
    type: "FeatureCollection",
    features: routeLegs.flatMap<Feature<Point>>((leg, index) => {
      const coordinates = legPoints(leg);
      if (coordinates.length < 2) return [];
      const from = leg.from_poi || {};
      const to = leg.to_poi || {};
      return [
        { type: "Feature", id: `from-${index}`, properties: { name: leg.from_name || from.name || `航点 ${index + 1}`, poi: JSON.stringify(from) }, geometry: { type: "Point", coordinates: coordinates[0] } },
        { type: "Feature", id: `to-${index}`, properties: { name: leg.to_name || to.name || `航点 ${index + 2}`, poi: JSON.stringify(to) }, geometry: { type: "Point", coordinates: coordinates[coordinates.length - 1] } },
      ];
    }),
  }), [routeLegs]);

  const handleMapClick = (event: any) => {
    const feature = event.features?.find((item: any) => String(item.layer?.id || "").startsWith("waypoint")) || event.features?.[0];
    const coordinate = validCoordinate(event.lngLat?.lng, event.lngLat?.lat);
    if (!feature || !coordinate) return;
    const [longitude, latitude] = coordinate;
    const layerId = String(feature.layer?.id || "");
    if (layerId.startsWith("waypoint")) {
      let poi: PoiInfo = {};
      try { poi = JSON.parse(feature.properties?.poi || "{}"); } catch { poi = {}; }
      const links = [
        poi.website && /^https?:\/\//i.test(poi.website) ? { label: "官方网站", url: poi.website } : null,
        poi.encyclopedia && /^https?:\/\//i.test(poi.encyclopedia) ? { label: "百科资料", url: poi.encyclopedia } : null,
        poi.gallery_url && /^https?:\/\//i.test(poi.gallery_url) ? { label: "图集搜索", url: poi.gallery_url } : null,
      ].filter((link): link is { label: string; url: string } => Boolean(link));
      const poiName = poi.name || String(feature.properties?.name || "航点");
      const allLinks = [...links, ...fallbackPoiLinks(poiName)].filter((link, index, items) => items.findIndex((item) => item.url === link.url) === index);
      const photos = (poi.photos || []).map((photo) => photo.url).filter((url): url is string => Boolean(url && /^https?:\/\//i.test(url)));
      setPopup({ longitude, latitude, title: poiName, body: [`坐标（WGS-84）：${longitude.toFixed(6)}, ${latitude.toFixed(6)}`, ...(poi.address ? [`地址：${poi.address}`] : []), ...(poi.type ? [`类别：${poi.type}`] : []), ...(poi.summary ? [poi.summary] : [])], links: allLinks, photos });
      return;
    }
    if (layerId === "route-line" || layerId === "route-glow") {
      const props = feature.properties || {};
      setPopup({ longitude, latitude, title: `${modeLabel(props.mode)}路段`, body: [`距离：${distanceLabel(props.distance_m)}`, `耗时：${props.duration_min ?? "未知"} 分钟`, `费用：${props.cost_yuan ?? "暂无"} 元`, props.transit_lines ? `线路：${props.transit_lines}` : ""].filter(Boolean), links: [], photos: [] });
    }
  };

  useEffect(() => {
    const map = mapRef?.getMap();
    if (!map || routeData.features.length === 0) return;
    const coordinates = routeData.features.flatMap((feature) => feature.geometry.coordinates);
    if (!coordinates.length) return;
    const lngs = coordinates.map(([lng]) => lng);
    const lats = coordinates.map(([, lat]) => lat);
    map.fitBounds([[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]], { padding: 90, pitch: 60, bearing: -20, duration: 800, maxZoom: 15 });
  }, [mapRef, routeData]);

  return <div className="relative h-full w-full overflow-hidden">
    <Map ref={setMapRef} initialViewState={INITIAL_VIEW} mapStyle={dark ? DARK_STYLE : LIGHT_STYLE} onLoad={(event) => { event.target.setPitch(60); event.target.setBearing(-20); }} onClick={handleMapClick} interactiveLayerIds={["route-line", "route-glow", "waypoint-core", "waypoint-glow"]} reuseMaps>
      <NavigationControl position="top-right" />
      <Layer id="3d-buildings" source="openmaptiles" source-layer="building" type="fill-extrusion" minzoom={14} paint={{ "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], ["get", "height"], 0], 0, dark ? "#1f2937" : "#e5e7eb", 100, dark ? "#374151" : "#f3f4f6", 300, dark ? "#4b5563" : "#ffffff"], "fill-extrusion-height": ["coalesce", ["get", "render_height"], ["get", "height"], 0], "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], ["get", "min_height"], 0], "fill-extrusion-opacity": 0.85 }} />
      <Source id="route-source" type="geojson" data={routeData}><Layer id="route-glow" type="line" layout={{ "line-join": "round", "line-cap": "round" }} paint={{ "line-color": ["match", ["get", "mode"], "walking", "#4ade80", "transit", "#3b82f6", "#c084fc"], "line-width": 22, "line-opacity": 0.22, "line-blur": 6 }} /><Layer id="route-line" type="line" layout={{ "line-join": "round", "line-cap": "round" }} paint={{ "line-color": ["match", ["get", "mode"], "walking", "#4ade80", "transit", "#3b82f6", "#c084fc"], "line-width": 9, "line-opacity": 0.98 }} /></Source>
      <Source id="waypoint-source" type="geojson" data={waypointData}><Layer id="waypoint-glow" type="circle" paint={{ "circle-radius": 16, "circle-color": "#22d3ee", "circle-opacity": 0.24, "circle-blur": 0.8 }} /><Layer id="waypoint-core" type="circle" paint={{ "circle-radius": 6, "circle-color": "#22d3ee", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 }} /><Layer id="waypoint-label" type="symbol" layout={{ "text-field": ["get", "name"], "text-size": 11, "text-offset": [1.2, -1.2], "text-anchor": "bottom-left" }} paint={{ "text-color": dark ? "#a5f3fc" : "#1e293b", "text-halo-color": dark ? "#0f172a" : "#ffffff", "text-halo-width": 1.5 }} /></Source>
      {popup && <Popup longitude={popup.longitude} latitude={popup.latitude} closeOnClick={false} onClose={() => setPopup(null)} anchor="bottom" maxWidth="320px"><div className="space-y-2 text-xs"><strong className="text-sm">{popup.title}</strong>{popup.body.map((line, index) => <div key={`${line}-${index}`}>{line}</div>)}{popup.links.map((link) => <a key={link.url} href={link.url} target="_blank" rel="noreferrer" className="block text-blue-600 underline">{link.label}</a>)}{popup.photos.length > 0 && <div className="grid grid-cols-2 gap-1 pt-1">{popup.photos.slice(0, 4).map((url) => <img key={url} src={url} alt={popup.title} className="h-16 w-full rounded object-cover" />)}</div>}</div></Popup>}
    </Map>
  </div>;
}
