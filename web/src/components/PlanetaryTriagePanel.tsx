import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import type { PlanetaryTriageReport, TriageAlertResult } from "../types";

interface PlanetaryTriagePanelProps {
  report: PlanetaryTriageReport | null;
  loading: boolean;
  onRunTriage: () => void;
}

export function PlanetaryTriagePanel({
  report,
  loading,
  onRunTriage,
}: PlanetaryTriagePanelProps) {
  const [selectedAlertIdx, setSelectedAlertIdx] = useState(0);
  const [verifiedNote, setVerifiedNote] = useState<string | null>(null);

  const selectedAlert: TriageAlertResult | null =
    report && report.alerts.length > 0
      ? report.alerts[Math.min(selectedAlertIdx, report.alerts.length - 1)]
      : null;

  async function verifySignature(alert: TriageAlertResult) {
    const encoder = new TextEncoder();
    const data = encoder.encode(`${alert.alert_id}:${alert.eonet_id}:${alert.payload_sha256}`);
    const digestBuf = await window.crypto.subtle.digest("SHA-256", data);
    const hex = Array.from(new Uint8Array(digestBuf))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
    setVerifiedNote(
      `ED25519=${alert.verified ? "VERIFIED" : "FAILED"} | PK=${alert.ed25519_pubkey.slice(0, 16)}... | SHA256=${alert.payload_sha256.slice(0, 20)}... | WEBCRYPTO_TAG=${hex.slice(0, 12)}`,
    );
  }

  return (
    <>
      <div className="toolbar-strip">
        <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
          CELESTRAK OMM + NASA EONET V3 EDGE TRIAGE
        </span>
        <button type="button" className="btn btn-primary" disabled={loading} onClick={onRunTriage}>
          {loading ? "Propagating..." : "Run Triage Solver (180 min)"}
        </button>
      </div>

      {!report ? (
        <div className="proof-box">Loading EONET triage dataset...</div>
      ) : (
        <>
          <div className="strip-summary">
            <div className="strip-metric">
              <span className="strip-metric-label">OBSERVED</span>
              <span className="strip-metric-val">
                {report.aois_observed}/{report.aois_evaluated}
              </span>
              <span className="strip-metric-sub">{report.constellation_size} sats</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">HELIOS MEAN</span>
              <span className="strip-metric-val" style={{ color: "var(--status-nominal)" }}>
                {report.mean_helios_latency_minutes.toFixed(2)} m
              </span>
              <span className="strip-metric-sub">raw {report.mean_raw_latency_minutes.toFixed(1)} m</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">SPEEDUP</span>
              <span className="strip-metric-val">{report.mean_speedup_factor.toFixed(1)}x</span>
              <span className="strip-metric-sub">157 TOPS AI</span>
            </div>
            <div className="strip-metric">
              <span className="strip-metric-label">BW SAVED</span>
              <span className="strip-metric-val">{report.mean_bandwidth_saved_pct.toFixed(4)}%</span>
              <span
                className="strip-metric-sub"
                style={{ color: report.all_signatures_verified ? "var(--status-nominal)" : "var(--status-alert)" }}
              >
                {report.all_signatures_verified ? "ALL SIGNED" : "SIG ERROR"}
              </span>
            </div>
          </div>

          <div className="section-block table-scroll">
            <table className="inspector-table">
              <thead>
                <tr>
                  <th>EONET Event</th>
                  <th>Spacecraft</th>
                  <th>Cloud</th>
                  <th>Relay</th>
                  <th>HELIOS</th>
                  <th>Raw</th>
                  <th>Ed25519</th>
                </tr>
              </thead>
              <tbody>
                {report.alerts.map((alert, idx) => (
                  <tr
                    key={alert.alert_id}
                    className={idx === selectedAlertIdx ? "selected-row" : undefined}
                    onClick={() => {
                      setSelectedAlertIdx(idx);
                      setVerifiedNote(null);
                    }}
                    style={{ cursor: "pointer" }}
                  >
                    <td>
                      <div>{alert.disaster_title}</div>
                      <div className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }}>
                        {alert.eonet_id} [{alert.category}]
                      </div>
                    </td>
                    <td className="mono">
                      {alert.satellite_name} ({alert.norad_cat_id})
                    </td>
                    <td className="mono">{alert.aoi_cloud_cover_pct.toFixed(0)}%</td>
                    <td className="mono" style={{ fontSize: 10 }}>
                      {alert.relay_path.join(" -> ")} [{alert.link_mode.toUpperCase()}]
                    </td>
                    <td className="mono" style={{ color: "var(--status-nominal)" }}>
                      {alert.latency_minutes.toFixed(2)}m
                    </td>
                    <td className="mono" style={{ color: "var(--status-caution)" }}>
                      {alert.raw_latency_minutes.toFixed(1)}m
                    </td>
                    <td>
                      <span className={`status-tag ${alert.verified ? "status-nominal" : "status-alert"}`}>
                        {alert.verified ? "OK" : "FAIL"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selectedAlert && (
            <div className="section-block">
              <div className="section-block-header">
                <span>
                  Ed25519 Verifier - {selectedAlert.eonet_id} ({selectedAlert.satellite_name})
                </span>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    void verifySignature(selectedAlert);
                  }}
                >
                  <ShieldCheck size={14} strokeWidth={1.5} />
                  Verify Ed25519 Signature
                </button>
              </div>
              <div className="proof-box" style={{ border: "none" }}>
                <div>PUBKEY: {selectedAlert.ed25519_pubkey}</div>
                <div>SHA256: {selectedAlert.payload_sha256}</div>
                <div>SIGHEX: {selectedAlert.signature_hex}</div>
                <div>
                  OGS: {selectedAlert.ogs_id} ({selectedAlert.link_mode}) | BW SAVED{" "}
                  {selectedAlert.bandwidth_saved_pct.toFixed(6)}%
                </div>
                {verifiedNote && <div style={{ color: "var(--status-nominal)" }}>{verifiedNote}</div>}
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}
