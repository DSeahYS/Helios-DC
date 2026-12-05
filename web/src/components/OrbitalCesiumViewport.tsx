import * as Cesium from "cesium";
import { Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type {
  CameraCommand,
  ConstellationSpec,
  CrisisAOISpec,
  GlobeViewMode,
  GroundStationSpec,
  MapImageryMode,
  SelectedEntityRef,
  StationMetadata,
  TimestepTelemetry,
} from "../types";

interface OrbitalCesiumViewportProps {
  telemetry: TimestepTelemetry[];
  tIdx: number;
  stations: GroundStationSpec[];
  stationMetadata: Record<string, StationMetadata>;
  aois: CrisisAOISpec[];
  constellations: ConstellationSpec[];
  selectedConstellation: string;
  onSelectConstellation: (group: string) => void;
  selectedEntity: SelectedEntityRef;
  onSelectEntity: (ref: SelectedEntityRef) => void;
  cameraCommand: CameraCommand | null;
  onResetCamera: () => void;
  viewportMaximized: boolean;
  onToggleMaximize: () => void;
  simLoading: boolean;
}

const DEFAULT_HOME_LON = -35.0;
const DEFAULT_HOME_LAT = 18.0;
const DEFAULT_HOME_ALT_M = 19_000_000.0;

function splitAntimeridianTrack(
  lats: number[],
  lons: number[],
  altsKm: number[],
): Cesium.Cartesian3[][] {
  const segments: Cesium.Cartesian3[][] = [];
  let current: Cesium.Cartesian3[] = [];
  for (let i = 0; i < lats.length; i++) {
    const lat = lats[i];
    const lon = lons[i];
    const altM = Math.max(80_000, (altsKm[i] ?? 500) * 1000.0);
    if (i > 0 && Math.abs(lon - lons[i - 1]) > 180.0) {
      if (current.length >= 2) {
        segments.push(current);
      }
      current = [];
    }
    current.push(Cesium.Cartesian3.fromDegrees(lon, lat, altM));
  }
  if (current.length >= 2) {
    segments.push(current);
  }
  return segments;
}

function parsePickedEntityRef(entityId: string): SelectedEntityRef | null {
  if (entityId.startsWith("sat-")) {
    const idx = Number.parseInt(entityId.slice(4), 10);
    return Number.isFinite(idx) ? { kind: "satellite", satIdx: idx } : null;
  }
  if (entityId.startsWith("nadir-")) {
    const idx = Number.parseInt(entityId.slice(6), 10);
    return Number.isFinite(idx) ? { kind: "satellite", satIdx: idx } : null;
  }
  if (entityId.startsWith("orbit-")) {
    const parts = entityId.split("-");
    const idx = Number.parseInt(parts[1] ?? "", 10);
    return Number.isFinite(idx) ? { kind: "satellite", satIdx: idx } : null;
  }
  if (entityId.startsWith("ogs-ring-opt-")) {
    return { kind: "station", stationId: entityId.slice("ogs-ring-opt-".length) };
  }
  if (entityId.startsWith("ogs-ring-rf-")) {
    return { kind: "station", stationId: entityId.slice("ogs-ring-rf-".length) };
  }
  if (entityId.startsWith("ogs-")) {
    return { kind: "station", stationId: entityId.slice(4) };
  }
  if (entityId.startsWith("aoi-")) {
    return { kind: "aoi", aoiId: entityId.slice(4) };
  }
  if (entityId.startsWith("isl-")) {
    const parts = entityId.split("-");
    const satA = Number.parseInt(parts[1] ?? "", 10);
    const satB = Number.parseInt(parts[2] ?? "", 10);
    if (Number.isFinite(satA) && Number.isFinite(satB)) {
      return { kind: "isl", satA, satB };
    }
  }
  if (entityId === "saa-zone") {
    return { kind: "saa" };
  }
  return null;
}

function buildImageryProviders(mode: MapImageryMode): Cesium.UrlTemplateImageryProvider[] {
  if (mode === "dark") {
    return [
      new Cesium.UrlTemplateImageryProvider({
        url: "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png",
        maximumLevel: 18,
        credit: "CARTO Dark",
      }),
    ];
  }
  const esriImagery = new Cesium.UrlTemplateImageryProvider({
    url: "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    maximumLevel: 19,
    credit: "Esri World Imagery",
  });
  if (mode === "satellite") {
    return [esriImagery];
  }
  const esriLabels = new Cesium.UrlTemplateImageryProvider({
    url: "https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
    maximumLevel: 19,
    credit: "Esri Boundaries & Places",
  });
  return [esriImagery, esriLabels];
}

export function OrbitalCesiumViewport({
  telemetry,
  tIdx,
  stations,
  stationMetadata,
  aois,
  constellations,
  selectedConstellation,
  onSelectConstellation,
  selectedEntity,
  onSelectEntity,
  cameraCommand,
  onResetCamera,
  viewportMaximized,
  onToggleMaximize,
  simLoading,
}: OrbitalCesiumViewportProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const creditRef = useRef<HTMLDivElement | null>(null);
  const viewerRef = useRef<Cesium.Viewer | null>(null);
  const lastCmdIdRef = useRef<number>(-1);
  const sourcesRef = useRef<{
    orbits: Cesium.CustomDataSource;
    sats: Cesium.CustomDataSource;
    stations: Cesium.CustomDataSource;
    aois: Cesium.CustomDataSource;
    isl: Cesium.CustomDataSource;
    saa: Cesium.CustomDataSource;
  } | null>(null);
  const onSelectEntityRef = useRef(onSelectEntity);
  onSelectEntityRef.current = onSelectEntity;

  const [webglFailed, setWebglFailed] = useState(false);
  const [viewMode, setViewMode] = useState<GlobeViewMode>("3d");
  const [imageryMode, setImageryMode] = useState<MapImageryMode>("hybrid");
  const [showOrbits, setShowOrbits] = useState(true);
  const [showIsl, setShowIsl] = useState(true);
  const [showOgsRings, setShowOgsRings] = useState(true);
  const [showSaa, setShowSaa] = useState(true);
  const [showEonet, setShowEonet] = useState(true);
  const viewModeRef = useRef<GlobeViewMode>(viewMode);
  viewModeRef.current = viewMode;

  const currentStep = telemetry[tIdx] ?? telemetry[0] ?? null;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    let viewer: Cesium.Viewer;
    try {
      viewer = new Cesium.Viewer(container, {
        animation: false,
        timeline: false,
        baseLayerPicker: false,
        geocoder: false,
        homeButton: false,
        infoBox: false,
        selectionIndicator: false,
        sceneModePicker: false,
        navigationHelpButton: false,
        fullscreenButton: false,
        baseLayer: false,
        terrainProvider: new Cesium.EllipsoidTerrainProvider(),
        creditContainer: creditRef.current ?? undefined,
        shouldAnimate: false,
        showRenderLoopErrors: false,
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    viewer.scene.backgroundColor = Cesium.Color.fromCssColorString("#0B0D10");
    viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString("#0B0D10");
    viewer.scene.globe.showGroundAtmosphere = true;
    viewer.scene.globe.enableLighting = true;
    if (viewer.scene.skyAtmosphere) {
      viewer.scene.skyAtmosphere.show = true;
    }

    for (const provider of buildImageryProviders("hybrid")) {
      viewer.imageryLayers.addImageryProvider(provider);
    }

    const saaSource = new Cesium.CustomDataSource("saa");
    const orbitsSource = new Cesium.CustomDataSource("orbits");
    const stationsSource = new Cesium.CustomDataSource("stations");
    const aoisSource = new Cesium.CustomDataSource("aois");
    const islSource = new Cesium.CustomDataSource("isl");
    const satsSource = new Cesium.CustomDataSource("sats");

    viewer.dataSources.add(saaSource);
    viewer.dataSources.add(orbitsSource);
    viewer.dataSources.add(stationsSource);
    viewer.dataSources.add(aoisSource);
    viewer.dataSources.add(islSource);
    viewer.dataSources.add(satsSource);

    saaSource.entities.add({
      id: "saa-zone",
      name: "South Atlantic Anomaly (SAA)",
      rectangle: {
        coordinates: Cesium.Rectangle.fromDegrees(-90.0, -40.0, 20.0, 0.0),
        material: Cesium.Color.fromCssColorString("#EF4444").withAlpha(0.14),
        outline: true,
        outlineColor: Cesium.Color.fromCssColorString("#EF4444").withAlpha(0.75),
        outlineWidth: 1.5,
        height: 2000.0,
      },
    });

    viewer.camera.setView({
      destination: Cesium.Cartesian3.fromDegrees(
        DEFAULT_HOME_LON,
        DEFAULT_HOME_LAT,
        DEFAULT_HOME_ALT_M,
      ),
    });

    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
    handler.setInputAction((movement: Cesium.ScreenSpaceEventHandler.PositionedEvent) => {
      const picked: unknown = viewer.scene.pick(movement.position);
      if (
        Cesium.defined(picked) &&
        typeof picked === "object" &&
        picked !== null &&
        "id" in picked
      ) {
        const entity = (picked as { id?: unknown }).id;
        if (entity instanceof Cesium.Entity && typeof entity.id === "string") {
          const parsed = parsePickedEntityRef(entity.id);
          if (parsed) {
            onSelectEntityRef.current(parsed);
          }
        }
      }
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

    viewerRef.current = viewer;
    sourcesRef.current = {
      orbits: orbitsSource,
      sats: satsSource,
      stations: stationsSource,
      aois: aoisSource,
      isl: islSource,
      saa: saaSource,
    };

    const resizeObserver = new ResizeObserver(() => {
      if (!viewer.isDestroyed()) {
        viewer.resize();
      }
    });
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      handler.destroy();
      if (!viewer.isDestroyed()) {
        viewer.destroy();
      }
      viewerRef.current = null;
      sourcesRef.current = null;
    };
  }, []);

  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      return;
    }
    viewer.imageryLayers.removeAll(true);
    for (const provider of buildImageryProviders(imageryMode)) {
      viewer.imageryLayers.addImageryProvider(provider);
    }
  }, [imageryMode]);

  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      return;
    }
    if (viewMode === "3d") {
      viewer.scene.morphTo3D(0.0);
    } else if (viewMode === "2d") {
      viewer.scene.morphTo2D(0.0);
    } else {
      viewer.scene.morphToColumbusView(0.0);
    }
    viewer.scene.globe.enableLighting = viewMode === "3d";
  }, [viewMode]);

  useEffect(() => {
    const sources = sourcesRef.current;
    if (!sources) {
      return;
    }
    sources.orbits.show = showOrbits;
    sources.isl.show = showIsl;
    sources.saa.show = showSaa;
    sources.aois.show = showEonet;
    for (const ent of sources.stations.entities.values) {
      if (ent.id.startsWith("ogs-ring-")) {
        ent.show = showOgsRings;
      }
    }
  }, [showOrbits, showIsl, showOgsRings, showSaa, showEonet]);

  useEffect(() => {
    const sources = sourcesRef.current;
    if (!sources) {
      return;
    }
    sources.aois.entities.removeAll();
    for (const aoi of aois) {
      const colHex = aoi.requires_clear_sky_optical_eo ? "#EF4444" : "#EAB308";
      const col = Cesium.Color.fromCssColorString(colHex);
      const isSelected = selectedEntity.kind === "aoi" && selectedEntity.aoiId === aoi.id;
      sources.aois.entities.add({
        id: `aoi-${aoi.id}`,
        name: aoi.name,
        position: Cesium.Cartesian3.fromDegrees(aoi.lon_deg, aoi.lat_deg, 500.0),
        point: {
          pixelSize: isSelected ? 11 : 7,
          color: col,
          outlineColor: isSelected
            ? Cesium.Color.fromCssColorString("#3B82F6")
            : Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: isSelected ? 2.5 : 1.5,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
        ellipse: {
          semiMajorAxis: Math.max(15_000, aoi.radius_km * 1000.0),
          semiMinorAxis: Math.max(15_000, aoi.radius_km * 1000.0),
          material: col.withAlpha(isSelected ? 0.24 : 0.12),
          outline: true,
          outlineColor: col.withAlpha(0.7),
          outlineWidth: 1,
          height: 500.0,
        },
        label: {
          text: aoi.id,
          font: '10px "IBM Plex Mono", monospace',
          fillColor: col,
          outlineColor: Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: 2,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
          pixelOffset: new Cesium.Cartesian2(0, -10),
          distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0.0, 12_000_000.0),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      });
    }
  }, [aois, selectedEntity]);

  useEffect(() => {
    const sources = sourcesRef.current;
    if (!sources) {
      return;
    }
    sources.orbits.entities.removeAll();
    sources.sats.entities.removeAll();
    if (telemetry.length === 0) {
      return;
    }
    const nSat = telemetry[0].sat_names.length;
    for (let s = 0; s < nSat; s++) {
      const lats = telemetry.map((step) => step.lat_deg[s] ?? 0);
      const lons = telemetry.map((step) => step.lon_deg[s] ?? 0);
      const alts = telemetry.map((step) => step.alt_km[s] ?? 500);
      const segs = splitAntimeridianTrack(lats, lons, alts);
      const isSelected = selectedEntity.kind === "satellite" && selectedEntity.satIdx === s;
      segs.forEach((positions, segIdx) => {
        sources.orbits.entities.add({
          id: `orbit-${s}-${segIdx}`,
          polyline: {
            positions,
            width: isSelected ? 2.2 : 1.0,
            material: Cesium.Color.fromCssColorString(isSelected ? "#3B82F6" : "#64748B").withAlpha(
              isSelected ? 0.92 : 0.42,
            ),
            arcType: Cesium.ArcType.NONE,
          },
        });
      });

      const initLat = lats[0] ?? 0;
      const initLon = lons[0] ?? 0;
      const initAltM = (alts[0] ?? 500) * 1000.0;
      const satPos = Cesium.Cartesian3.fromDegrees(initLon, initLat, initAltM);
      const groundPos = Cesium.Cartesian3.fromDegrees(initLon, initLat, 0.0);

      sources.sats.entities.add({
        id: `sat-${s}`,
        name: telemetry[0].sat_names[s],
        position: satPos,
        point: {
          pixelSize: isSelected ? 11 : 7,
          color: Cesium.Color.fromCssColorString("#22C55E"),
          outlineColor: Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: 1.5,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
        label: {
          text: telemetry[0].sat_names[s],
          font: '10px "IBM Plex Mono", monospace',
          fillColor: Cesium.Color.fromCssColorString("#E6E9EF"),
          outlineColor: Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: 2,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
          pixelOffset: new Cesium.Cartesian2(0, -10),
          distanceDisplayCondition: new Cesium.DistanceDisplayCondition(
            0.0,
            isSelected ? 40_000_000.0 : 14_000_000.0,
          ),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      });

      sources.sats.entities.add({
        id: `nadir-${s}`,
        polyline: {
          positions: [satPos, groundPos],
          width: 1.0,
          material: Cesium.Color.fromCssColorString("#3B82F6").withAlpha(isSelected ? 0.65 : 0.0),
          arcType: Cesium.ArcType.NONE,
        },
      });
    }
  }, [telemetry, selectedEntity]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const sources = sourcesRef.current;
    if (!viewer || viewer.isDestroyed() || !sources || !currentStep) {
      return;
    }

    try {
      viewer.clock.currentTime = Cesium.JulianDate.fromIso8601(currentStep.timestamp_utc);
    } catch {
      // Ignore unparseable timestamp strings
    }

    const nSat = currentStep.sat_names.length;
    const satCartesians: Cesium.Cartesian3[] = [];
    const activeStationModes = new Map<string, string>();

    for (let i = 0; i < nSat; i++) {
      const lat = currentStep.lat_deg[i] ?? 0;
      const lon = currentStep.lon_deg[i] ?? 0;
      const altM = Math.max(80_000, (currentStep.alt_km[i] ?? 500) * 1000.0);
      const pos = Cesium.Cartesian3.fromDegrees(lon, lat, altM);
      const groundPos = Cesium.Cartesian3.fromDegrees(lon, lat, 0.0);
      satCartesians.push(pos);

      const isSelected = selectedEntity.kind === "satellite" && selectedEntity.satIdx === i;
      let colHex = "#22C55E";
      if (isSelected) {
        colHex = "#3B82F6";
      } else if (currentStep.is_saa[i]) {
        colHex = "#EF4444";
      } else if ((currentStep.sun_fraction[i] ?? 1) < 0.5) {
        colHex = "#64748B";
      }

      const satEnt = sources.sats.entities.getById(`sat-${i}`);
      if (satEnt) {
        satEnt.position = new Cesium.ConstantPositionProperty(pos);
        if (satEnt.point) {
          satEnt.point.color = new Cesium.ConstantProperty(Cesium.Color.fromCssColorString(colHex));
          satEnt.point.pixelSize = new Cesium.ConstantProperty(isSelected ? 12 : 7);
          satEnt.point.outlineColor = new Cesium.ConstantProperty(
            Cesium.Color.fromCssColorString(isSelected ? "#E6E9EF" : "#0B0D10"),
          );
        }
        if (satEnt.label) {
          satEnt.label.distanceDisplayCondition = new Cesium.ConstantProperty(
            new Cesium.DistanceDisplayCondition(0.0, isSelected ? 45_000_000.0 : 14_000_000.0),
          );
        }
      }

      const nadirEnt = sources.sats.entities.getById(`nadir-${i}`);
      if (nadirEnt && nadirEnt.polyline) {
        nadirEnt.polyline.positions = new Cesium.ConstantProperty([pos, groundPos]);
        nadirEnt.polyline.material = new Cesium.ColorMaterialProperty(
          Cesium.Color.fromCssColorString("#3B82F6").withAlpha(
            isSelected && viewMode !== "2d" ? 0.65 : 0.0,
          ),
        );
      }

      const ogsId = currentStep.best_ogs_id[i];
      const mode = currentStep.best_link_mode[i];
      if (ogsId && (mode === "optical" || mode === "rf")) {
        const prev = activeStationModes.get(ogsId);
        if (prev !== "optical") {
          activeStationModes.set(ogsId, mode);
        }
      }
    }

    sources.stations.entities.removeAll();
    const stationById = new Map<string, GroundStationSpec>(stations.map((s) => [s.id, s]));

    for (const st of stations) {
      const meta = stationMetadata[st.id];
      const optRadiusM = meta?.optical_footprint_radius_m ?? 1_126_000.0;
      const rfRadiusM = meta?.rf_footprint_radius_m ?? 1_682_000.0;
      const activeMode = activeStationModes.get(st.id);
      const isSelected = selectedEntity.kind === "station" && selectedEntity.stationId === st.id;
      const stColHex = isSelected
        ? "#3B82F6"
        : activeMode === "optical"
          ? "#22C55E"
          : activeMode === "rf"
            ? "#EAB308"
            : "#8F99A8";
      const stPos = Cesium.Cartesian3.fromDegrees(st.lon_deg, st.lat_deg, Math.max(0, st.alt_m));

      sources.stations.entities.add({
        id: `ogs-${st.id}`,
        name: st.name,
        position: stPos,
        point: {
          pixelSize: isSelected ? 11 : 8,
          color: Cesium.Color.fromCssColorString(stColHex),
          outlineColor: Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: 1.5,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
        label: {
          text: st.id.replace("ogs-", "").toUpperCase(),
          font: '10px "IBM Plex Mono", monospace',
          fillColor: Cesium.Color.fromCssColorString(stColHex),
          outlineColor: Cesium.Color.fromCssColorString("#0B0D10"),
          outlineWidth: 2,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          verticalOrigin: Cesium.VerticalOrigin.TOP,
          pixelOffset: new Cesium.Cartesian2(0, 8),
          distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0.0, 22_000_000.0),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      });

      sources.stations.entities.add({
        id: `ogs-ring-opt-${st.id}`,
        position: Cesium.Cartesian3.fromDegrees(st.lon_deg, st.lat_deg, 100.0),
        show: showOgsRings,
        ellipse: {
          semiMajorAxis: optRadiusM,
          semiMinorAxis: optRadiusM,
          material: Cesium.Color.fromCssColorString("#22C55E").withAlpha(isSelected ? 0.1 : 0.04),
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString("#22C55E").withAlpha(0.5),
          outlineWidth: 1.0,
          height: 100.0,
        },
      });

      sources.stations.entities.add({
        id: `ogs-ring-rf-${st.id}`,
        position: Cesium.Cartesian3.fromDegrees(st.lon_deg, st.lat_deg, 50.0),
        show: showOgsRings,
        ellipse: {
          semiMajorAxis: rfRadiusM,
          semiMinorAxis: rfRadiusM,
          material: Cesium.Color.TRANSPARENT,
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString("#EAB308").withAlpha(0.38),
          outlineWidth: 1.0,
          height: 50.0,
        },
      });
    }

    for (let i = 0; i < nSat; i++) {
      const ogsId = currentStep.best_ogs_id[i];
      const mode = currentStep.best_link_mode[i];
      if (!ogsId || (mode !== "optical" && mode !== "rf")) {
        continue;
      }
      const st = stationById.get(ogsId);
      if (!st) {
        continue;
      }
      const gsPos = Cesium.Cartesian3.fromDegrees(st.lon_deg, st.lat_deg, Math.max(0, st.alt_m));
      const dlHex = mode === "optical" ? "#22C55E" : "#EAB308";
      sources.stations.entities.add({
        id: `dl-${i}-${st.id}`,
        polyline: {
          positions: [satCartesians[i], gsPos],
          width: mode === "optical" ? 2.0 : 1.5,
          material: Cesium.Color.fromCssColorString(dlHex).withAlpha(0.9),
          arcType: viewMode === "3d" ? Cesium.ArcType.NONE : Cesium.ArcType.GEODESIC,
        },
      });
    }

    sources.isl.entities.removeAll();
    for (const [u, v] of currentStep.isl_edges) {
      if (u >= satCartesians.length || v >= satCartesians.length) {
        continue;
      }
      const isSelected =
        selectedEntity.kind === "isl" &&
        ((selectedEntity.satA === u && selectedEntity.satB === v) ||
          (selectedEntity.satA === v && selectedEntity.satB === u));
      sources.isl.entities.add({
        id: `isl-${u}-${v}`,
        name: `ISL ${currentStep.sat_names[u]} <-> ${currentStep.sat_names[v]}`,
        polyline: {
          positions: [satCartesians[u], satCartesians[v]],
          width: isSelected ? 2.8 : 1.3,
          material: Cesium.Color.fromCssColorString(isSelected ? "#60A5FA" : "#06B6D4").withAlpha(
            isSelected ? 0.95 : 0.72,
          ),
          arcType: viewMode === "3d" ? Cesium.ArcType.NONE : Cesium.ArcType.GEODESIC,
        },
      });
    }
  }, [currentStep, stations, stationMetadata, selectedEntity, viewMode, showOgsRings]);

  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || !cameraCommand) {
      return;
    }
    if (cameraCommand.id === lastCmdIdRef.current) {
      return;
    }
    lastCmdIdRef.current = cameraCommand.id;
    if (cameraCommand.type === "reset") {
      viewer.camera.flyTo({
        destination: Cesium.Cartesian3.fromDegrees(
          DEFAULT_HOME_LON,
          DEFAULT_HOME_LAT,
          DEFAULT_HOME_ALT_M,
        ),
        duration: 0.9,
      });
      return;
    }
    if (
      cameraCommand.lat !== undefined &&
      cameraCommand.lon !== undefined
    ) {
      const targetHeight =
        cameraCommand.type === "fly_ground"
          ? (cameraCommand.height_m ?? 1800.0)
          : Math.max(400_000.0, cameraCommand.alt_m ?? 550_000.0) + 1_800_000.0;

      viewer.camera.flyTo({
        destination: Cesium.Cartesian3.fromDegrees(
          cameraCommand.lon,
          cameraCommand.lat,
          targetHeight,
        ),
        orientation:
          cameraCommand.type === "fly_ground" && viewModeRef.current === "3d"
            ? {
                heading: 0.0,
                pitch: Cesium.Math.toRadians(-60.0),
                roll: 0.0,
              }
            : undefined,
        duration: 1.0,
      });
    }
  }, [cameraCommand]);

  const activeSatIdx =
    selectedEntity.kind === "satellite"
      ? Math.min(selectedEntity.satIdx, Math.max(0, (currentStep?.sat_names.length ?? 1) - 1))
      : 0;

  const selectedSatInfo = useMemo(() => {
    if (!currentStep || currentStep.sat_names.length === 0) {
      return null;
    }
    return {
      idx: activeSatIdx,
      name: currentStep.sat_names[activeSatIdx],
      altKm: currentStep.alt_km[activeSatIdx] ?? 0,
      sunFrac: currentStep.sun_fraction[activeSatIdx] ?? 0,
      radK: currentStep.radiator_temp_k[activeSatIdx] ?? 0,
      uEff: currentStep.goodput_u_eff[activeSatIdx] ?? 0,
      mode: currentStep.best_link_mode[activeSatIdx] ?? "blackout",
      ogs: currentStep.best_ogs_id[activeSatIdx] ?? null,
      nvmeTb: currentStep.nvme_buffer_tb[activeSatIdx] ?? 0,
    };
  }, [currentStep, activeSatIdx]);

  return (
    <div style={{ display: "flex", flexDirection: "column", flex: 1, minHeight: 0 }}>
      <div className="viewport-control-strip">
        <div className="command-group">
          <div className="segmented-group" role="group" aria-label="Globe View Mode">
            <button
              type="button"
              className={`seg-btn ${viewMode === "3d" ? "active" : ""}`}
              onClick={() => setViewMode("3d")}
            >
              3D GLOBE
            </button>
            <button
              type="button"
              className={`seg-btn ${viewMode === "2d" ? "active" : ""}`}
              onClick={() => setViewMode("2d")}
            >
              2D MAP
            </button>
            <button
              type="button"
              className={`seg-btn ${viewMode === "2.5d" ? "active" : ""}`}
              onClick={() => setViewMode("2.5d")}
            >
              2.5D
            </button>
          </div>

          <select
            className="select-input"
            aria-label="Map Imagery Mode"
            value={imageryMode}
            onChange={(e) => setImageryMode(e.target.value as MapImageryMode)}
          >
            <option value="hybrid">Hybrid Satellite</option>
            <option value="satellite">Raw Satellite</option>
            <option value="dark">Dark Tactical</option>
          </select>

          <select
            className="select-input"
            aria-label="Constellation Selector"
            disabled={simLoading}
            value={selectedConstellation}
            onChange={(e) => onSelectConstellation(e.target.value)}
          >
            {constellations.length === 0 ? (
              <option value="scenario-default">Scenario Default</option>
            ) : (
              constellations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} ({c.sat_count})
                </option>
              ))
            )}
          </select>
        </div>

        <div className="command-group">
          <button
            type="button"
            className={`chip-btn ${showOrbits ? "active" : ""}`}
            onClick={() => setShowOrbits((v) => !v)}
          >
            ORBITS
          </button>
          <button
            type="button"
            className={`chip-btn ${showIsl ? "active" : ""}`}
            onClick={() => setShowIsl((v) => !v)}
          >
            ISL
          </button>
          <button
            type="button"
            className={`chip-btn ${showOgsRings ? "active" : ""}`}
            onClick={() => setShowOgsRings((v) => !v)}
          >
            OGS RINGS
          </button>
          <button
            type="button"
            className={`chip-btn ${showSaa ? "active" : ""}`}
            onClick={() => setShowSaa((v) => !v)}
          >
            SAA
          </button>
          <button
            type="button"
            className={`chip-btn ${showEonet ? "active" : ""}`}
            onClick={() => setShowEonet((v) => !v)}
          >
            EONET
          </button>
          <button type="button" className="chip-btn" onClick={onResetCamera}>
            Reset View
          </button>
          <button
            type="button"
            className={`chip-btn ${viewportMaximized ? "active" : ""}`}
            onClick={onToggleMaximize}
            aria-label={viewportMaximized ? "Restore Split View" : "Maximize Viewport"}
          >
            {viewportMaximized ? (
              <Minimize2 size={12} strokeWidth={1.5} />
            ) : (
              <Maximize2 size={12} strokeWidth={1.5} />
            )}
            {viewportMaximized ? "Split View" : "Maximize"}
          </button>
        </div>
      </div>

      <div className="globe-canvas-wrap">
        {webglFailed ? (
          <svg
            viewBox="0 0 600 320"
            width="100%"
            height="100%"
            aria-label="ITRF Ground Track Projection"
          >
            <rect width="600" height="320" fill="#0B0D10" />
            {showSaa && (
              <rect
                x="150"
                y="160"
                width="183"
                height="71"
                fill="rgba(239,68,68,0.14)"
                stroke="#EF4444"
                strokeWidth={1}
                style={{ cursor: "pointer" }}
                onClick={() => onSelectEntity({ kind: "saa" })}
              />
            )}
            {stations.map((st) => {
              const x = ((st.lon_deg + 180) / 360) * 600;
              const y = ((90 - st.lat_deg) / 180) * 320;
              return (
                <rect
                  key={st.id}
                  x={x - 3}
                  y={y - 3}
                  width={6}
                  height={6}
                  fill="#22C55E"
                  style={{ cursor: "pointer" }}
                  onClick={() => onSelectEntity({ kind: "station", stationId: st.id })}
                />
              );
            })}
            {showEonet &&
              aois.map((aoi) => {
                const x = ((aoi.lon_deg + 180) / 360) * 600;
                const y = ((90 - aoi.lat_deg) / 180) * 320;
                return (
                  <polygon
                    key={aoi.id}
                    points={`${x},${y - 4} ${x + 4},${y} ${x},${y + 4} ${x - 4},${y}`}
                    fill="#EF4444"
                    style={{ cursor: "pointer" }}
                    onClick={() => onSelectEntity({ kind: "aoi", aoiId: aoi.id })}
                  />
                );
              })}
            {currentStep?.lat_deg.map((lat, idx) => {
              const lon = currentStep.lon_deg[idx] ?? 0;
              const x = ((lon + 180) / 360) * 600;
              const y = ((90 - lat) / 180) * 320;
              return (
                <circle
                  key={idx}
                  cx={x}
                  cy={y}
                  r={4}
                  fill={selectedEntity.kind === "satellite" && selectedEntity.satIdx === idx ? "#3B82F6" : "#22C55E"}
                  style={{ cursor: "pointer" }}
                  onClick={() => onSelectEntity({ kind: "satellite", satIdx: idx })}
                />
              );
            })}
          </svg>
        ) : (
          <div ref={containerRef} style={{ width: "100%", height: "100%" }} />
        )}

        <div className="globe-overlay-top">
          <div className="hud-strip">
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
              <span className="mono" style={{ color: "var(--text-muted)" }}>
                NODE
              </span>
              <select
                className="select-input"
                aria-label="Spacecraft Selector"
                value={selectedSatInfo?.idx ?? 0}
                onChange={(e) => onSelectEntity({ kind: "satellite", satIdx: Number(e.target.value) })}
              >
                {(currentStep?.sat_names ?? []).map((name, i) => (
                  <option key={`${name}-${i}`} value={i}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            {selectedSatInfo && (
              <div className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                ALT {selectedSatInfo.altKm.toFixed(1)} km | SUN{" "}
                {(selectedSatInfo.sunFrac * 100).toFixed(0)}% | T_RAD{" "}
                {selectedSatInfo.radK.toFixed(1)} K | U_EFF {selectedSatInfo.uEff.toFixed(4)}
                <br />
                LINK{" "}
                <span
                  style={{
                    color:
                      selectedSatInfo.mode === "optical"
                        ? "var(--status-nominal)"
                        : selectedSatInfo.mode === "rf"
                          ? "var(--status-caution)"
                          : "var(--status-alert)",
                  }}
                >
                  {selectedSatInfo.mode.toUpperCase()}
                </span>
                {selectedSatInfo.ogs ? ` -> ${selectedSatInfo.ogs}` : ""} | NVME{" "}
                {selectedSatInfo.nvmeTb.toFixed(3)} TB
              </div>
            )}
          </div>

          <div className="hud-strip mono" style={{ fontSize: 10, textAlign: "right" }}>
            <div style={{ color: "var(--text-secondary)" }}>CESIUM WGS84 / SGP4</div>
            <div>
              {currentStep
                ? new Date(currentStep.timestamp_utc).toISOString().replace(".000Z", "Z")
                : "--"}
            </div>
            <div style={{ color: "var(--text-muted)" }}>
              ISL {currentStep ? currentStep.isl_edges.length : 0} | SAT{" "}
              {currentStep ? currentStep.sat_names.length : 0}
            </div>
          </div>
        </div>

        <div className="globe-legend-bar mono">
          <span className="legend-item">
            <span className="swatch" style={{ background: "var(--status-nominal)" }} /> SUNLIT / OPTICAL
          </span>
          <span className="legend-item">
            <span className="swatch" style={{ background: "var(--status-eclipse)" }} /> ECLIPSE
          </span>
          <span className="legend-item">
            <span className="swatch" style={{ background: "var(--status-caution)" }} /> RF FALLBACK
          </span>
          <span className="legend-item">
            <span className="swatch" style={{ background: "var(--status-alert)" }} /> SAA / EONET
          </span>
          <span className="legend-item">
            <span className="swatch" style={{ background: "var(--series-buffer)" }} /> ISL
          </span>
        </div>

        <div ref={creditRef} className="cesium-credit-bar mono" />
      </div>
    </div>
  );
}
