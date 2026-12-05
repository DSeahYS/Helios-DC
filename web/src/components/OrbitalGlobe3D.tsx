import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { CrisisAOISpec, GroundStationSpec, TimestepTelemetry } from "../types";

const EARTH_RADIUS_M = 6_378_137.0;

interface OrbitalGlobe3DProps {
  telemetry: TimestepTelemetry[];
  tIdx: number;
  stations: GroundStationSpec[];
  aois: CrisisAOISpec[];
  selectedSatIdx: number;
  onSelectSat: (idx: number) => void;
}

function latLonToVec3(latDeg: number, lonDeg: number, radius: number): THREE.Vector3 {
  const latRad = (latDeg * Math.PI) / 180.0;
  const lonRad = (lonDeg * Math.PI) / 180.0;
  const cosLat = Math.cos(latRad);
  return new THREE.Vector3(
    radius * cosLat * Math.cos(lonRad),
    radius * Math.sin(latRad),
    -radius * cosLat * Math.sin(lonRad),
  );
}

function itrfToVec3(itrf: [number, number, number]): THREE.Vector3 {
  return new THREE.Vector3(
    itrf[0] / EARTH_RADIUS_M,
    itrf[2] / EARTH_RADIUS_M,
    -itrf[1] / EARTH_RADIUS_M,
  );
}

