from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Sequence

import numpy as np
import satkit

from helios_dc.cache import DEFAULT_OGS_STATIONS, HeliosDataCache, _parse_iso_utc
from helios_dc.models import HeliosBaseModel, OrbitShellSpec, SatelliteNodeSpec, SpaceWeatherPoint
from helios_dc.physics.coupled_runner import _align_site_weather, _align_space_weather
from helios_dc.physics.orbit import propagate_constellation, synthesize_walker_omm
from helios_dc.physics.radiation import evaluate_radiation_constellation

KP_TRIGGER_THRESHOLD = 7.0
SEP_TRIGGER_THRESHOLD_PFU = 100.0
GOODPUT_TRIGGER_THRESHOLD = 0.85
DRAG_RATIO_TRIGGER_THRESHOLD = 5.0

DEFAULT_STORM_ALTITUDES_KM: list[float] = [350.0, 550.0, 700.0]

DEFAULT_RISK_SATELLITE = SatelliteNodeSpec(
    mass_kg=450.0,
    drag_area_m2=6.0,
    it_power_kw=10.0,
    bus_power_kw=1.0,
    solar_area_m2=40.0,
    radiator_area_m2=16.0,
    battery_capacity_kwh=20.0,
    shielding_mm_al=4.0,
    seu_cross_section_cm2=1.0e-9,
    checkpoint_seconds=30.0,
)


class StormBreachEvent(HeliosBaseModel):
    """Single parametric SLA trigger observation."""

    timestamp_utc: datetime
    altitude_km: float
    trigger_type: str
    kp: float
    f107: float
    sep_pfu: float
    drag_ratio: float
    min_goodput_u_eff: float


class ShellStormMetrics(HeliosBaseModel):
    """Drag, decay, propellant delta-v, and goodput summary for one orbital shell."""

    altitude_km: float
    mean_drag_ratio: float
    peak_drag_ratio: float
    mean_alt_loss_m_per_day: float
    peak_alt_loss_m_per_day: float
    storm_drag_dv_m_s: float
    emergency_dv_m_s: float
    min_goodput_u_eff: float
    mean_goodput_u_eff: float
    breach_count: int


class StormRiskReport(HeliosBaseModel):
    """Space-weather replay, parametric SLA triggers, and Solar Cycle 25 MC risk output."""

    mode: Literal["may2024_g5", "live_current"]
    window_start_utc: datetime
    window_end_utc: datetime
    peak_kp: float
    peak_f107: float
    peak_sep_pfu: float
    ogs_mean_cloud_cover_pct: float
    shell_metrics: list[ShellStormMetrics]
    total_breaches: int
    triggered_rules: list[str]
    breach_events: list[StormBreachEvent]
    mc_trials: int
    expected_annual_loss_usd: float
    var_95_usd: float
    var_99_usd: float
    tvar_99_usd: float
    fair_parametric_premium_usd: float


def _load_recent_donki_points(cache: HeliosDataCache) -> list[SpaceWeatherPoint]:
    gst_path = cache.seeds_dir / "donki_recent_gst.json"
    sep_path = cache.seeds_dir / "donki_recent_sep.json"
    pts: list[SpaceWeatherPoint] = []
    if gst_path.exists():
        raw_gst = json.loads(gst_path.read_text(encoding="utf-8"))
        for item in raw_gst or []:
            for kp_row in item.get("allKpIndex", []) or []:
                obs = kp_row.get("observedTime")
                kp_val = kp_row.get("kpIndex")
                if obs and kp_val is not None:
                    pts.append(
                        SpaceWeatherPoint(
                            timestamp_utc=_parse_iso_utc(str(obs)),
                            kp=min(9.5, max(0.0, float(kp_val))),
                            f107=160.0,
                            sep_pfu=0.0,
                        )
                    )
    if sep_path.exists():
        raw_sep = json.loads(sep_path.read_text(encoding="utf-8"))
        for item in raw_sep or []:
            evt = item.get("eventTime")
            if evt:
                pts.append(
                    SpaceWeatherPoint(
                        timestamp_utc=_parse_iso_utc(str(evt)),
                        kp=4.0,
                        f107=165.0,
                        sep_pfu=120.0,
                    )
                )
    return pts


def _run_sc25_monte_carlo(n_mc: int, seed: int = 20250510) -> tuple[float, float, float, float, float]:
    """Simulate annual Solar Cycle 25 constellation SLA + propellant loss distribution."""
    rng = np.random.default_rng(seed)
    n = max(100, int(n_mc))
    annual_losses = np.zeros(n, dtype=np.float64)

    # Calibrated SC25 annual arrival rates (events/yr) and per-event USD loss scales for a 24-node cluster.
    n_g34 = rng.poisson(4.2, size=n)
    n_g5 = rng.poisson(0.35, size=n)
    n_sep = rng.poisson(2.5, size=n)

    for idx in range(n):
        loss = 0.0
        if n_g34[idx] > 0:
            loss += float(np.sum(rng.lognormal(mean=10.6, sigma=0.55, size=n_g34[idx])))
        if n_g5[idx] > 0:
            loss += float(np.sum(rng.lognormal(mean=12.9, sigma=0.45, size=n_g5[idx])))
        if n_sep[idx] > 0:
            loss += float(np.sum(rng.lognormal(mean=11.1, sigma=0.50, size=n_sep[idx])))
        annual_losses[idx] = loss

    eal = float(np.mean(annual_losses))
    var95 = float(np.percentile(annual_losses, 95.0))
    var99 = float(np.percentile(annual_losses, 99.0))
    tail = annual_losses[annual_losses >= var99]
    tvar99 = float(np.mean(tail)) if tail.size > 0 else var99
    premium = eal + 0.15 * max(0.0, tvar99 - eal)
    return eal, var95, var99, tvar99, premium


