import { useEffect, useState } from "react";
import type {
  CameraCommand,
  CrisisAOISpec,
  GroundStationSpec,
  OgsStationWithWeather,
  SatelliteMetadata,
  SelectedEntityRef,
  StationMetadata,
  TimestepTelemetry,
} from "../types";

interface EntityInspectorPanelProps {
  currentStep: TimestepTelemetry | null;
  satMetadata: SatelliteMetadata[];
  stations: GroundStationSpec[];
  stationMetadata: Record<string, StationMetadata>;
  ogsWeatherStations: OgsStationWithWeather[];
  aois: CrisisAOISpec[];
  selectedEntity: SelectedEntityRef;
  onSelectEntity: (ref: SelectedEntityRef) => void;
  onCameraCommand: (cmd: Omit<CameraCommand, "id">) => void;
}

type DirectoryKind = "satellite" | "station" | "aoi" | "isl" | "saa";

const EARTH_RADIUS_KM = 6378.137;
const GM_EARTH_KM3_S2 = 398600.4418;

function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = Math.PI / 180.0;
  const dLat = (lat2 - lat1) * toRad;
  const dLon = (lon2 - lon1) * toRad;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * toRad) * Math.cos(lat2 * toRad) * Math.sin(dLon / 2) ** 2;
  return 2.0 * EARTH_RADIUS_KM * Math.asin(Math.min(1.0, Math.sqrt(a)));
}

