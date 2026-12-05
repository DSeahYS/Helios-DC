import type { TimestepTelemetry } from "../types";

export type PlotDockMode = "compact" | "stacked" | "collapsed";

interface TelemetryChartsProps {
  telemetry: TimestepTelemetry[];
  tIdx: number;
  selectedSatIdx: number;
  mode: PlotDockMode;
  onChangeMode: (m: PlotDockMode) => void;
  heightPx?: number;
}

interface TraceSpec {
  label: string;
  color: string;
  values: number[];
  minV: number;
  maxV: number;
  unit: string;
  decimals: number;
}

function buildTracePath(
  values: number[],
  width: number,
  height: number,
  padX: number,
  padY: number,
  minV: number,
  maxV: number,
): string {
  if (values.length === 0) {
    return "";
  }
  const spanX = width - 2 * padX;
  const spanY = height - 2 * padY;
  const range = Math.max(1e-6, maxV - minV);
  return values
    .map((v, i) => {
      const clamped = Math.max(minV, Math.min(maxV, v));
      const x = padX + (values.length === 1 ? spanX / 2 : (i / (values.length - 1)) * spanX);
      const y = padY + spanY - ((clamped - minV) / range) * spanY;
      return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function OscilloscopeLane({
  title,
  traces,
  tIdx,
}: {
  title: string;
  traces: TraceSpec[];
  tIdx: number;
}) {
  const width = 680;
  const height = 64;
  const padX = 4;
  const padY = 5;
  const n = traces[0]?.values.length ?? 0;
  const cursorX =
    n > 1 ? padX + (Math.min(tIdx, n - 1) / (n - 1)) * (width - 2 * padX) : width / 2;

  return (
    <div className="trace-lane">
      <div className="trace-header">
        <span className="trace-title">{title}</span>
        <div className="trace-readout">
          {traces.map((tr) => {
            const val = tr.values[Math.min(tIdx, Math.max(0, tr.values.length - 1))] ?? 0;
            return (
              <span key={tr.label} style={{ color: tr.color }}>
                {tr.label} {val.toFixed(tr.decimals)} {tr.unit}
              </span>
            );
          })}
        </div>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        width="100%"
        style={{ flex: 1, display: "block", background: "var(--bg-canvas)" }}
      >
        <line x1={0} y1={height * 0.25} x2={width} y2={height * 0.25} stroke="#181C23" strokeWidth={1} />
        <line x1={0} y1={height * 0.5} x2={width} y2={height * 0.5} stroke="#232832" strokeWidth={1} strokeDasharray="3 3" />
        <line x1={0} y1={height * 0.75} x2={width} y2={height * 0.75} stroke="#181C23" strokeWidth={1} />
        {traces.map((tr) => (
          <path
            key={tr.label}
            d={buildTracePath(tr.values, width, height, padX, padY, tr.minV, tr.maxV)}
            fill="none"
            stroke={tr.color}
            strokeWidth={1.5}
          />
        ))}
        <line
          x1={cursorX}
          y1={0}
          x2={cursorX}
          y2={height}
          stroke="#E6E9EF"
          strokeWidth={1}
        />
      </svg>
    </div>
  );
}

export function TelemetryCharts({
  telemetry,
  tIdx,
  selectedSatIdx,
  mode,
  onChangeMode,
  heightPx = 156,
}: TelemetryChartsProps) {
  const sIdx =
    telemetry.length > 0 ? Math.min(selectedSatIdx, telemetry[0].sat_names.length - 1) : 0;

  const optMargin = telemetry.map((t) => Math.max(-20, t.optical_margin_db[sIdx] ?? -20));
  const rfMargin = telemetry.map((t) => Math.max(-20, t.rf_margin_db[sIdx] ?? -20));
  const marginVals = [...optMargin, ...rfMargin];
  const minMargin = marginVals.length > 0 ? Math.min(-20, ...marginVals) : -20;
  const maxMargin = marginVals.length > 0 ? Math.max(20, ...marginVals) : 20;

  const radTempK = telemetry.map((t) => t.radiator_temp_k[sIdx] ?? 290);
  const battPct = telemetry.map((t) => (t.battery_soc[sIdx] ?? 0) * 100);
  const minTemp = radTempK.length > 0 ? Math.min(240, ...radTempK) : 240;
  const maxTemp = radTempK.length > 0 ? Math.max(360, ...radTempK) : 360;

  const nvmeTb = telemetry.map((t) => t.nvme_buffer_tb[sIdx] ?? 0);
  const maxNvme = nvmeTb.length > 0 ? Math.max(0.5, ...nvmeTb) * 1.1 : 1;
  const goodput = telemetry.map((t) => t.goodput_u_eff[sIdx] ?? 1);

  const safeIdx = telemetry.length > 0 ? Math.min(Math.max(0, tIdx), telemetry.length - 1) : 0;
  const curOpt = optMargin[safeIdx] ?? -20;
  const curRf = rfMargin[safeIdx] ?? -20;
  const curRad = radTempK[safeIdx] ?? 290;
  const curSoc = battPct[safeIdx] ?? 0;
  const curNvme = nvmeTb[safeIdx] ?? 0;
  const curUEff = goodput[safeIdx] ?? 1;

  const lanes = (
    <>
      <OscilloscopeLane
        title="LINK MARGIN [dB]"
        tIdx={tIdx}
        traces={[
          {
            label: "OPT",
            color: "#22C55E",
            values: optMargin,
            minV: minMargin,
            maxV: maxMargin,
            unit: "dB",
            decimals: 2,
          },
          {
            label: "RF",
            color: "#EAB308",
            values: rfMargin,
            minV: minMargin,
            maxV: maxMargin,
            unit: "dB",
            decimals: 2,
          },
        ]}
      />
      <OscilloscopeLane
        title="RADIATOR TEMP [K] / SOC [%]"
        tIdx={tIdx}
        traces={[
          {
            label: "T_RAD",
            color: "#F97316",
            values: radTempK,
            minV: minTemp,
            maxV: maxTemp,
            unit: "K",
            decimals: 1,
          },
          {
            label: "SOC",
            color: "#3B82F6",
            values: battPct,
            minV: 0,
            maxV: 100,
            unit: "%",
            decimals: 1,
          },
        ]}
      />
      <OscilloscopeLane
        title="NVME BUFFER [TB] / U_EFF"
        tIdx={tIdx}
        traces={[
          {
            label: "NVME",
            color: "#06B6D4",
            values: nvmeTb,
            minV: 0,
            maxV: maxNvme,
            unit: "TB",
            decimals: 3,
          },
          {
            label: "U_EFF",
            color: "#22C55E",
            values: goodput,
            minV: 0.7,
            maxV: 1.01,
            unit: "",
            decimals: 4,
          },
        ]}
      />
    </>
  );

  return (
    <div
      className={`oscilloscope-pane ${mode === "collapsed" ? "collapsed" : ""}`}
      style={{ height: mode === "collapsed" ? 24 : heightPx }}
    >
      <div className="oscilloscope-header">
        <div className="oscilloscope-header-left">
          <span className="trace-title">COUPLED TELEMETRY TRACES</span>
          <div className="oscilloscope-inline-readout">
            <span style={{ color: "#22C55E" }}>OPT {curOpt.toFixed(2)} dB</span>
            <span style={{ color: "#EAB308" }}>RF {curRf.toFixed(2)} dB</span>
            <span style={{ color: "#F97316" }}>T_RAD {curRad.toFixed(1)} K</span>
            <span style={{ color: "#3B82F6" }}>SOC {curSoc.toFixed(1)}%</span>
            <span style={{ color: "#06B6D4" }}>NVME {curNvme.toFixed(3)} TB</span>
            <span style={{ color: "#22C55E" }}>U_EFF {curUEff.toFixed(4)}</span>
          </div>
        </div>
        <div className="segmented-group" role="group" aria-label="Telemetry Plot Layout">
          <button
            type="button"
            className={`seg-btn ${mode === "compact" ? "active" : ""}`}
            onClick={() => onChangeMode("compact")}
          >
            3-Col
          </button>
          <button
            type="button"
            className={`seg-btn ${mode === "stacked" ? "active" : ""}`}
            onClick={() => onChangeMode("stacked")}
          >
            Stacked
          </button>
          <button
            type="button"
            className={`seg-btn ${mode === "collapsed" ? "active" : ""}`}
            onClick={() => onChangeMode("collapsed")}
          >
            Collapse
          </button>
        </div>
      </div>

      {mode === "compact" && <div className="oscilloscope-grid-compact">{lanes}</div>}
      {mode === "stacked" && <div className="oscilloscope-grid-stacked">{lanes}</div>}
    </div>
  );
}