def _evaluate_shell_against_sw(
    *,
    omm_records: Sequence[dict[str, Any]],
    altitude_label_km: float,
    timestamps_utc: Sequence[datetime],
    kp_series: Sequence[float],
    f107_series: Sequence[float],
    sep_series: Sequence[float],
    satellite: SatelliteNodeSpec,
) -> tuple[ShellStormMetrics, list[StormBreachEvent]]:
    dt_s = (timestamps_utc[1] - timestamps_utc[0]).total_seconds() if len(timestamps_utc) > 1 else 3600.0
    n_t = len(timestamps_utc)

    storm_orb = propagate_constellation(
        omm_records=omm_records,
        timestamps_utc=timestamps_utc,
        stations=DEFAULT_OGS_STATIONS[:2],
        satellite=satellite,
        kp_series=kp_series,
        f107_series=f107_series,
        force_storm_scaling=True,
    )
    quiet_orb = propagate_constellation(
        omm_records=omm_records,
        timestamps_utc=timestamps_utc,
        stations=DEFAULT_OGS_STATIONS[:2],
        satellite=satellite,
        kp_series=[1.0] * n_t,
        f107_series=[150.0] * n_t,
        force_storm_scaling=True,
    )
    rad_res = evaluate_radiation_constellation(
        lat_deg=storm_orb.lat_deg,
        lon_deg=storm_orb.lon_deg,
        alt_km=storm_orb.alt_km,
        timestamps_utc=timestamps_utc,
        satellite=satellite,
        sep_pfu_series=sep_series,
    )

    storm_drag_t = np.mean(storm_orb.drag_accel_m_s2, axis=1)
    quiet_drag_t = np.maximum(1.0e-18, np.mean(quiet_orb.drag_accel_m_s2, axis=1))
    drag_ratio_t = storm_drag_t / quiet_drag_t

    mean_alt_m = satkit.consts.earth_radius + np.mean(storm_orb.alt_km, axis=1) * 1000.0
    v_orb_t = np.sqrt(satkit.consts.mu_earth / mean_alt_m)
    alt_loss_m_day_t = (2.0 * mean_alt_m * storm_drag_t / v_orb_t) * 86400.0

    storm_dv = float(np.sum(storm_drag_t) * dt_s)
    quiet_dv = float(np.sum(quiet_drag_t) * dt_s)
    emergency_dv = max(0.0, storm_dv - quiet_dv)

    breaches: list[StormBreachEvent] = []
    for t_idx in range(n_t):
        kp_v = float(kp_series[t_idx])
        f107_v = float(f107_series[t_idx])
        sep_v = float(sep_series[t_idx])
        dr_v = float(drag_ratio_t[t_idx])
        min_gp = float(np.min(rad_res.goodput_u_eff[t_idx]))

        triggers: list[str] = []
        if kp_v >= KP_TRIGGER_THRESHOLD:
            triggers.append("kp>=7")
        if sep_v >= SEP_TRIGGER_THRESHOLD_PFU:
            triggers.append("sep>=100pfu")
        if min_gp < GOODPUT_TRIGGER_THRESHOLD:
            triggers.append("goodput<0.85")
        if dr_v >= DRAG_RATIO_TRIGGER_THRESHOLD:
            triggers.append("drag_ratio>=5x")

        for trig in triggers:
            breaches.append(
                StormBreachEvent(
                    timestamp_utc=timestamps_utc[t_idx],
                    altitude_km=round(altitude_label_km, 2),
                    trigger_type=trig,
                    kp=round(kp_v, 3),
                    f107=round(f107_v, 2),
                    sep_pfu=round(sep_v, 2),
                    drag_ratio=round(dr_v, 3),
                    min_goodput_u_eff=round(min_gp, 4),
                )
            )

    summary = ShellStormMetrics(
        altitude_km=round(altitude_label_km, 2),
        mean_drag_ratio=round(float(np.mean(drag_ratio_t)), 4),
        peak_drag_ratio=round(float(np.max(drag_ratio_t)), 4),
        mean_alt_loss_m_per_day=round(float(np.mean(alt_loss_m_day_t)), 4),
        peak_alt_loss_m_per_day=round(float(np.max(alt_loss_m_day_t)), 4),
        storm_drag_dv_m_s=round(storm_dv, 6),
        emergency_dv_m_s=round(emergency_dv, 6),
        min_goodput_u_eff=round(float(np.min(rad_res.goodput_u_eff)), 4),
        mean_goodput_u_eff=round(float(np.mean(rad_res.goodput_u_eff)), 4),
        breach_count=len(breaches),
    )
    return summary, breaches