function buildGraticuleGeometry(radius: number): THREE.BufferGeometry {
  const vertices: number[] = [];
  for (let lat = -60; lat <= 60; lat += 30) {
    const segs = 72;
    for (let i = 0; i < segs; i++) {
      const a = latLonToVec3(lat, (i / segs) * 360 - 180, radius);
      const b = latLonToVec3(lat, ((i + 1) / segs) * 360 - 180, radius);
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }
  for (let lon = -180; lon < 180; lon += 30) {
    const segs = 48;
    for (let i = 0; i < segs; i++) {
      const latA = -90 + (i / segs) * 180;
      const latB = -90 + ((i + 1) / segs) * 180;
      const a = latLonToVec3(latA, lon, radius);
      const b = latLonToVec3(latB, lon, radius);
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(vertices, 3));
  return geom;
}

function buildSaaWireframeGeometry(radius: number): THREE.BufferGeometry {
  const latMin = -40;
  const latMax = 0;
  const lonMin = -90;
  const lonMax = 20;
  const latSteps = 8;
  const lonSteps = 14;
  const vertices: number[] = [];

  for (let i = 0; i <= latSteps; i++) {
    const lat = latMin + (i / latSteps) * (latMax - latMin);
    for (let j = 0; j < lonSteps; j++) {
      const a = latLonToVec3(lat, lonMin + (j / lonSteps) * (lonMax - lonMin), radius);
      const b = latLonToVec3(lat, lonMin + ((j + 1) / lonSteps) * (lonMax - lonMin), radius);
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }
  for (let j = 0; j <= lonSteps; j++) {
    const lon = lonMin + (j / lonSteps) * (lonMax - lonMin);
    for (let i = 0; i < latSteps; i++) {
      const a = latLonToVec3(latMin + (i / latSteps) * (latMax - latMin), lon, radius);
      const b = latLonToVec3(latMin + ((i + 1) / latSteps) * (latMax - latMin), lon, radius);
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(vertices, 3));
  return geom;
}

export function OrbitalGlobe3D({
  telemetry,
  tIdx,
  stations,
  aois,
  selectedSatIdx,
  onSelectSat,
}: OrbitalGlobe3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const currentStep = telemetry[tIdx] ?? telemetry[0] ?? null;

  const sceneRefs = useRef<{
    scene: THREE.Scene;
    satMeshes: THREE.Mesh[];
    selectedMarker: THREE.Mesh;
    islLines: THREE.LineSegments;
    downlinkLines: THREE.LineSegments;
    stationMeshes: Map<string, THREE.Mesh>;
    controls: OrbitControls;
    satGroup: THREE.Group;
    trailGroup: THREE.Group;
  } | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    } catch {
      setWebglFailed(true);
      return;
    }

    const width = Math.max(320, container.clientWidth);
    const height = Math.max(240, container.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x0b0d10, 1);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.05, 50);
    camera.position.set(2.3, 1.3, 2.3);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 1.45;
    controls.maxDistance = 6.5;
    controls.autoRotate = false;

    const ambient = new THREE.AmbientLight(0x475569, 0.85);
    scene.add(ambient);

    const sunLight = new THREE.DirectionalLight(0xf8fafc, 1.9);
    sunLight.position.set(6, 2.0, 4.0);
    scene.add(sunLight);

    const earthGeom = new THREE.SphereGeometry(1.0, 56, 40);
    const earthMat = new THREE.MeshPhongMaterial({
      color: 0x111824,
      emissive: 0x05070a,
      specular: 0x1e293b,
      shininess: 12,
    });
    scene.add(new THREE.Mesh(earthGeom, earthMat));

    const gratGeom = buildGraticuleGeometry(1.003);
    const gratMat = new THREE.LineBasicMaterial({
      color: 0x232832,
    });
    scene.add(new THREE.LineSegments(gratGeom, gratMat));

    const saaGeom = buildSaaWireframeGeometry(1.012);
    const saaMat = new THREE.LineBasicMaterial({
      color: 0xef4444,
      transparent: true,
      opacity: 0.72,
    });
    scene.add(new THREE.LineSegments(saaGeom, saaMat));

    const islGeom = new THREE.BufferGeometry();
    const islMat = new THREE.LineBasicMaterial({
      color: 0x06b6d4,
      transparent: true,
      opacity: 0.8,
    });
    const islLines = new THREE.LineSegments(islGeom, islMat);
    scene.add(islLines);

    const dlGeom = new THREE.BufferGeometry();
    const dlMat = new THREE.LineBasicMaterial({
      vertexColors: true,
      transparent: true,
      opacity: 0.9,
    });
    const downlinkLines = new THREE.LineSegments(dlGeom, dlMat);
    scene.add(downlinkLines);

    const trailGroup = new THREE.Group();
    scene.add(trailGroup);

    const satGroup = new THREE.Group();
    scene.add(satGroup);

    const selectedGeom = new THREE.OctahedronGeometry(0.032, 0);
    const selectedMat = new THREE.MeshBasicMaterial({
      color: 0x3b82f6,
      wireframe: true,
    });
    const selectedMarker = new THREE.Mesh(selectedGeom, selectedMat);
    selectedMarker.visible = false;
    scene.add(selectedMarker);

    const stationMeshes = new Map<string, THREE.Mesh>();
    const stGeom = new THREE.BoxGeometry(0.024, 0.024, 0.024);
    for (const st of stations) {
      const mat = new THREE.MeshBasicMaterial({ color: 0x64748b });
      const mesh = new THREE.Mesh(stGeom, mat);
      mesh.position.copy(latLonToVec3(st.lat_deg, st.lon_deg, 1.012));
      scene.add(mesh);
      stationMeshes.set(st.id, mesh);
    }

    const aoiMeshes: THREE.Mesh[] = [];
    const aoiGeom = new THREE.OctahedronGeometry(0.02, 0);
    for (const aoi of aois) {
      const mat = new THREE.MeshBasicMaterial({
        color: aoi.requires_clear_sky_optical_eo ? 0xef4444 : 0xeab308,
      });
      const mesh = new THREE.Mesh(aoiGeom, mat);
      mesh.position.copy(latLonToVec3(aoi.lat_deg, aoi.lon_deg, 1.015));
      scene.add(mesh);
      aoiMeshes.push(mesh);
    }

    sceneRefs.current = {
      scene,
      satMeshes: [],
      selectedMarker,
      islLines,
      downlinkLines,
      stationMeshes,
      controls,
      satGroup,
      trailGroup,
    };

    const handleResize = () => {
      if (!container) {
        return;
      }
      const w = Math.max(320, container.clientWidth);
      const h = Math.max(240, container.clientHeight);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", handleResize);

    let animId = 0;
    const renderLoop = () => {
      animId = window.requestAnimationFrame(renderLoop);
      controls.update();
      renderer.render(scene, camera);
    };
    renderLoop();

    return () => {
      window.cancelAnimationFrame(animId);
      window.removeEventListener("resize", handleResize);
      controls.dispose();
      earthGeom.dispose();
      earthMat.dispose();
      gratGeom.dispose();
      gratMat.dispose();
      saaGeom.dispose();
      saaMat.dispose();
      islGeom.dispose();
      islMat.dispose();
      dlGeom.dispose();
      dlMat.dispose();
      selectedGeom.dispose();
      selectedMat.dispose();
      stGeom.dispose();
      aoiGeom.dispose();
      for (const m of stationMeshes.values()) {
        (m.material as THREE.Material).dispose();
      }
      for (const m of aoiMeshes) {
        (m.material as THREE.Material).dispose();
      }
      for (const m of sceneRefs.current?.satMeshes ?? []) {
        m.geometry.dispose();
        (m.material as THREE.Material).dispose();
      }
      renderer.dispose();
      sceneRefs.current = null;
    };
  }, [stations, aois]);

  useEffect(() => {
    const refs = sceneRefs.current;
    if (!refs) {
      return;
    }
    while (refs.trailGroup.children.length > 0) {
      const child = refs.trailGroup.children[0] as THREE.Line;
      refs.trailGroup.remove(child);
      child.geometry.dispose();
      (child.material as THREE.Material).dispose();
    }
    if (telemetry.length < 2) {
      return;
    }
    const nSat = telemetry[0].sat_names.length;
    for (let s = 0; s < nSat; s++) {
      const pts: THREE.Vector3[] = [];
      for (let t = 0; t < telemetry.length; t++) {
        pts.push(itrfToVec3(telemetry[t].itrf_pos_m[s]));
      }
      const geom = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({
        color: s === selectedSatIdx ? 0x3b82f6 : 0x232832,
        transparent: true,
        opacity: s === selectedSatIdx ? 0.85 : 0.45,
      });
      refs.trailGroup.add(new THREE.Line(geom, mat));
    }
  }, [telemetry, selectedSatIdx]);

  useEffect(() => {
    const refs = sceneRefs.current;
    if (!refs || !currentStep) {
      return;
    }

    const nSat = currentStep.sat_names.length;
    if (refs.satMeshes.length !== nSat) {
      for (const old of refs.satMeshes) {
        refs.satGroup.remove(old);
        old.geometry.dispose();
        (old.material as THREE.Material).dispose();
      }
      refs.satMeshes = [];
      for (let i = 0; i < nSat; i++) {
        const geom = new THREE.SphereGeometry(0.018, 12, 10);
        const mat = new THREE.MeshBasicMaterial({ color: 0x22c55e });
        const mesh = new THREE.Mesh(geom, mat);
        refs.satGroup.add(mesh);
        refs.satMeshes.push(mesh);
      }
    }

    const satPositions: THREE.Vector3[] = [];
    const activeStationModes = new Map<string, string>();

    for (let i = 0; i < nSat; i++) {
      const pos = itrfToVec3(currentStep.itrf_pos_m[i]);
      satPositions.push(pos);
      const mesh = refs.satMeshes[i];
      mesh.position.copy(pos);

      let color = 0x22c55e;
      if (currentStep.is_saa[i]) {
        color = 0xef4444;
      } else if (currentStep.sun_fraction[i] < 0.5) {
        color = 0x64748b;
      }
      (mesh.material as THREE.MeshBasicMaterial).color.setHex(color);

      const ogsId = currentStep.best_ogs_id[i];
      const mode = currentStep.best_link_mode[i];
      if (ogsId && (mode === "optical" || mode === "rf")) {
        const prev = activeStationModes.get(ogsId);
        if (prev !== "optical") {
          activeStationModes.set(ogsId, mode);
        }
      }
    }

    if (nSat > 0) {
      const selIdx = Math.min(selectedSatIdx, nSat - 1);
      refs.selectedMarker.position.copy(satPositions[selIdx]);
      refs.selectedMarker.visible = true;
    } else {
      refs.selectedMarker.visible = false;
    }

    for (const [stId, stMesh] of refs.stationMeshes.entries()) {
      const mode = activeStationModes.get(stId);
      const mat = stMesh.material as THREE.MeshBasicMaterial;
      if (mode === "optical") {
        mat.color.setHex(0x22c55e);
      } else if (mode === "rf") {
        mat.color.setHex(0xeab308);
      } else {
        mat.color.setHex(0x64748b);
      }
    }

    const islVerts: number[] = [];
    for (const [u, v] of currentStep.isl_edges) {
      if (u < satPositions.length && v < satPositions.length) {
        const pu = satPositions[u];
        const pv = satPositions[v];
        islVerts.push(pu.x, pu.y, pu.z, pv.x, pv.y, pv.z);
      }
    }
    refs.islLines.geometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(islVerts, 3),
    );

    const dlVerts: number[] = [];
    const dlColors: number[] = [];
    const stationById = new Map<string, GroundStationSpec>(stations.map((s) => [s.id, s]));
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
      const pSat = satPositions[i];
      const pGs = latLonToVec3(st.lat_deg, st.lon_deg, 1.012);
      dlVerts.push(pSat.x, pSat.y, pSat.z, pGs.x, pGs.y, pGs.z);
      const col = mode === "optical" ? new THREE.Color(0x22c55e) : new THREE.Color(0xeab308);
      dlColors.push(col.r, col.g, col.b, col.r, col.g, col.b);
    }
    refs.downlinkLines.geometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(dlVerts, 3),
    );
    refs.downlinkLines.geometry.setAttribute(
      "color",
      new THREE.Float32BufferAttribute(dlColors, 3),
    );
  }, [currentStep, selectedSatIdx, stations]);

  const selectedSatInfo = useMemo(() => {
    if (!currentStep || currentStep.sat_names.length === 0) {
      return null;
    }
    const idx = Math.min(selectedSatIdx, currentStep.sat_names.length - 1);
    return {
      idx,
      name: currentStep.sat_names[idx],
      altKm: currentStep.alt_km[idx],
      sunFrac: currentStep.sun_fraction[idx],
      isSaa: currentStep.is_saa[idx],
      mode: currentStep.best_link_mode[idx],
      ogs: currentStep.best_ogs_id[idx],
      radK: currentStep.radiator_temp_k[idx],
      uEff: currentStep.goodput_u_eff[idx],
      nvmeTb: currentStep.nvme_buffer_tb[idx],
    };
  }, [currentStep, selectedSatIdx]);

  return (
    <div className="globe-canvas-wrap">
      {webglFailed ? (
        <svg viewBox="0 0 600 320" width="100%" height="100%" aria-label="ITRF Ground Track Projection">
          <rect width="600" height="320" fill="#0B0D10" />
          <rect
            x="150"
            y="160"
            width="183"
            height="71"
            fill="none"
            stroke="#EF4444"
            strokeWidth={1}
          />
          {stations.map((st) => {
            const x = ((st.lon_deg + 180) / 360) * 600;
            const y = ((90 - st.lat_deg) / 180) * 320;
            return <rect key={st.id} x={x - 3} y={y - 3} width={6} height={6} fill="#22C55E" />;
          })}
          {aois.map((aoi) => {
            const x = ((aoi.lon_deg + 180) / 360) * 600;
            const y = ((90 - aoi.lat_deg) / 180) * 320;
            return (
              <polygon
                key={aoi.id}
                points={`${x},${y - 4} ${x + 4},${y} ${x},${y + 4} ${x - 4},${y}`}
                fill="#EF4444"
              />
            );
          })}
          {currentStep?.lat_deg.map((lat, idx) => {
            const lon = currentStep.lon_deg[idx] ?? 0;
            const x = ((lon + 180) / 360) * 600;
            const y = ((90 - lat) / 180) * 320;
            return <circle key={idx} cx={x} cy={y} r={3.5} fill="#22C55E" />;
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
              onChange={(e) => onSelectSat(Number(e.target.value))}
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
              ALT {selectedSatInfo.altKm.toFixed(1)} km | SUN {(selectedSatInfo.sunFrac * 100).toFixed(0)}% | T_RAD{" "}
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
              {selectedSatInfo.ogs ? ` -> ${selectedSatInfo.ogs}` : ""} | NVME {selectedSatInfo.nvmeTb.toFixed(3)} TB
            </div>
          )}
        </div>

        <div className="hud-strip mono" style={{ fontSize: 10, textAlign: "right" }}>
          <div style={{ color: "var(--text-secondary)" }}>ITRF / SGP4</div>
          <div>{currentStep ? new Date(currentStep.timestamp_utc).toISOString().replace(".000Z", "Z") : "--"}</div>
          <div style={{ color: "var(--text-muted)" }}>
            ISL {currentStep ? currentStep.isl_edges.length : 0} | SAT {currentStep ? currentStep.sat_names.length : 0}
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
    </div>
  );
}
