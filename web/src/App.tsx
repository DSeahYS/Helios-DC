import {
  ChevronLeft,
  ChevronRight,
  Download,
  Pause,
  Play,
  RefreshCw,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  fetchHealth,
  fetchLiveFeeds,
  fetchPresets,
  runDbMigrate,
  runMdao,
  runMigration,
  runSimulate,
  runStorm,
  runTriage,
  syncLiveCache,
} from "./api";
import { DaylightMigrationPanel } from "./components/DaylightMigrationPanel";
import { MdaoInspectorPanel } from "./components/MdaoInspectorPanel";
import { OrbitalGlobe3D } from "./components/OrbitalGlobe3D";
import { PlanetaryTriagePanel } from "./components/PlanetaryTriagePanel";
import { ProvenanceDbPanel } from "./components/ProvenanceDbPanel";
import { StormRiskPanel } from "./components/StormRiskPanel";
import { TelemetryCharts } from "./components/TelemetryCharts";
import { getSupabaseClient } from "./supabase";
import type {
  DaylightMigrationReport,
  DbMigrateResponse,
  HealthResponse,
  LiveFeedsResponse,
  MdaoAnalyzeResponse,
  PlanetaryTriageReport,
  PresetSpec,
  SimulateResponse,
  StormRiskReport,
} from "./types";

type OperationalTab = "mdao" | "triage" | "migration" | "storm" | "provenance";

