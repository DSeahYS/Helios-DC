import type { DaylightMigrationReport } from "../types";

interface DaylightMigrationPanelProps {
  report: DaylightMigrationReport | null;
  loading: boolean;
  onRunMigration: () => void;
}

export function DaylightMigrationPanel({
  report,
  loading,
  onRunMigration,
}: DaylightMigrationPanelProps) {
  const sweep = report?.sweep ?? [];
  const maxBatt = sweep.length > 0 ? Math.max(...sweep.map((p) => p.battery_mass_deleted_kg), 1) : 1;

  return (
    <>
      <div className="toolbar-strip">
        <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
          24-SAT STARLINK SLICE | {report?.lookahead_seconds ?? 120}s LOOKAHEAD
        </span>
        <button type="button" className="btn btn-primary" disabled={loading} onClick={onRunMigration}>
          {loading ? "Evaluating..." : "Run ISL Migration Sweep (120 min)"}
        </button>
      </div>

      {!report ? (
        <div className="proof-box">Loading Starlink migration dataset...</div>
      ) : (
        <>
          <div className="strip-summary">
            <div className="strip-metric">
              <span className="strip-metric-label">ISL REACH</span>
              <span className="strip-metric-val" style={{ color: "var(--status-nominal)" }}>
                {report.isl_reachability_pct.toFixed(1)}%
              </span>
              <span className="strip-metric-sub">
                {report.migrations_routed}/{report.migrations_scheduled} routed
              </span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">MAX VIABLE</span>
              <span className="strip-metric-val">{report.max_viable_state_gb.toFixed(1)} GB</span>
              <span className="strip-metric-sub">{report.isl_rate_gbps.toFixed(1)} Gbps ISL</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">HAZARD DUTY</span>
              <span className="strip-metric-val">{(report.hazard_fraction * 100).toFixed(1)}%</span>
              <span className="strip-metric-sub">
                min {report.min_sunlit_sats}/{report.constellation_size} sunlit
              </span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">PROP DELAY</span>
              <span className="strip-metric-val">{report.mean_prop_delay_ms.toFixed(2)} ms</span>
              <span className="strip-metric-sub">{report.mean_isl_hops.toFixed(2)} hops</span>
            </div>
          </div>

          <div className="section-block">
            <div className="section-block-header">
              <span>Battery Mass Deleted [kg] vs Checkpoint State Size [GB]</span>
              <span className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                CUTOFF {report.lookahead_seconds}s
              </span>
            </div>
            <div style={{ padding: 8 }}>
              <svg viewBox="0 0 560 130" width="100%" height={130}>
                <line x1={46} y1={10} x2={46} y2={104} stroke="#232832" />
                <line x1={46} y1={104} x2={544} y2={104} stroke="#232832" />
                <text x={4} y={16} fill="#5C6574" fontSize={9} fontFamily="IBM Plex Mono">
                  {maxBatt.toFixed(0)} kg
                </text>
                <text x={4} y={104} fill="#5C6574" fontSize={9} fontFamily="IBM Plex Mono">
                  0 kg
                </text>
                {sweep.map((pt, idx) => {
                  const bw = 54;
                  const x = 60 + idx * 80;
                  const h = Math.max(2, (pt.battery_mass_deleted_kg / maxBatt) * 86);
                  const y = 104 - h;
                  return (
                    <g key={pt.state_size_gb}>
                      <rect
                        x={x}
                        y={y}
                        width={bw}
                        height={h}
                        fill={pt.viable ? "#22C55E" : "#EF4444"}
                      />
                      <text
                        x={x + bw / 2}
                        y={y - 3}
                        textAnchor="middle"
                        fill="#E6E9EF"
                        fontSize={9}
                        fontFamily="IBM Plex Mono"
                      >
                        {pt.battery_mass_deleted_kg.toFixed(1)}
                      </text>
                      <text
                        x={x + bw / 2}
                        y={120}
                        textAnchor="middle"
                        fill="#8F99A8"
                        fontSize={9}
                        fontFamily="IBM Plex Mono"
                      >
                        {pt.state_size_gb}GB
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>

          <div className="section-block table-scroll">
            <table className="inspector-table">
              <thead>
                <tr>
                  <th>State GB</th>
                  <th>Tx (s)</th>
                  <th>Batt Del (kg)</th>
                  <th>Solar (m^2)</th>
                  <th>CAPEX Saved</th>
                  <th>LCOC Delta</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {sweep.map((pt) => (
                  <tr key={pt.state_size_gb}>
                    <td className="mono">{pt.state_size_gb}</td>
                    <td className="mono">{pt.transfer_duration_s.toFixed(2)}</td>
                    <td className="mono">{pt.battery_mass_deleted_kg.toFixed(2)}</td>
                    <td className="mono">{pt.solar_area_saved_m2.toFixed(2)}</td>
                    <td className="mono">${pt.launch_capex_saved_usd.toLocaleString()}</td>
                    <td
                      className="mono"
                      style={{
                        color: pt.lcoc_delta_usd_per_gpu_hr < 0 ? "var(--status-nominal)" : "var(--status-alert)",
                      }}
                    >
                      {pt.lcoc_delta_usd_per_gpu_hr >= 0 ? "+" : ""}
                      {pt.lcoc_delta_usd_per_gpu_hr.toFixed(4)}
                    </td>
                    <td>
                      <span className={`status-tag ${pt.viable ? "status-nominal" : "status-alert"}`}>
                        {pt.viable ? "VIABLE" : "OVER"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