export function EntityInspectorPanel({
  currentStep,
  satMetadata,
  stations,
  stationMetadata,
  ogsWeatherStations,
  aois,
  selectedEntity,
  onSelectEntity,
  onCameraCommand,
}: EntityInspectorPanelProps) {
  const [directoryOverride, setDirectoryOverride] = useState<DirectoryKind | null>(null);
  useEffect(() => {
    setDirectoryOverride(null);
  }, [selectedEntity]);
  const activeDir: DirectoryKind = directoryOverride ?? selectedEntity.kind;

  const satNames = currentStep?.sat_names ?? [];
  const activeIsls = currentStep?.isl_edges ?? [];

  const weatherByStation = new Map<string, OgsStationWithWeather>(
    ogsWeatherStations.map((s) => [s.id, s]),
  );

  const selectedSatIdx =
    selectedEntity.kind === "satellite"
      ? Math.min(selectedEntity.satIdx, Math.max(0, satNames.length - 1))
      : 0;
  const selectedSatMeta = satMetadata[selectedSatIdx] ?? null;

  const selectedStation =
    selectedEntity.kind === "station"
      ? stations.find((s) => s.id === selectedEntity.stationId) ?? stations[0] ?? null
      : null;
  const selectedStationMeta = selectedStation ? stationMetadata[selectedStation.id] ?? null : null;
  const selectedStationWx = selectedStation
    ? weatherByStation.get(selectedStation.id)?.latest_weather ?? null
    : null;

  const selectedAoi =
    selectedEntity.kind === "aoi"
      ? aois.find((a) => a.id === selectedEntity.aoiId) ?? aois[0] ?? null
      : null;

  function renderSatelliteDetail() {
    if (!currentStep || satNames.length === 0) {
      return <div className="proof-box">No spacecraft telemetry loaded.</div>;
    }
    const i = selectedSatIdx;
    const lat = currentStep.lat_deg[i] ?? 0;
    const lon = currentStep.lon_deg[i] ?? 0;
    const altKm = currentStep.alt_km[i] ?? 500;
    const sunFrac = currentStep.sun_fraction[i] ?? 0;
    const isSaa = currentStep.is_saa[i] ?? false;
    const orbVelKmS = Math.sqrt(GM_EARTH_KM3_S2 / (EARTH_RADIUS_KM + altKm));
    const linkMode = currentStep.best_link_mode[i] ?? "blackout";
    const ogsId = currentStep.best_ogs_id[i] ?? null;

    return (
      <>
        <div className="section-block">
          <div className="section-block-header">
            <span>
              {satNames[i]} {selectedSatMeta ? `(NORAD ${selectedSatMeta.norad_cat_id})` : ""}
            </span>
            <div className="command-group">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  onCameraCommand({
                    type: "fly_sat",
                    lat,
                    lon,
                    alt_m: altKm * 1000.0,
                  })
                }
              >
                Fly To Spacecraft
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => onCameraCommand({ type: "reset" })}
              >
                Reset View
              </button>
            </div>
          </div>
          {selectedSatMeta && (
            <div className="inspector-narrative">
              <div className="mono" style={{ fontSize: 10, color: "var(--accent-hover)" }}>
                OPERATOR: {selectedSatMeta.operator} | COSPAR {selectedSatMeta.cospar_id || "--"}
              </div>
              <div>{selectedSatMeta.mission_summary}</div>
              <div style={{ color: "var(--text-secondary)" }}>
                <strong>Sensors:</strong> {selectedSatMeta.payload_sensors}
              </div>
              <div style={{ color: "var(--text-secondary)" }}>
                <strong>Helios-DC Role:</strong> {selectedSatMeta.helios_role}
              </div>
            </div>
          )}
        </div>

        <div className="section-block">
          <div className="section-block-header">
            <span>Live Physics &amp; Telemetry State (Step {currentStep.t_idx})</span>
            <span
              className={`status-tag ${
                isSaa ? "status-alert" : sunFrac >= 0.5 ? "status-nominal" : "status-muted"
              }`}
            >
              {isSaa ? "SAA TRANSIT" : sunFrac >= 0.5 ? "SUNLIT" : "ECLIPSE"}
            </span>
          </div>
          <table className="kv-table">
            <tbody>
              <tr>
                <td className="kv-key">Sub-Satellite Geodetic (Lat / Lon / Alt)</td>
                <td className="kv-val">
                  {lat.toFixed(3)} deg, {lon.toFixed(3)} deg, {altKm.toFixed(2)} km
                </td>
              </tr>
              <tr>
                <td className="kv-key">Orbital Speed / Period</td>
                <td className="kv-val">
                  {orbVelKmS.toFixed(3)} km/s /{" "}
                  {selectedSatMeta ? `${selectedSatMeta.period_min.toFixed(2)} min` : "--"}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Inclination / RAAN / Apogee x Perigee</td>
                <td className="kv-val">
                  {selectedSatMeta
                    ? `${selectedSatMeta.inclination_deg.toFixed(2)} deg / ${selectedSatMeta.raan_deg.toFixed(1)} deg / ${selectedSatMeta.apogee_km.toFixed(0)}x${selectedSatMeta.perigee_km.toFixed(0)} km`
                    : "--"}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Sunlit Fraction / SAA / Proton Flux</td>
                <td className="kv-val">
                  {(sunFrac * 100).toFixed(0)}% / {isSaa ? "INSIDE" : "CLEAR"} /{" "}
                  {(currentStep.proton_flux_cm2_s[i] ?? 0).toExponential(2)} cm-2s-1
                </td>
              </tr>
              <tr>
                <td className="kv-key">SEU Rate / Compute Goodput U_eff</td>
                <td className="kv-val" style={{ color: "var(--status-nominal)" }}>
                  {(currentStep.seu_rate_per_s[i] ?? 0).toExponential(2)} /s |{" "}
                  {(currentStep.goodput_u_eff[i] ?? 0).toFixed(4)}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Radiator Temp / Thermal Throttle</td>
                <td className="kv-val" style={{ color: "var(--series-thermal)" }}>
                  {(currentStep.radiator_temp_k[i] ?? 0).toFixed(2)} K (
                  {currentStep.thermal_throttled[i] ? "THROTTLED" : "NOMINAL"})
                </td>
              </tr>
              <tr>
                <td className="kv-key">IT Power / Solar Power / Battery SoC</td>
                <td className="kv-val">
                  {(currentStep.it_power_actual_kw[i] ?? 0).toFixed(2)} kW /{" "}
                  {(currentStep.solar_power_kw[i] ?? 0).toFixed(2)} kW /{" "}
                  {((currentStep.battery_soc[i] ?? 0) * 100).toFixed(1)}%
                </td>
              </tr>
              <tr>
                <td className="kv-key">Downlink Mode / Target OGS / Rate</td>
                <td className="kv-val">
                  {linkMode.toUpperCase()} {ogsId ? `(${ogsId})` : ""} /{" "}
                  {(currentStep.downlink_gbps[i] ?? 0).toFixed(2)} Gbps
                </td>
              </tr>
              <tr>
                <td className="kv-key">Link Margin (Optical / RF)</td>
                <td className="kv-val">
                  {(currentStep.optical_margin_db[i] ?? -99).toFixed(2)} dB /{" "}
                  {(currentStep.rf_margin_db[i] ?? -99).toFixed(2)} dB
                </td>
              </tr>
              <tr>
                <td className="kv-key">NVMe Buffer / Dropped Data</td>
                <td className="kv-val" style={{ color: "var(--series-buffer)" }}>
                  {(currentStep.nvme_buffer_tb[i] ?? 0).toFixed(4)} TB /{" "}
                  {(currentStep.nvme_dropped_gb[i] ?? 0).toFixed(3)} GB
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </>
    );
  }

  function renderStationDetail() {
    if (!selectedStation) {
      return <div className="proof-box">No ground station selected.</div>;
    }
    const connectedSats: string[] = [];
    if (currentStep) {
      currentStep.best_ogs_id.forEach((ogsId, idx) => {
        if (ogsId === selectedStation.id) {
          connectedSats.push(
            `${currentStep.sat_names[idx]} (${currentStep.best_link_mode[idx].toUpperCase()})`,
          );
        }
      });
    }

    return (
      <>
        <div className="section-block">
          <div className="section-block-header">
            <span>{selectedStation.name}</span>
            <div className="command-group">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  onCameraCommand({
                    type: "fly_ground",
                    lat: selectedStation.lat_deg,
                    lon: selectedStation.lon_deg,
                    height_m: 1800.0,
                  })
                }
              >
                Zoom Aerial z=16
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => onCameraCommand({ type: "reset" })}
              >
                Reset View
              </button>
            </div>
          </div>
          {selectedStationMeta && (
            <div className="inspector-narrative">
              <div className="mono" style={{ fontSize: 10, color: "var(--accent-hover)" }}>
                OPERATOR: {selectedStationMeta.operator} | ID {selectedStation.id}
              </div>
              <div>
                <strong>Hardware:</strong> {selectedStationMeta.hardware_summary}
              </div>
              <div style={{ color: "var(--text-secondary)" }}>
                <strong>Site Rationale:</strong> {selectedStationMeta.site_rationale}
              </div>
            </div>
          )}
        </div>

        <div className="section-block">
          <div className="section-block-header">
            <span>Ground Terminal Geometry &amp; Open-Meteo Atmosphere</span>
            <span
              className={`status-tag ${
                selectedStationWx && selectedStationWx.cloud_cover_pct >= 60
                  ? "status-caution"
                  : "status-nominal"
              }`}
            >
              {selectedStationWx ? `CLOUD ${selectedStationWx.cloud_cover_pct.toFixed(0)}%` : "CLEAR"}
            </span>
          </div>
          <table className="kv-table">
            <tbody>
              <tr>
                <td className="kv-key">Coordinates / Elevation</td>
                <td className="kv-val">
                  {selectedStation.lat_deg.toFixed(4)} deg, {selectedStation.lon_deg.toFixed(4)} deg (
                  {selectedStation.alt_m.toFixed(0)} m)
                </td>
              </tr>
              <tr>
                <td className="kv-key">Optical Rx Aperture / Elev Masks (Opt / RF)</td>
                <td className="kv-val">
                  {selectedStation.optical_rx_aperture_m.toFixed(2)} m /{" "}
                  {selectedStation.min_elev_opt_deg.toFixed(0)} deg /{" "}
                  {selectedStation.min_elev_rf_deg.toFixed(0)} deg
                </td>
              </tr>
              <tr>
                <td className="kv-key">550 km LEO Footprint Radius (Opt / RF)</td>
                <td className="kv-val">
                  {selectedStationMeta
                    ? `${(selectedStationMeta.optical_footprint_radius_m / 1000).toFixed(0)} km / ${(selectedStationMeta.rf_footprint_radius_m / 1000).toFixed(0)} km`
                    : "--"}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Cloud Layers (Total / Low / Mid / High)</td>
                <td className="kv-val">
                  {selectedStationWx
                    ? `${selectedStationWx.cloud_cover_pct.toFixed(0)}% / ${selectedStationWx.cloud_low_pct.toFixed(0)}% / ${selectedStationWx.cloud_mid_pct.toFixed(0)}% / ${selectedStationWx.cloud_high_pct.toFixed(0)}%`
                    : "--"}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Precipitation / Humidity / Visibility</td>
                <td className="kv-val">
                  {selectedStationWx
                    ? `${selectedStationWx.precipitation_mm_h.toFixed(2)} mm/h / ${selectedStationWx.relative_humidity_pct.toFixed(0)}% / ${selectedStationWx.visibility_m !== null ? `${(selectedStationWx.visibility_m / 1000).toFixed(1)} km` : "N/A"}`
                    : "--"}
                </td>
              </tr>
              <tr>
                <td className="kv-key">Active Downlinks at Step {currentStep?.t_idx ?? 0}</td>
                <td className="kv-val">
                  {connectedSats.length > 0 ? connectedSats.join(", ") : "NONE"}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </>
    );
  }

  function renderAoiDetail() {
    if (!selectedAoi) {
      return <div className="proof-box">No EONET hazard selected.</div>;
    }
    let nearestSat = "--";
    let nearestDistKm = 0;
    if (currentStep && currentStep.sat_names.length > 0) {
      let bestIdx = 0;
      let bestD = Number.POSITIVE_INFINITY;
      for (let i = 0; i < currentStep.sat_names.length; i++) {
        const d = haversineKm(
          selectedAoi.lat_deg,
          selectedAoi.lon_deg,
          currentStep.lat_deg[i] ?? 0,
          currentStep.lon_deg[i] ?? 0,
        );
        if (d < bestD) {
          bestD = d;
          bestIdx = i;
        }
      }
      nearestSat = currentStep.sat_names[bestIdx];
      nearestDistKm = bestD;
    }

    return (
      <>
        <div className="section-block">
          <div className="section-block-header">
            <span>{selectedAoi.name}</span>
            <div className="command-group">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  onCameraCommand({
                    type: "fly_ground",
                    lat: selectedAoi.lat_deg,
                    lon: selectedAoi.lon_deg,
                    height_m: Math.max(25_000.0, selectedAoi.radius_km * 2500.0),
                  })
                }
              >
                Zoom Hazard
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => onCameraCommand({ type: "reset" })}
              >
                Reset View
              </button>
            </div>
          </div>
          <div className="inspector-narrative">
            <div className="mono" style={{ fontSize: 10, color: "var(--status-alert)" }}>
              NASA EONET V3 | ID {selectedAoi.id} | CATEGORY {selectedAoi.category.toUpperCase()}
            </div>
            <div>
              Active Earth Observatory Natural Event Tracker target monitored for onboard AI
              triage compression ({selectedAoi.raw_frame_gb.toFixed(1)} GB raw scene reduced to{" "}
              {selectedAoi.triaged_alert_kb.toFixed(1)} KB signed alert).
            </div>
          </div>
        </div>

        <div className="section-block">
          <div className="section-block-header">
            <span>Hazard Geometry &amp; Edge Compression Parameters</span>
            <span
              className={`status-tag ${
                selectedAoi.requires_clear_sky_optical_eo ? "status-alert" : "status-caution"
              }`}
            >
              {selectedAoi.requires_clear_sky_optical_eo ? "OPTICAL EO" : "ALL-WEATHER SAR"}
            </span>
          </div>
          <table className="kv-table">
            <tbody>
              <tr>
                <td className="kv-key">Coordinates / Hazard Radius</td>
                <td className="kv-val">
                  {selectedAoi.lat_deg.toFixed(4)} deg, {selectedAoi.lon_deg.toFixed(4)} deg (
                  {selectedAoi.radius_km.toFixed(1)} km)
                </td>
              </tr>
              <tr>
                <td className="kv-key">Raw Frame vs Triaged Alert</td>
                <td className="kv-val">
                  {selectedAoi.raw_frame_gb.toFixed(1)} GB -&gt; {selectedAoi.triaged_alert_kb.toFixed(1)} KB
                </td>
              </tr>
              <tr>
                <td className="kv-key">Nearest Spacecraft (Ground Range)</td>
                <td className="kv-val">
                  {nearestSat} ({nearestDistKm.toFixed(0)} km)
                </td>
              </tr>
              <tr>
                <td className="kv-key">Event Timestamp (UTC)</td>
                <td className="kv-val">{selectedAoi.event_date_utc ?? "--"}</td>
              </tr>
              {selectedAoi.source_url && (
                <tr>
                  <td className="kv-key">NASA EONET Source</td>
                  <td className="kv-val">{selectedAoi.source_url}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </>
    );
  }

  function renderIslDetail() {
    if (!currentStep || activeIsls.length === 0) {
      return <div className="proof-box">No active optical ISL edges at current timestep.</div>;
    }
    const selPair =
      selectedEntity.kind === "isl"
        ? [selectedEntity.satA, selectedEntity.satB]
        : activeIsls[0];
    const [a, b] = selPair;
    const pA = currentStep.eci_pos_m[a];
    const pB = currentStep.eci_pos_m[b];
    const rangeKm =
      pA && pB
        ? Math.hypot(pA[0] - pB[0], pA[1] - pB[1], pA[2] - pB[2]) / 1000.0
        : 0;
    const lightDelayMs = (rangeKm * 1000.0 / 299_792_458.0) * 1000.0;

    return (
      <div className="section-block">
        <div className="section-block-header">
          <span>
            Optical ISL: {satNames[a] ?? `SAT-${a}`} &lt;-&gt; {satNames[b] ?? `SAT-${b}`}
          </span>
          <span className="status-tag status-nominal">CLEAR &gt;= 80 KM</span>
        </div>
        <div className="inspector-narrative">
          <div>
            1550 nm free-space optical inter-satellite laser link verified with tangent chord
            clearance at or above 80 km above Earth's WGS84 surface to avoid atmospheric
            scintillation and absorption.
          </div>
        </div>
        <table className="kv-table">
          <tbody>
            <tr>
              <td className="kv-key">Endpoint Nodes</td>
              <td className="kv-val">
                {satNames[a]} / {satNames[b]}
              </td>
            </tr>
            <tr>
              <td className="kv-key">3D Chord Range</td>
              <td className="kv-val">{rangeKm.toFixed(1)} km</td>
            </tr>
            <tr>
              <td className="kv-key">One-Way Vacuum Light Delay</td>
              <td className="kv-val">{lightDelayMs.toFixed(3)} ms</td>
            </tr>
            <tr>
              <td className="kv-key">Active Network Edges at Step {currentStep.t_idx}</td>
              <td className="kv-val">{activeIsls.length}</td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  }

  function renderSaaDetail() {
    const insideSats =
      currentStep?.sat_names.filter((_, idx) => currentStep.is_saa[idx]) ?? [];
    return (
      <div className="section-block">
        <div className="section-block-header">
          <span>South Atlantic Anomaly (SAA) Radiation Zone</span>
          <div className="command-group">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() =>
                onCameraCommand({
                  type: "fly_ground",
                  lat: -20.0,
                  lon: -35.0,
                  height_m: 9_500_000.0,
                })
              }
            >
              Focus SAA Zone
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => onCameraCommand({ type: "reset" })}
            >
              Reset View
            </button>
          </div>
        </div>
        <div className="inspector-narrative">
          <div>
            The inner Van Allen radiation belt dips closest to Earth's surface over the South
            Atlantic due to the ~500 km offset and 11 deg tilt of Earth's geomagnetic dipole. LEO
            compute spacecraft traversing this region experience elevated &gt;10 MeV trapped proton
            flux and single-event upsets (SEUs), triggering checkpoint rollback / ECC overhead or
            proactive workload migration.
          </div>
        </div>
        <table className="kv-table">
          <tbody>
            <tr>
              <td className="kv-key">Geographic Envelope</td>
              <td className="kv-val">40.0 S to 0.0 N | 90.0 W to 20.0 E</td>
            </tr>
            <tr>
              <td className="kv-key">Spacecraft Inside SAA (Step {currentStep?.t_idx ?? 0})</td>
              <td className="kv-val" style={{ color: insideSats.length > 0 ? "var(--status-alert)" : "var(--status-nominal)" }}>
                {insideSats.length > 0 ? insideSats.join(", ") : "NONE"}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <>
      <div className="toolbar-strip">
        <div className="segmented-group" role="group" aria-label="Entity Directory Filter">
          <button
            type="button"
            className={`seg-btn ${activeDir === "satellite" ? "active" : ""}`}
            onClick={() => {
              setDirectoryOverride("satellite");
              if (selectedEntity.kind !== "satellite") {
                onSelectEntity({ kind: "satellite", satIdx: 0 });
              }
            }}
          >
            Spacecraft ({satNames.length})
          </button>
          <button
            type="button"
            className={`seg-btn ${activeDir === "station" ? "active" : ""}`}
            onClick={() => {
              setDirectoryOverride("station");
              if (selectedEntity.kind !== "station" && stations[0]) {
                onSelectEntity({ kind: "station", stationId: stations[0].id });
              }
            }}
          >
            Stations ({stations.length})
          </button>
          <button
            type="button"
            className={`seg-btn ${activeDir === "aoi" ? "active" : ""}`}
            onClick={() => {
              setDirectoryOverride("aoi");
              if (selectedEntity.kind !== "aoi" && aois[0]) {
                onSelectEntity({ kind: "aoi", aoiId: aois[0].id });
              }
            }}
          >
            EONET ({aois.length})
          </button>
          <button
            type="button"
            className={`seg-btn ${activeDir === "isl" ? "active" : ""}`}
            onClick={() => {
              setDirectoryOverride("isl");
              if (selectedEntity.kind !== "isl" && activeIsls[0]) {
                onSelectEntity({ kind: "isl", satA: activeIsls[0][0], satB: activeIsls[0][1] });
              }
            }}
          >
            ISLs ({activeIsls.length})
          </button>
          <button
            type="button"
            className={`seg-btn ${activeDir === "saa" ? "active" : ""}`}
            onClick={() => {
              setDirectoryOverride("saa");
              onSelectEntity({ kind: "saa" });
            }}
          >
            SAA Zone
          </button>
        </div>
      </div>

      {activeDir === "satellite" && renderSatelliteDetail()}
      {activeDir === "station" && renderStationDetail()}
      {activeDir === "aoi" && renderAoiDetail()}
      {activeDir === "isl" && renderIslDetail()}
      {activeDir === "saa" && renderSaaDetail()}

      <div className="section-block table-scroll">
        {activeDir === "satellite" && (
          <table className="inspector-table">
            <thead>
              <tr>
                <th>Spacecraft</th>
                <th>Alt</th>
                <th>Sun</th>
                <th>Link</th>
                <th>U_eff</th>
              </tr>
            </thead>
            <tbody>
              {satNames.map((name, idx) => (
                <tr
                  key={`${name}-${idx}`}
                  className={selectedEntity.kind === "satellite" && selectedSatIdx === idx ? "selected-row" : undefined}
                  style={{ cursor: "pointer" }}
                  onClick={() => {
                    setDirectoryOverride(null);
                    onSelectEntity({ kind: "satellite", satIdx: idx });
                  }}
                >
                  <td className="mono">{name}</td>
                  <td className="mono">{(currentStep?.alt_km[idx] ?? 0).toFixed(1)} km</td>
                  <td className="mono">{((currentStep?.sun_fraction[idx] ?? 0) * 100).toFixed(0)}%</td>
                  <td className="mono">{(currentStep?.best_link_mode[idx] ?? "blackout").toUpperCase()}</td>
                  <td className="mono">{(currentStep?.goodput_u_eff[idx] ?? 0).toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {activeDir === "station" && (
          <table className="inspector-table">
            <thead>
              <tr>
                <th>OGS Terminal</th>
                <th>Aperture</th>
                <th>Cloud</th>
                <th>550km Opt</th>
              </tr>
            </thead>
            <tbody>
              {stations.map((st) => {
                const wx = weatherByStation.get(st.id)?.latest_weather;
                const meta = stationMetadata[st.id];
                return (
                  <tr
                    key={st.id}
                    className={
                      selectedEntity.kind === "station" && selectedEntity.stationId === st.id
                        ? "selected-row"
                        : undefined
                    }
                    style={{ cursor: "pointer" }}
                    onClick={() => {
                      setDirectoryOverride(null);
                      onSelectEntity({ kind: "station", stationId: st.id });
                    }}
                  >
                    <td>{st.name}</td>
                    <td className="mono">{st.optical_rx_aperture_m.toFixed(1)} m</td>
                    <td className="mono">{wx ? `${wx.cloud_cover_pct.toFixed(0)}%` : "--"}</td>
                    <td className="mono">
                      {meta ? `${(meta.optical_footprint_radius_m / 1000).toFixed(0)} km` : "--"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}

        {activeDir === "aoi" && (
          <table className="inspector-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>EONET Hazard</th>
                <th>Category</th>
                <th>Lat / Lon</th>
              </tr>
            </thead>
            <tbody>
              {aois.map((aoi) => (
                <tr
                  key={aoi.id}
                  className={
                    selectedEntity.kind === "aoi" && selectedEntity.aoiId === aoi.id
                      ? "selected-row"
                      : undefined
                  }
                  style={{ cursor: "pointer" }}
                  onClick={() => {
                    setDirectoryOverride(null);
                    onSelectEntity({ kind: "aoi", aoiId: aoi.id });
                  }}
                >
                  <td className="mono">{aoi.id}</td>
                  <td>{aoi.name}</td>
                  <td className="mono">{aoi.category}</td>
                  <td className="mono">
                    {aoi.lat_deg.toFixed(2)}, {aoi.lon_deg.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {activeDir === "isl" && (
          <table className="inspector-table">
            <thead>
              <tr>
                <th>Node A</th>
                <th>Node B</th>
                <th>Range</th>
                <th>Delay</th>
              </tr>
            </thead>
            <tbody>
              {activeIsls.slice(0, 60).map(([a, b]) => {
                const pA = currentStep?.eci_pos_m[a];
                const pB = currentStep?.eci_pos_m[b];
                const rangeKm =
                  pA && pB
                    ? Math.hypot(pA[0] - pB[0], pA[1] - pB[1], pA[2] - pB[2]) / 1000.0
                    : 0;
                const delayMs = (rangeKm * 1000.0 / 299_792_458.0) * 1000.0;
                const isSelected =
                  selectedEntity.kind === "isl" &&
                  selectedEntity.satA === a &&
                  selectedEntity.satB === b;
                return (
                  <tr
                    key={`${a}-${b}`}
                    className={isSelected ? "selected-row" : undefined}
                    style={{ cursor: "pointer" }}
                    onClick={() => {
                      setDirectoryOverride(null);
                      onSelectEntity({ kind: "isl", satA: a, satB: b });
                    }}
                  >
                    <td className="mono">{satNames[a] ?? `SAT-${a}`}</td>
                    <td className="mono">{satNames[b] ?? `SAT-${b}`}</td>
                    <td className="mono">{rangeKm.toFixed(0)} km</td>
                    <td className="mono">{delayMs.toFixed(2)} ms</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