export function App() {
  const [presets, setPresets] = useState<PresetSpec[]>([]);
  const [selectedPreset, setSelectedPreset] = useState<string>("tanager-eonet-triage");
  const [launchCost, setLaunchCost] = useState<number>(2500);
  const [gridDelay, setGridDelay] = useState<number>(61);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [liveFeeds, setLiveFeeds] = useState<LiveFeedsResponse | null>(null);
  const [simData, setSimData] = useState<SimulateResponse | null>(null);
  const [triageData, setTriageData] = useState<PlanetaryTriageReport | null>(null);
  const [migrationData, setMigrationData] = useState<DaylightMigrationReport | null>(null);
  const [stormMode, setStormMode] = useState<"may2024_g5" | "live_current">("may2024_g5");
  const [stormData, setStormData] = useState<StormRiskReport | null>(null);
  const [mdaoData, setMdaoData] = useState<MdaoAnalyzeResponse | null>(null);
  const [migrateResult, setMigrateResult] = useState<DbMigrateResponse | null>(null);

  const [activeTab, setActiveTab] = useState<OperationalTab>("mdao");
  const [tIdx, setTIdx] = useState<number>(0);
  const [playing, setPlaying] = useState<boolean>(false);
  const [selectedSatIdx, setSelectedSatIdx] = useState<number>(0);

  const [offlineFallback, setOfflineFallback] = useState<boolean>(false);
  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [triageLoading, setTriageLoading] = useState<boolean>(false);
  const [migrationLoading, setMigrationLoading] = useState<boolean>(false);
  const [stormLoading, setStormLoading] = useState<boolean>(false);
  const [mdaoLoading, setMdaoLoading] = useState<boolean>(false);
  const [syncing, setSyncing] = useState<boolean>(false);
  const [dbMigrating, setDbMigrating] = useState<boolean>(false);

  const hasBrowserSupabase = getSupabaseClient() !== null;

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      setSimLoading(true);
      const [hRes, pRes, fRes, sRes, mRes] = await Promise.all([
        fetchHealth(),
        fetchPresets(),
        fetchLiveFeeds(),
        runSimulate({
          preset_id: "tanager-eonet-triage",
          launch_cost_usd_per_kg: 2500,
          grid_delay_months: 61,
        }),
        runMdao(),
      ]);
      if (!active) {
        return;
      }
      setHealth(hRes.data);
      setPresets(pRes.data);
      setLiveFeeds(fRes.data);
      setSimData(sRes.data);
      setMdaoData(mRes.data);
      setOfflineFallback(hRes.offlineFallback || sRes.offlineFallback);
      setSimLoading(false);
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const telemetryLen = simData?.telemetry.length ?? 0;
    if (!playing || telemetryLen <= 1) {
      return;
    }
    const timer = window.setInterval(() => {
      setTIdx((prev) => (prev + 1) % telemetryLen);
    }, 350);
    return () => {
      window.clearInterval(timer);
    };
  }, [playing, simData?.telemetry.length]);

  useEffect(() => {
    if (activeTab === "triage" && !triageData && !triageLoading) {
      void handleRunTriage();
    } else if (activeTab === "migration" && !migrationData && !migrationLoading) {
      void handleRunMigration();
    } else if (activeTab === "storm" && !stormData && !stormLoading) {
      void handleRunStorm(stormMode);
    }
  }, [activeTab]);

  async function handleSimulate(presetId = selectedPreset) {
    setSimLoading(true);
    setPlaying(false);
    const res = await runSimulate({
      preset_id: presetId,
      launch_cost_usd_per_kg: launchCost,
      grid_delay_months: gridDelay,
    });
    setSimData(res.data);
    setTIdx(0);
    setSelectedSatIdx(0);
    setOfflineFallback(res.offlineFallback);
    setSimLoading(false);
  }

  async function handleRunTriage() {
    setTriageLoading(true);
    const res = await runTriage(180);
    setTriageData(res.data);
    setOfflineFallback((prev) => prev || res.offlineFallback);
    setTriageLoading(false);
  }

  async function handleRunMigration() {
    setMigrationLoading(true);
    const res = await runMigration(120);
    setMigrationData(res.data);
    setOfflineFallback((prev) => prev || res.offlineFallback);
    setMigrationLoading(false);
  }

  async function handleRunStorm(mode: "may2024_g5" | "live_current") {
    setStormMode(mode);
    setStormLoading(true);
    const res = await runStorm(mode, 300);
    setStormData(res.data);
    setOfflineFallback((prev) => prev || res.offlineFallback);
    setStormLoading(false);
  }

  async function handleRunMdao() {
    setMdaoLoading(true);
    const res = await runMdao({ n_samples: 64, pop_size: 24, n_gen: 15 });
    setMdaoData(res.data);
    setOfflineFallback((prev) => prev || res.offlineFallback);
    setMdaoLoading(false);
  }

  async function handleSyncLive() {
    setSyncing(true);
    await syncLiveCache(false);
    const [hRes, fRes] = await Promise.all([fetchHealth(), fetchLiveFeeds()]);
    setHealth(hRes.data);
    setLiveFeeds(fRes.data);
    setSyncing(false);
  }

  async function handleDbMigrate() {
    setDbMigrating(true);
    const res = await runDbMigrate();
    setMigrateResult(res);
    const hRes = await fetchHealth();
    setHealth(hRes.data);
    setDbMigrating(false);
  }

  function handleExportProvenance() {
    if (!simData?.provenance) {
      return;
    }
    const blob = new Blob([JSON.stringify(simData.provenance, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${simData.provenance.summary.scenario_id}_provenance.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  const telemetry = simData?.telemetry ?? [];
  const currentStep = telemetry[tIdx] ?? telemetry[0] ?? null;
  const maxStepIdx = Math.max(0, telemetry.length - 1);
  const summary = simData?.summary ?? null;
  const economics = simData?.economics ?? null;
  const latestSw = liveFeeds?.noaa_space_weather.latest ?? null;
  const sbConnected = health?.supabase.connected ?? false;
  const epochShort = currentStep
    ? new Date(currentStep.timestamp_utc).toISOString().slice(0, 19).replace("T", " ") + "Z"
    : "--";

  return (
    <div className="workbench-root">
      <header className="command-bar">
        <div className="command-group">
          <span className="brand-id">HELIOS-DC</span>
          <select
            className="select-input"
            aria-label="Simulation Preset"
            value={selectedPreset}
            onChange={(e) => {
              const nextPreset = e.target.value;
              setSelectedPreset(nextPreset);
              void handleSimulate(nextPreset);
            }}
          >
            {presets.map((p) => (
              <option key={p.preset_id} value={p.preset_id}>
                {p.preset_id}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-primary"
            disabled={simLoading}
            onClick={() => {
              void handleSimulate(selectedPreset);
            }}
          >
            {simLoading ? "Solving..." : "Run Coupled Solver"}
          </button>
          <button
            type="button"
            className="btn"
            disabled={syncing || offlineFallback}
            onClick={() => {
              void handleSyncLive();
            }}
          >
            <RefreshCw size={14} strokeWidth={1.5} />
            {syncing ? "Syncing..." : "Sync Live APIs"}
          </button>
          <button
            type="button"
            className="btn"
            disabled={!simData?.provenance}
            onClick={handleExportProvenance}
          >
            <Download size={14} strokeWidth={1.5} />
            Export Provenance JSON
          </button>
        </div>

        <div className="telemetry-strip">
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">EPOCH</span>
            <span className="telemetry-cell-val">{epochShort}</span>
          </div>
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">KP</span>
            <span
              className="telemetry-cell-val"
              style={{
                color:
                  latestSw && latestSw.kp >= 7
                    ? "var(--status-alert)"
                    : latestSw && latestSw.kp >= 5
                      ? "var(--status-caution)"
                      : "var(--status-nominal)",
              }}
            >
              {latestSw ? latestSw.kp.toFixed(2) : "--"}
            </span>
          </div>
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">F10.7</span>
            <span className="telemetry-cell-val">{latestSw ? latestSw.f107.toFixed(1) : "--"}</span>
          </div>
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">EONET</span>
            <span className="telemetry-cell-val">
              {liveFeeds ? liveFeeds.eonet_disasters.length : "--"}
            </span>
          </div>
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">GAMMA</span>
            <span className="telemetry-cell-val">
              {summary ? summary.empirical_gamma_max_bits_per_j.toExponential(1) : "--"}
            </span>
          </div>
          <div className="telemetry-cell">
            <span className="telemetry-cell-label">SUPABASE</span>
            <span
              className="telemetry-cell-val"
              style={{
                color: sbConnected
                  ? "var(--status-nominal)"
                  : hasBrowserSupabase
                    ? "var(--status-caution)"
                    : "var(--text-muted)",
              }}
            >
              {sbConnected ? "CONNECTED" : "STANDBY"}
            </span>
          </div>
        </div>
      </header>

      <div className="split-workbench">
        <section className="left-column">
          <div className="globe-pane">
            <OrbitalGlobe3D
              telemetry={telemetry}
              tIdx={tIdx}
              stations={simData?.stations ?? []}
              aois={simData?.aois ?? []}
              selectedSatIdx={selectedSatIdx}
              onSelectSat={setSelectedSatIdx}
            />
            <div className="transport-strip">
              <button
                type="button"
                className="btn"
                disabled={telemetry.length <= 1}
                onClick={() => {
                  setPlaying(false);
                  setTIdx((prev) => (prev - 1 + telemetry.length) % telemetry.length);
                }}
                aria-label="Prev Step"
              >
                <ChevronLeft size={14} strokeWidth={1.5} />
                Prev
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={telemetry.length <= 1}
                onClick={() => setPlaying((p) => !p)}
              >
                {playing ? <Pause size={14} strokeWidth={1.5} /> : <Play size={14} strokeWidth={1.5} />}
                {playing ? "Pause" : "Play"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={telemetry.length <= 1}
                onClick={() => {
                  setPlaying(false);
                  setTIdx((prev) => (prev + 1) % telemetry.length);
                }}
                aria-label="Next Step"
              >
                Next
                <ChevronRight size={14} strokeWidth={1.5} />
              </button>
              <input
                type="range"
                className="scrubber-range"
                min={0}
                max={maxStepIdx}
                value={Math.min(tIdx, maxStepIdx)}
                onChange={(e) => {
                  setPlaying(false);
                  setTIdx(Number(e.target.value));
                }}
                aria-label="Timeline Scrub Slider"
              />
              <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                STEP {tIdx}/{maxStepIdx}
              </span>
              <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                {epochShort}
              </span>
            </div>
          </div>

          <TelemetryCharts
            telemetry={telemetry}
            tIdx={tIdx}
            selectedSatIdx={selectedSatIdx}
          />
        </section>

        <section className="right-column">
          <nav className="mode-strip" aria-label="Operational Modes">
            <button
              type="button"
              className={`mode-tab ${activeTab === "mdao" ? "active" : ""}`}
              onClick={() => setActiveTab("mdao")}
            >
              Telemetry &amp; MDAO
            </button>
            <button
              type="button"
              className={`mode-tab ${activeTab === "triage" ? "active" : ""}`}
              onClick={() => setActiveTab("triage")}
            >
              EONET Triage
            </button>
            <button
              type="button"
              className={`mode-tab ${activeTab === "migration" ? "active" : ""}`}
              onClick={() => setActiveTab("migration")}
            >
              ISL Migration
            </button>
            <button
              type="button"
              className={`mode-tab ${activeTab === "storm" ? "active" : ""}`}
              onClick={() => setActiveTab("storm")}
            >
              Storm &amp; Risk
            </button>
            <button
              type="button"
              className={`mode-tab ${activeTab === "provenance" ? "active" : ""}`}
              onClick={() => setActiveTab("provenance")}
            >
              Provenance &amp; DB
            </button>
          </nav>

          <div className="right-body">
            {activeTab === "mdao" && (
              <MdaoInspectorPanel
                summary={summary}
                economics={economics}
                launchCost={launchCost}
                gridDelay={gridDelay}
                onChangeLaunchCost={setLaunchCost}
                onChangeGridDelay={setGridDelay}
                onRunSimulate={() => {
                  void handleSimulate(selectedPreset);
                }}
                simLoading={simLoading}
                mdao={mdaoData}
                mdaoLoading={mdaoLoading}
                onRunMdao={() => {
                  void handleRunMdao();
                }}
              />
            )}

            {activeTab === "triage" && (
              <PlanetaryTriagePanel
                report={triageData}
                loading={triageLoading}
                onRunTriage={() => {
                  void handleRunTriage();
                }}
              />
            )}

            {activeTab === "migration" && (
              <DaylightMigrationPanel
                report={migrationData}
                loading={migrationLoading}
                onRunMigration={() => {
                  void handleRunMigration();
                }}
              />
            )}

            {activeTab === "storm" && (
              <StormRiskPanel
                report={stormData}
                mode={stormMode}
                loading={stormLoading}
                onChangeMode={(m) => {
                  void handleRunStorm(m);
                }}
              />
            )}

            {activeTab === "provenance" && (
              <ProvenanceDbPanel
                health={health}
                liveFeeds={liveFeeds}
                provenance={simData?.provenance ?? null}
                offlineFallback={offlineFallback}
                migrating={dbMigrating}
                migrateResult={migrateResult}
                onRunMigrate={() => {
                  void handleDbMigrate();
                }}
              />
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
export default App;
