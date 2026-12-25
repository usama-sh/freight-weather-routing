import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Checkpoint, Heatmap, Plan, Route } from "../api";
import { formatDuration, formatTime } from "../format";
import { milesAlong, pointAt, splitByRisk } from "../geo";
import { HeatmapPainter } from "../heatmap";
import { type Layer, RISK_COLOR, UNKNOWN_COLOR } from "../risk";
import { conditions } from "./CheckpointList";

// MapLibre looks for its worker beside its own file, which bundling moves.
maplibregl.setWorkerUrl(workerUrl);

const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
const US_BOUNDS: maplibregl.LngLatBoundsLike = [[-125, 24], [-66, 50]];
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

interface Props {
  plan: Plan | null;
  selected: Route | null;
  heatmap: Heatmap | null;
  layer: Layer;
  hour: number;
  onSelect: (id: string) => void;
}

export function MapView({ plan, selected, heatmap, layer, hour, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<maplibregl.Map | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const created = new maplibregl.Map({
      container: container.current!,
      style: STYLE_URL,
      bounds: US_BOUNDS,
      attributionControl: false,
    });
    // At the top, because the forecast dock covers the bottom of the map.
    const attribution = new maplibregl.AttributionControl({
      compact: true,
      customAttribution: "Weather: Open-Meteo. Routing: Valhalla, OSRM. Search: Photon.",
    });
    created.addControl(attribution, "top-left");
    created.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    // Before "load", an error usually means the base map is missing. Later ones are single tiles.
    const reportFailure = () => setFailed(true);
    created.on("error", reportFailure);
    created.on("load", () => {
      created.off("error", reportFailure);
      setFailed(false);
      addRouteLayers(created);
      // On a phone the open credits would cover the route. The info button reopens them.
      if (created.getContainer().clientWidth < 600) {
        created.getContainer().querySelector(".maplibregl-ctrl-attrib-button")?.dispatchEvent(
          new MouseEvent("click", { bubbles: true }),
        );
      }
      setMap(created);
    });
    return () => {
      setMap(null);
      created.remove();
    };
  }, []);

  // Clicking a route selects it. Clicking a checkpoint also explains its risk.
  useEffect(() => {
    if (!map || !plan) return;
    const routes = new Map(plan.routes.map((route) => [route.id, route]));
    const popup = new maplibregl.Popup({
      offset: 12,
      maxWidth: "260px",
      closeOnClick: false, // It would close the popup this same click opens.
    });

    const handleClick = (event: maplibregl.MapMouseEvent) => {
      popup.remove();
      const { x, y } = event.point;
      const feature = map.queryRenderedFeatures(
        [[x - 6, y - 6], [x + 6, y + 6]],
        { layers: ["checkpoints", "routes"] },
      )[0];
      const route = routes.get(feature?.properties.route);
      if (!feature || !route) return;
      onSelect(route.id);
      const checkpoint = route.checkpoints[feature.properties.index ?? -1];
      if (checkpoint) {
        popup
          .setLngLat([checkpoint.lon, checkpoint.lat])
          .setDOMContent(describe(route, checkpoint))
          .addTo(map);
      }
    };
    const showPointer = () => (map.getCanvas().style.cursor = "pointer");
    const hidePointer = () => (map.getCanvas().style.cursor = "");

    map.on("click", handleClick);
    map.on("mouseenter", ["checkpoints", "routes"], showPointer);
    map.on("mouseleave", ["checkpoints", "routes"], hidePointer);
    return () => {
      popup.remove();
      map.off("click", handleClick);
      map.off("mouseenter", ["checkpoints", "routes"], showPointer);
      map.off("mouseleave", ["checkpoints", "routes"], hidePointer);
    };
  }, [map, plan, onSelect]);

  useEffect(() => {
    if (!map || !plan) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const route of plan.routes) for (const point of route.geometry) bounds.extend(point);
    const roomy = map.getContainer().clientHeight > 500;
    map.fitBounds(bounds, {
      padding: roomy ? { top: 60, bottom: 190, left: 60, right: 60 } : 40,
      duration: 700,
    });
  }, [map, plan]);

  useEffect(() => {
    if (!map) return;
    map.getSource<maplibregl.GeoJSONSource>("routes")!.setData(plan ? routeLines(plan, selected) : EMPTY);
    map.getSource<maplibregl.GeoJSONSource>("checkpoints")!.setData(plan ? checkpoints(plan, selected) : EMPTY);
  }, [map, plan, selected]);

  // Each route carries its summary on the map, at the point where detours spread furthest.
  useEffect(() => {
    if (!map || !plan) return;
    const markers = plan.routes.map((route) => {
      const tag = document.createElement("button");
      tag.type = "button";
      tag.className = "route-tag";
      tag.setAttribute("aria-pressed", String(route.id === selected?.id));
      const id = document.createElement("b");
      id.textContent = route.id;
      tag.append(id, formatDuration(route.duration_s));
      tag.addEventListener("click", (event) => {
        event.stopPropagation();
        onSelect(route.id);
      });
      const middle = pointAt(route.geometry, milesAlong(route), route.distance_miles / 2);
      return new maplibregl.Marker({ element: tag, anchor: "bottom", offset: [0, -10] })
        .setLngLat(middle)
        .addTo(map);
    });
    return () => markers.forEach((marker) => marker.remove());
  }, [map, plan, selected, onSelect]);

  const painter = useMemo(() => (heatmap ? new HeatmapPainter(heatmap) : null), [heatmap]);

  useEffect(() => {
    if (!map || !painter) return;
    map.addSource("heatmap", {
      type: "canvas",
      canvas: painter.canvas,
      coordinates: painter.corners,
      animate: false,
    });
    // Under the roads and labels, so the map stays readable.
    const firstRoad = map.getStyle().layers.find((l) => l.type === "line" && l.id !== "waterway");
    map.addLayer(
      {
        id: "heatmap",
        type: "raster",
        source: "heatmap",
        paint: { "raster-fade-duration": 0, "raster-resampling": "linear" },
      },
      firstRoad?.id,
    );
    return () => {
      // The map is already gone if the whole view is unmounting.
      if (!map.style) return;
      map.removeLayer("heatmap");
      map.removeSource("heatmap");
    };
  }, [map, painter]);

  useEffect(() => {
    if (!map || !painter) return;
    painter.paint(layer, hour);
    // A static canvas source only uploads new pixels between play and pause.
    const source = map.getSource<maplibregl.CanvasSource>("heatmap")!;
    source.play();
    source.pause();
  }, [map, painter, layer, hour]);

  return (
    <>
      <div ref={container} className="map" role="region" aria-label="Route map" />
      {failed && <p className="map-failed" role="alert">The map didn't load. Reload the page to try again.</p>}
    </>
  );
}

