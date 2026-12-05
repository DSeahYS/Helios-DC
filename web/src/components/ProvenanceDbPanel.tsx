import { Database } from "lucide-react";
import type {
  DbMigrateResponse,
  HealthResponse,
  LiveFeedsResponse,
  ProvenanceBundle,
} from "../types";

interface ProvenanceDbPanelProps {
  health: HealthResponse | null;
  liveFeeds: LiveFeedsResponse | null;
  provenance: ProvenanceBundle | null;
  offlineFallback: boolean;
  migrating: boolean;
  migrateResult: DbMigrateResponse | null;
  onRunMigrate: () => void;
}

export function ProvenanceDbPanel({
  health,
  liveFeeds,
  provenance,
  offlineFallback,
  migrating,
  migrateResult,
  onRunMigrate,
}: ProvenanceDbPanelProps) {
  const sb = migrateResult?.supabase ?? health?.supabase ?? null;
  const lineage = liveFeeds?.api_lineage ?? health?.api_lineage ?? {};

  return (
    <>
      <div className="toolbar-strip">
        <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
          SUPABASE POSTGRES / POSTGREST &amp; REPRODUCIBILITY LEDGER
        </span>
        <button
          type="button"
          className="btn btn-primary"
          disabled={migrating || offlineFallback}
          onClick={onRunMigrate}
        >
          <Database size={14} strokeWidth={1.5} />
          {migrating ? "Migrating..." : "Run DB Migrate"}
        </button>
      </div>

      <div className="section-block">
        <div className="section-block-header">
          <span>Supabase Status ({sb?.project_name ?? "HeliosDC"})</span>
          <span className={`status-tag ${sb?.connected ? "status-nominal" : "status-muted"}`}>
            {sb?.connected ? "CONNECTED" : "STANDBY"}
          </span>
        </div>
        <table className="kv-table">
          <tbody>
            <tr>
              <td className="kv-key">PostgreSQL / PostgREST</td>
              <td className="kv-val">
                {sb ? `${sb.postgres_connected ? "PG_OK" : "PG_OFF"} / ${sb.rest_connected ? "REST_OK" : "REST_OFF"}` : "OFFLINE"}
              </td>
            </tr>
            <tr>
              <td className="kv-key">Publishable Key Configured</td>
              <td className="kv-val">{sb ? `${sb.key_name} (${sb.has_publishable_key ? "YES" : "NO"})` : "--"}</td>
            </tr>
            <tr>
              <td className="kv-key">Missing Configuration</td>
              <td className="kv-val">{sb?.missing.length ? sb.missing.join(", ") : "NONE"}</td>
            </tr>
            {sb?.table_counts && (
              <tr>
                <td className="kv-key">Table Row Counts</td>
                <td className="kv-val">
                  {Object.entries(sb.table_counts)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(" | ")}
                </td>
              </tr>
            )}
            {migrateResult && (
              <tr>
                <td className="kv-key">Last Migration Attempt</td>
                <td className="kv-val">
                  {migrateResult.applied ? "APPLIED" : `SKIPPED (${migrateResult.reason ?? "unconfigured"})`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {provenance && (
        <div className="section-block">
          <div className="section-block-header">
            <span>Provenance Bundle ({provenance.summary.scenario_id})</span>
            <span className="mono" style={{ fontSize: 10, color: "var(--text-secondary)" }}>
              v{provenance.schema_version}
            </span>
          </div>
          <div className="proof-box" style={{ border: "none" }}>
            <div>CONFIG_SHA256: {provenance.config_sha256}</div>
            <div>GENERATED_UTC: {provenance.generated_utc}</div>
            <div>
              VERSIONS:{" "}
              {Object.entries(provenance.model_versions)
                .map(([k, v]) => `${k}=${v}`)
                .join(" ")}
            </div>
            <div>
              SEED_SHA256:{" "}
              {Object.entries(provenance.seed_manifest)
                .slice(0, 4)
                .map(([k, v]) => `${k}:${v.slice(0, 10)}`)
                .join(" | ")}
            </div>
          </div>
        </div>
      )}

      <div className="section-block table-scroll">
        <table className="inspector-table">
          <thead>
            <tr>
              <th>Feed Key</th>
              <th>Status</th>
              <th>Source</th>
              <th>Timestamp (UTC)</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(lineage).map(([key, meta]) => (
              <tr key={key}>
                <td className="mono">{key}</td>
                <td>
                  <span className={`status-tag ${meta.source === "live" ? "status-nominal" : "status-caution"}`}>
                    {meta.status}
                  </span>
                </td>
                <td className="mono">{meta.source}</td>
                <td className="mono" style={{ fontSize: 10 }}>
                  {meta.last_live_sync_utc ?? meta.last_loaded_utc ?? "--"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
