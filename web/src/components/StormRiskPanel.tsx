import { Zap } from "lucide-react";
import type { StormRiskReport } from "../types";

interface StormRiskPanelProps {
  report: StormRiskReport | null;
  mode: "may2024_g5" | "live_current";
  loading: boolean;
  onChangeMode: (mode: "may2024_g5" | "live_current") => void;
}

export function StormRiskPanel({
  report,
  mode,
  loading,
  onChangeMode,
}: StormRiskPanelProps) {
  return (
    <>
      <div className="toolbar-strip">
        <div className="command-group">
          <button
            type="button"
            className={`btn ${mode === "may2024_g5" ? "btn-primary" : ""}`}
            disabled={loading}
            onClick={() => onChangeMode("may2024_g5")}
          >
            <Zap size={14} strokeWidth={1.5} />
            Inject May 2024 G5 Storm
          </button>
          <button
            type="button"
            className={`btn ${mode === "live_current" ? "btn-primary" : ""}`}
            disabled={loading}
            onClick={() => onChangeMode("live_current")}
          >
            Use Live NOAA Feed
          </button>
        </div>
        {loading && (
          <span className="status-tag status-caution">RUNNING</span>
        )}
      </div>

      {!report ? (
        <div className="proof-box">Loading space-weather storm replay...</div>
      ) : (
        <>
          <div className="strip-summary">
            <div className="strip-metric">
              <span className="strip-metric-label">PEAK KP</span>
              <span
                className="strip-metric-val"
                style={{ color: report.peak_kp >= 7 ? "var(--status-alert)" : "var(--status-nominal)" }}
              >
                {report.peak_kp.toFixed(2)}
              </span>
              <span className="strip-metric-sub">F10.7 {report.peak_f107.toFixed(1)}</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">PEAK SEP</span>
              <span
                className="strip-metric-val"
                style={{ color: report.peak_sep_pfu >= 100 ? "var(--status-caution)" : "var(--text-primary)" }}
              >
                {report.peak_sep_pfu.toFixed(1)} pfu
              </span>
              <span className="strip-metric-sub">OGS cloud {report.ogs_mean_cloud_cover_pct.toFixed(0)}%</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">SLA BREACHES</span>
              <span
                className="strip-metric-val"
                style={{ color: report.total_breaches > 0 ? "var(--status-alert)" : "var(--status-nominal)" }}
              >
                {report.total_breaches}
              </span>
              <span className="strip-metric-sub">
                {report.triggered_rules.length > 0 ? report.triggered_rules.join(", ") : "NONE"}
              </span>
            </div>
          </div>

          <div className="section-block">
            <div className="section-block-header">
              <span>Orbital Shell Drag &amp; Radiation Degradation</span>
              <span className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
                {report.mode}
              </span>
            </div>
            <table className="inspector-table">
              <thead>
                <tr>
                  <th>Shell</th>
                  <th>Mean Drag</th>
                  <th>Peak Drag</th>
                  <th>Decay m/d</th>
                  <th>Emerg dV</th>
                  <th>Min U_eff</th>
                  <th>Breach</th>
                </tr>
              </thead>
              <tbody>
                {report.shell_metrics.map((sm) => (
                  <tr key={sm.altitude_km}>
                    <td className="mono">{sm.altitude_km.toFixed(0)} km</td>
                    <td className="mono">{sm.mean_drag_ratio.toFixed(2)}x</td>
                    <td
                      className="mono"
                      style={{ color: sm.peak_drag_ratio >= 5 ? "var(--status-alert)" : "var(--text-primary)" }}
                    >
                      {sm.peak_drag_ratio.toFixed(2)}x
                    </td>
                    <td className="mono">{sm.peak_alt_loss_m_per_day.toFixed(1)}</td>
                    <td className="mono">{sm.emergency_dv_m_s.toFixed(4)}</td>
                    <td className="mono">{sm.min_goodput_u_eff.toFixed(4)}</td>
                    <td className="mono">{sm.breach_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="section-block">
            <div className="section-block-header">
              <span>Solar Cycle 25 Monte Carlo Tail Risk ({report.mc_trials} trials)</span>
            </div>
            <table className="kv-table">
              <tbody>
                <tr>
                  <td className="kv-key">Expected Annual Loss (EAL)</td>
                  <td className="kv-val">${report.expected_annual_loss_usd.toLocaleString()}</td>
                </tr>
                <tr>
                  <td className="kv-key">95% Value-at-Risk (VaR 95)</td>
                  <td className="kv-val">${report.var_95_usd.toLocaleString()}</td>
                </tr>
                <tr>
                  <td className="kv-key">99% Value-at-Risk (VaR 99)</td>
                  <td className="kv-val">${report.var_99_usd.toLocaleString()}</td>
                </tr>
                <tr>
                  <td className="kv-key">99% Tail VaR (TVaR 99)</td>
                  <td className="kv-val" style={{ color: "var(--status-caution)" }}>
                    ${report.tvar_99_usd.toLocaleString()}
                  </td>
                </tr>
                <tr>
                  <td className="kv-key">Fair Parametric Annual Premium</td>
                  <td className="kv-val">${report.fair_parametric_premium_usd.toLocaleString()}</td>
                </tr>
              </tbody>
            </table>
          </div>

          {report.breach_events.length > 0 && (
            <div className="section-block table-scroll" style={{ maxHeight: 190 }}>
              <table className="inspector-table">
                <thead>
                  <tr>
                    <th>UTC</th>
                    <th>Alt</th>
                    <th>Rule</th>
                    <th>Kp</th>
                    <th>SEP</th>
                    <th>Drag</th>
                    <th>U_eff</th>
                  </tr>
                </thead>
                <tbody>
                  {report.breach_events.slice(0, 25).map((ev, idx) => (
                    <tr key={`${ev.timestamp_utc}-${ev.altitude_km}-${ev.trigger_type}-${idx}`}>
                      <td className="mono" style={{ fontSize: 10 }}>
                        {ev.timestamp_utc}
                      </td>
                      <td className="mono">{ev.altitude_km.toFixed(0)}</td>
                      <td>
                        <span className="status-tag status-alert">{ev.trigger_type}</span>
                      </td>
                      <td className="mono">{ev.kp.toFixed(2)}</td>
                      <td className="mono">{ev.sep_pfu.toFixed(0)}</td>
                      <td className="mono">{ev.drag_ratio.toFixed(2)}x</td>
                      <td className="mono">{ev.min_goodput_u_eff.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