def run_storm_risk_analysis(
    cache: HeliosDataCache | None = None,
    mode: Literal["may2024_g5", "live_current"] = "may2024_g5",
    altitudes_km: Sequence[float] | None = None,
    n_mc: int = 500,
) -> StormRiskReport:
    """Replay May 2024 G5 superstorm or live Dec 2026 NOAA/DONKI risk & parametric SLA triggers."""
    owns_cache = cache is None
    active_cache = cache if cache is not None else HeliosDataCache()
    try:
        satellite = DEFAULT_RISK_SATELLITE
        shells_km = list(altitudes_km) if altitudes_km is not None else list(DEFAULT_STORM_ALTITUDES_KM)

        if mode == "may2024_g5":
            sw_series = active_cache.get_may2024_storm_series()
            if not sw_series:
                raise RuntimeError("May 2024 DONKI storm series is empty")
            start_utc = sw_series[0].timestamp_utc
            end_utc = sw_series[-1].timestamp_utc
            total_hours = max(1, int(math.ceil((end_utc - start_utc).total_seconds() / 3600.0)))
            timestamps_utc = [start_utc + timedelta(hours=h) for h in range(total_hours + 1)]
            kp_series, f107_series, sep_series = _align_space_weather(timestamps_utc, sw_series)

            shell_metrics: list[ShellStormMetrics] = []
            all_breaches: list[StormBreachEvent] = []
            for alt_km in shells_km:
                shell_spec = OrbitShellSpec(
                    name=f"G5-{int(alt_km)}KM",
                    altitude_km=float(alt_km),
                    inclination_deg=53.0,
                    raan_deg=0.0,
                    num_planes=1,
                    sats_per_plane=2,
                )
                # Epoch-aligned Walker OMM prevents multi-year SGP4 BSTAR back-propagation errors.
                omms = synthesize_walker_omm(shell_spec, epoch_utc=start_utc, bstar=2.0e-5)
                sm, br = _evaluate_shell_against_sw(
                    omm_records=omms,
                    altitude_label_km=float(alt_km),
                    timestamps_utc=timestamps_utc,
                    kp_series=kp_series,
                    f107_series=f107_series,
                    sep_series=sep_series,
                    satellite=satellite,
                )
                shell_metrics.append(sm)
                all_breaches.extend(br)
        else:
            sw_series = active_cache.get_space_weather_series() + _load_recent_donki_points(active_cache)
            if not sw_series:
                raise RuntimeError("NOAA SWPC space-weather series is empty")
            tanager = active_cache.get_omm_records("tanager")
            stations_omm = active_cache.get_omm_records("stations")[:4]
            starlink_omm = active_cache.get_omm_records("starlink")[:4]
            real_omms = tanager + stations_omm + starlink_omm
            if not real_omms:
                raise RuntimeError("CelesTrak OMM cache is empty")

            epochs = [_parse_iso_utc(str(r["EPOCH"])) for r in real_omms]
            start_utc = max(epochs)
            timestamps_utc = [start_utc + timedelta(minutes=5 * idx) for idx in range(25)]
            end_utc = timestamps_utc[-1]
            kp_series, f107_series, sep_series = _align_space_weather(timestamps_utc, sw_series)

            sm, all_breaches = _evaluate_shell_against_sw(
                omm_records=real_omms,
                altitude_label_km=520.0,
                timestamps_utc=timestamps_utc,
                kp_series=kp_series,
                f107_series=f107_series,
                sep_series=sep_series,
                satellite=satellite,
            )
            shell_metrics = [sm]

        cloud_vals: list[float] = []
        for st in DEFAULT_OGS_STATIONS:
            aligned_wx = _align_site_weather(timestamps_utc, active_cache.get_site_weather(st.id))
            cloud_vals.extend(pt.cloud_cover_pct for pt in aligned_wx)
        mean_cloud = float(np.mean(cloud_vals)) if cloud_vals else 0.0

        eal, var95, var99, tvar99, premium = _run_sc25_monte_carlo(n_mc=n_mc)
        triggered_rules = sorted({b.trigger_type for b in all_breaches})

        return StormRiskReport(
            mode=mode,
            window_start_utc=start_utc,
            window_end_utc=end_utc,
            peak_kp=round(float(max(kp_series)), 3),
            peak_f107=round(float(max(f107_series)), 2),
            peak_sep_pfu=round(float(max(sep_series)), 2),
            ogs_mean_cloud_cover_pct=round(mean_cloud, 2),
            shell_metrics=shell_metrics,
            total_breaches=len(all_breaches),
            triggered_rules=triggered_rules,
            breach_events=all_breaches[:120],
            mc_trials=int(n_mc),
            expected_annual_loss_usd=round(eal, 2),
            var_95_usd=round(var95, 2),
            var_99_usd=round(var99, 2),
            tvar_99_usd=round(tvar99, 2),
            fair_parametric_premium_usd=round(premium, 2),
        )
    finally:
        if owns_cache:
            active_cache.close()
