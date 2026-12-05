import { Activity } from "lucide-react";
import type {
  EconomicsResult,
  MdaoAnalyzeResponse,
  SimulationSummary,
} from "../types";

interface MdaoInspectorPanelProps {
  summary: SimulationSummary | null;
  economics: EconomicsResult | null;
  launchCost: number;
  gridDelay: number;
  onChangeLaunchCost: (val: number) => void;
  onChangeGridDelay: (val: number) => void;
  onRunSimulate: () => void;
  simLoading: boolean;
  mdao: MdaoAnalyzeResponse | null;
  mdaoLoading: boolean;
  onRunMdao: () => void;
}

export function MdaoInspectorPanel({
  summary,
  economics,
  launchCost,
  gridDelay,
  onChangeLaunchCost,
  onChangeGridDelay,
  onRunSimulate,
  simLoading,
  mdao,
  mdaoLoading,
  onRunMdao,
}: MdaoInspectorPanelProps) {
  const sobolSorted = mdao
    ? [...mdao.sobol.parameter_names].sort((a, b) => (mdao.sobol.st[b] ?? 0) - (mdao.sobol.st[a] ?? 0))
    : [];

  const paretoPts = mdao?.pareto.pareto_front ?? [];
  const pMinLcoc = paretoPts.length > 0 ? Math.min(...paretoPts.map((p) => p.lcoc_usd_per_gpu_hr)) : 0;
  const pMaxLcoc = paretoPts.length > 0 ? Math.max(...paretoPts.map((p) => p.lcoc_usd_per_gpu_hr)) : 1;
  const pMinMass = paretoPts.length > 0 ? Math.min(...paretoPts.map((p) => p.specific_mass_kg_per_kw)) : 0;
  const pMaxMass = paretoPts.length > 0 ? Math.max(...paretoPts.map((p) => p.specific_mass_kg_per_kw)) : 1;

  return (
    <>
      <div className="toolbar-strip">
        <div className="command-group">
          <label className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            LAUNCH $/KG{" "}
            <input
              type="number"
              className="num-input"
              style={{ width: 68 }}
              value={launchCost}
              min={200}
              max={15000}
              step={100}
              onChange={(e) => onChangeLaunchCost(Number(e.target.value))}
            />
          </label>
          <label className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            GRID DELAY MO{" "}
            <input
              type="number"
              className="num-input"
              style={{ width: 56 }}
              value={gridDelay}
              min={0}
              max={120}
              step={1}
              onChange={(e) => onChangeGridDelay(Number(e.target.value))}
            />
          </label>
        </div>
        <div className="command-group">
          <button
            type="button"
            className="btn btn-primary"
            disabled={simLoading}
            onClick={onRunSimulate}
          >
            {simLoading ? "Solving..." : "Apply Economics"}
          </button>
          <button
            type="button"
            className="btn"
            disabled={mdaoLoading}
            onClick={onRunMdao}
          >
            <Activity size={14} strokeWidth={1.5} />
            {mdaoLoading ? "MDAO..." : "Run MDAO"}
          </button>
        </div>
      </div>

      {summary && economics && (
        <div className="section-block">
          <div className="section-block-header">
            <span>Coupled Physics &amp; Economics Inspector</span>
            <span
              className={`status-tag ${economics.gamma_feasible ? "status-nominal" : "status-caution"}`}
            >
              {economics.gamma_feasible ? "GAMMA PASS" : "IO BOUND"}
            </span>
          </div>
          <table className="kv-table">
            <tbody>
              <tr>
                <td className="kv-key">Orbital LCOC</td>
                <td className="kv-val" style={{ color: "var(--status-nominal)" }}>
                  ${economics.orbital_lcoc_usd_per_gpu_hr.toFixed(4)} / GPU-hr
                </td>
              </tr>
              <tr>
                <td className="kv-key">Terrestrial Grid-Queued LCOC</td>
                <td className="kv-val">
                  ${economics.terrestrial_lcoc_usd_per_gpu_hr.toFixed(4)} / GPU-hr (
                  {economics.orbital_advantage_pct.toFixed(1)}% adv)
                </td>
              </tr>
              <tr>
                <td className="kv-key">5-Yr Net Present Advantage</td>
                <td className="kv-val">${economics.npv_5yr_usd.toLocaleString()}</td>
              </tr>
              <tr>
                <td className="kv-key">Optical / RF / Blackout Split</td>
                <td className="kv-val">
                  {summary.optical_availability_pct.toFixed(1)}% / {summary.rf_fallback_pct.toFixed(1)}% /{" "}
                  {summary.blackout_pct.toFixed(1)}%
                </td>
              </tr>
              <tr>
                <td className="kv-key">Mean Goodput U_eff / Sun Fraction</td>
                <td className="kv-val">
                  {(summary.mean_goodput_u_eff * 100).toFixed(2)}% / {(summary.mean_sun_fraction * 100).toFixed(1)}%
                </td>
              </tr>
              <tr>
                <td className="kv-key">Mean Radiator Temp / Min Battery SoC</td>
                <td className="kv-val">
                  {summary.mean_radiator_temp_k.toFixed(1)} K / {(summary.min_battery_soc * 100).toFixed(1)}%
                </td>
              </tr>
              <tr>
                <td className="kv-key">Annualized Drag dV / Downlinked</td>
                <td className="kv-val">
                  {summary.annualized_drag_dv_m_s_yr.toFixed(3)} m/s/yr / {summary.total_downlinked_gb.toFixed(1)} GB
                </td>
              </tr>
              <tr>
                <td className="kv-key">Empirical Gamma Max / Specific Mass</td>
                <td className="kv-val">
                  {summary.empirical_gamma_max_bits_per_j.toExponential(2)} b/J /{" "}
                  {economics.specific_mass_kg_per_kw.toFixed(1)} kg/kW
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      )}

      {mdao && (
        <div className="mdao-grid">
          <div className="section-block">
            <div className="section-block-header">
              <span>Sobol Sensitivity (Top: {mdao.sobol.top_parameter})</span>
              <span className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                N={mdao.sobol.total_evaluations}
              </span>
            </div>
            <div style={{ padding: 8, display: "flex", flexDirection: "column", gap: 6 }}>
              {sobolSorted.map((param) => {
                const st = Math.max(0, Math.min(1, mdao.sobol.st[param] ?? 0));
                const s1 = Math.max(0, Math.min(1, mdao.sobol.s1[param] ?? 0));
                return (
                  <div key={param}>
                    <div
                      className="mono"
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 10,
                        color: "var(--text-secondary)",
                        marginBottom: 2,
                      }}
                    >
                      <span>{param}</span>
                      <span>
                        ST {st.toFixed(3)} / S1 {s1.toFixed(3)}
                      </span>
                    </div>
                    <div
                      style={{
                        height: 6,
                        background: "var(--bg-panel)",
                        border: "1px solid var(--border-subtle)",
                        position: "relative",
                      }}
                    >
                      <div
                        style={{
                          width: `${(st * 100).toFixed(1)}%`,
                          height: "100%",
                          background: "#3B82F6",
                          opacity: 0.45,
                        }}
                      />
                      <div
                        style={{
                          position: "absolute",
                          top: 0,
                          left: 0,
                          width: `${(s1 * 100).toFixed(1)}%`,
                          height: "100%",
                          background: "#22C55E",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="section-block">
            <div className="section-block-header">
              <span>NSGA-II Pareto Front</span>
              <span className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                {mdao.pareto.n_solutions} PTS
              </span>
            </div>
            <div style={{ padding: 8 }}>
              <svg viewBox="0 0 300 144" width="100%" height={144}>
                <line x1={38} y1={10} x2={38} y2={122} stroke="#232832" />
                <line x1={38} y1={122} x2={290} y2={122} stroke="#232832" />
                <text x={112} y={138} fill="#8F99A8" fontSize={9} fontFamily="IBM Plex Mono">
                  Specific Mass (kg/kW)
                </text>
                <text x={2} y={14} fill="#5C6574" fontSize={9} fontFamily="IBM Plex Mono">
                  ${pMaxLcoc.toFixed(2)}
                </text>
                <text x={2} y={122} fill="#5C6574" fontSize={9} fontFamily="IBM Plex Mono">
                  ${pMinLcoc.toFixed(2)}
                </text>
                {paretoPts.map((pt, idx) => {
                  const xSpan = Math.max(1e-6, pMaxMass - pMinMass);
                  const ySpan = Math.max(1e-6, pMaxLcoc - pMinLcoc);
                  const cx = 44 + ((pt.specific_mass_kg_per_kw - pMinMass) / xSpan) * 238;
                  const cy = 116 - ((pt.lcoc_usd_per_gpu_hr - pMinLcoc) / ySpan) * 98;
                  const isBestLcoc =
                    pt.lcoc_usd_per_gpu_hr === mdao.pareto.best_lcoc_point.lcoc_usd_per_gpu_hr;
                  const isBestMass =
                    pt.specific_mass_kg_per_kw ===
                    mdao.pareto.best_specific_mass_point.specific_mass_kg_per_kw;
                  const fill = isBestLcoc ? "#22C55E" : isBestMass ? "#EAB308" : "#06B6D4";
                  return (
                    <circle
                      key={idx}
                      cx={cx}
                      cy={cy}
                      r={isBestLcoc || isBestMass ? 4 : 2.5}
                      fill={fill}
                    >
                      <title>
                        {`Alt ${pt.altitude_km} km | IT ${pt.it_power_kw} kW | $${pt.lcoc_usd_per_gpu_hr}/hr | ${pt.specific_mass_kg_per_kw} kg/kW`}
                      </title>
                    </circle>
                  );
                })}
              </svg>
              <div className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                Min LCOC ${mdao.pareto.best_lcoc_point.lcoc_usd_per_gpu_hr.toFixed(3)}/hr (
                {mdao.pareto.best_lcoc_point.altitude_km} km) | Min Mass{" "}
                {mdao.pareto.best_specific_mass_point.specific_mass_kg_per_kw.toFixed(1)} kg/kW
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