function addRouteLayers(map: maplibregl.Map): void {
  map.addSource("routes", { type: "geojson", data: EMPTY });
  map.addSource("checkpoints", { type: "geojson", data: EMPTY });
  const firstLabel = map.getStyle().layers.find((layer) => layer.type === "symbol")?.id;
  const rounded = { "line-cap": "round", "line-join": "round" } as const;
  const isSelected: maplibregl.ExpressionSpecification = ["get", "selected"];

  map.addLayer(
    {
      id: "route-casing",
      type: "line",
      source: "routes",
      layout: { ...rounded, "line-sort-key": ["case", isSelected, 1, 0] },
      paint: {
        "line-color": ["case", isSelected, "#062f3a", "#ffffff"],
        "line-width": ["case", isSelected, 9, 6],
      },
    },
    firstLabel,
  );
  map.addLayer(
    {
      id: "routes",
      type: "line",
      source: "routes",
      layout: { ...rounded, "line-sort-key": ["case", isSelected, 1, 0] },
      paint: {
        "line-color": ["case", isSelected, ["get", "color"], "#6d8089"],
        "line-width": ["case", isSelected, 5, 3.5],
      },
    },
    firstLabel,
  );
  map.addLayer({
    id: "checkpoints",
    type: "circle",
    source: "checkpoints",
    layout: { "circle-sort-key": ["case", isSelected, 1, 0] },
    paint: {
      "circle-color": ["get", "color"],
      // Smaller when zoomed out, so close checkpoints do not hide the route's colors.
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ["case", isSelected, 3, 1.5], 7, ["case", isSelected, 6, 3.5]],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 4, ["case", isSelected, 0.5, 0.25], 7, ["case", isSelected, 2, 1]],
    },
  });
  map.addLayer({
    id: "checkpoint-etas",
    type: "symbol",
    source: "checkpoints",
    filter: isSelected,
    layout: {
      "text-field": ["get", "eta"],
      "text-font": ["Noto Sans Regular"],
      "text-size": 12,
      "text-anchor": "left",
      "text-offset": [0.9, 0],
    },
    paint: { "text-color": "#062f3a", "text-halo-color": "#ffffff", "text-halo-width": 1.6 },
  });
}

function colorOf(risk: Checkpoint["risk"]): string {
  return risk ? RISK_COLOR[risk] : UNKNOWN_COLOR;
}

function routeLines(plan: Plan, selected: Route | null): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: plan.routes.flatMap((route) =>
      splitByRisk(route).map((segment) => ({
        type: "Feature" as const,
        properties: {
          route: route.id,
          selected: route.id === selected?.id,
          color: colorOf(segment.risk),
        },
        geometry: { type: "LineString" as const, coordinates: segment.coordinates },
      })),
    ),
  };
}

function checkpoints(plan: Plan, selected: Route | null): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: plan.routes.flatMap((route) =>
      route.checkpoints.map((checkpoint, index) => ({
        type: "Feature" as const,
        properties: {
          route: route.id,
          index,
          selected: route.id === selected?.id,
          color: colorOf(checkpoint.risk),
          eta: formatTime(checkpoint.eta),
        },
        geometry: { type: "Point" as const, coordinates: [checkpoint.lon, checkpoint.lat] },
      })),
    ),
  };
}

function describe(route: Route, checkpoint: Checkpoint): HTMLElement {
  const box = document.createElement("div");
  const title = document.createElement("strong");
  title.textContent = `Route ${route.id}, mile ${Math.round(checkpoint.mile)}`;
  const eta = document.createElement("p");
  eta.textContent = `Arrives ${formatTime(checkpoint.eta)}`;
  const weather = document.createElement("p");
  weather.textContent = conditions(checkpoint);
  box.append(title, eta, weather);
  return box;
}
