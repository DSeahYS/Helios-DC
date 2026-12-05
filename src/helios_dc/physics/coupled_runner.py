from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Sequence

import numpy as np

from helios_dc.cache import HeliosDataCache
from helios_dc.models import (
    ProvenanceBundle,
    SimulationConfig,
    SimulationSummary,
    SpaceWeatherPoint,
    TimestepTelemetry,
    WeatherPoint,
)
from helios_dc.physics.link_budget import evaluate_links_and_buffers
from helios_dc.physics.orbit import propagate_constellation, synthesize_walker_omm
from helios_dc.physics.radiation import evaluate_radiation_constellation
from helios_dc.physics.thermal_power import simulate_thermal_power_constellation
from helios_dc.provenance import build_provenance_bundle

SECONDS_PER_YEAR = 365.25 * 86400.0


def _align_space_weather(
    timestamps_utc: Sequence[datetime],
    series: Sequence[SpaceWeatherPoint],
) -> tuple[list[float], list[float], list[float]]:
    if not series:
        n = len(timestamps_utc)
        return [2.0] * n, [150.0] * n, [0.0] * n

    sorted_pts = sorted(series, key=lambda pt: pt.timestamp_utc)
    series_epoch_s = np.array([pt.timestamp_utc.timestamp() for pt in sorted_pts], dtype=np.float64)
    kps = np.array([pt.kp for pt in sorted_pts], dtype=np.float64)
    f107s = np.array([pt.f107 for pt in sorted_pts], dtype=np.float64)
    seps = np.array([pt.sep_pfu for pt in sorted_pts], dtype=np.float64)

    kp_out: list[float] = []
    f107_out: list[float] = []
    sep_out: list[float] = []
    for ts in timestamps_utc:
        t_s = ts.timestamp()
        idx = int(np.argmin(np.abs(series_epoch_s - t_s)))
        # Fall back to quiet baseline when simulation epoch is far from historical/live feed span.
        if abs(series_epoch_s[idx] - t_s) > 7.0 * 86400.0:
            kp_out.append(2.0)
            f107_out.append(150.0)
            sep_out.append(0.0)
        else:
            kp_out.append(float(np.interp(t_s, series_epoch_s, kps)))
            f107_out.append(float(np.interp(t_s, series_epoch_s, f107s)))
            sep_out.append(float(np.interp(t_s, series_epoch_s, seps)))
    return kp_out, f107_out, sep_out


def _align_site_weather(
    timestamps_utc: Sequence[datetime],
    series: Sequence[WeatherPoint],
) -> list[WeatherPoint]:
    if not series:
        return [
            WeatherPoint(
                timestamp_utc=ts,
                cloud_cover_pct=0.0,
                cloud_low_pct=0.0,
                cloud_mid_pct=0.0,
                cloud_high_pct=0.0,
                precipitation_mm_h=0.0,
                relative_humidity_pct=30.0,
                visibility_m=None,
            )
            for ts in timestamps_utc
        ]
    sorted_pts = sorted(series, key=lambda pt: pt.timestamp_utc)
    series_epoch_s = np.array([pt.timestamp_utc.timestamp() for pt in sorted_pts], dtype=np.float64)
    aligned: list[WeatherPoint] = []
    for ts in timestamps_utc:
        idx = int(np.argmin(np.abs(series_epoch_s - ts.timestamp())))
        aligned.append(sorted_pts[idx])
    return aligned


def run_coupled_simulation(
    config: SimulationConfig,
    cache: HeliosDataCache | None = None,
) -> tuple[list[TimestepTelemetry], SimulationSummary, ProvenanceBundle]:
    """Execute coupled Physics Engines 1-4 and return telemetry, summary, and provenance."""
    owns_cache = cache is None
    active_cache = cache if cache is not None else HeliosDataCache()
    try:
        dt_s = float(config.step_seconds)
        n_steps = max(1, int(math.ceil((config.duration_minutes * 60.0) / dt_s)))
        timestamps_utc = [
            config.start_utc + timedelta(seconds=idx * dt_s) for idx in range(n_steps)
        ]

        omm_records = (
            config.omm_records
            if config.omm_records
            else synthesize_walker_omm(config.shell, config.start_utc)
        )

        if config.storm_override is not None:
            kp_series = [config.storm_override.kp] * n_steps
            f107_series = [config.storm_override.f107] * n_steps
            sep_series = [config.storm_override.sep_pfu] * n_steps
            force_storm_scaling = True
        else:
            may_start = datetime(2024, 5, 9, 0, 0, tzinfo=timezone.utc)
            may_end = datetime(2024, 5, 16, 0, 0, tzinfo=timezone.utc)
            if may_start <= config.start_utc <= may_end:
                sw_series = active_cache.get_may2024_storm_series()
            else:
                sw_series = active_cache.get_space_weather_series()
            kp_series, f107_series, sep_series = _align_space_weather(timestamps_utc, sw_series)
            force_storm_scaling = False

        weather_by_station_t = [
            _align_site_weather(timestamps_utc, active_cache.get_site_weather(st.id))
            for st in config.stations
        ]

        orbit_res = propagate_constellation(
            omm_records=omm_records,
            timestamps_utc=timestamps_utc,
            stations=config.stations,
            satellite=config.satellite,
            kp_series=kp_series,
            f107_series=f107_series,
            force_storm_scaling=force_storm_scaling,
        )

        thermal_res = simulate_thermal_power_constellation(
            satellite=config.satellite,
            sun_fraction=orbit_res.sun_fraction,
            alt_km=orbit_res.alt_km,
            dt_s=dt_s,
        )

        rad_res = evaluate_radiation_constellation(
            lat_deg=orbit_res.lat_deg,
            lon_deg=orbit_res.lon_deg,
            alt_km=orbit_res.alt_km,
            timestamps_utc=timestamps_utc,
            satellite=config.satellite,
            sep_pfu_series=sep_series,
        )

        link_res = evaluate_links_and_buffers(
            satellite=config.satellite,
            stations=config.stations,
            station_elev_deg=orbit_res.station_elev_deg,
            station_range_m=orbit_res.station_range_m,
            weather_by_station_t=weather_by_station_t,
            it_power_actual_kw=thermal_res.it_power_actual_kw,
            dt_s=dt_s,
            workload_gamma_bits_per_j=config.workload_gamma_bits_per_j,
            optical_wavelength_nm=config.optical_wavelength_nm,
        )

        telemetry: list[TimestepTelemetry] = []
        opt_count = 0
        rf_count = 0
        blackout_count = 0
        total_sat_steps = n_steps * len(orbit_res.sat_names)

        for t_idx in range(n_steps):
            modes_t = link_res.best_link_mode[t_idx]
            for mode in modes_t:
                if mode == "optical":
                    opt_count += 1
                elif mode == "rf":
                    rf_count += 1
                else:
                    blackout_count += 1

            telemetry.append(
                TimestepTelemetry(
                    t_idx=t_idx,
                    timestamp_utc=timestamps_utc[t_idx],
                    sat_names=orbit_res.sat_names,
                    eci_pos_m=orbit_res.eci_pos_m[t_idx].tolist(),
                    itrf_pos_m=orbit_res.itrf_pos_m[t_idx].tolist(),
                    lat_deg=orbit_res.lat_deg[t_idx].tolist(),
                    lon_deg=orbit_res.lon_deg[t_idx].tolist(),
                    alt_km=orbit_res.alt_km[t_idx].tolist(),
                    sun_fraction=orbit_res.sun_fraction[t_idx].tolist(),
                    is_saa=rad_res.is_saa[t_idx].tolist(),
                    drag_accel_m_s2=orbit_res.drag_accel_m_s2[t_idx].tolist(),
                    radiator_temp_k=thermal_res.radiator_temp_k[t_idx].tolist(),
                    thermal_throttled=thermal_res.thermal_throttled[t_idx].tolist(),
                    it_power_actual_kw=thermal_res.it_power_actual_kw[t_idx].tolist(),
                    solar_power_kw=thermal_res.solar_power_kw[t_idx].tolist(),
                    battery_soc=thermal_res.battery_soc[t_idx].tolist(),
                    proton_flux_cm2_s=rad_res.proton_flux_cm2_s[t_idx].tolist(),
                    electron_flux_cm2_s=rad_res.electron_flux_cm2_s[t_idx].tolist(),
                    seu_rate_per_s=rad_res.seu_rate_per_s[t_idx].tolist(),
                    goodput_u_eff=rad_res.goodput_u_eff[t_idx].tolist(),
                    best_ogs_id=link_res.best_ogs_id[t_idx],
                    best_link_mode=modes_t,
                    optical_margin_db=link_res.optical_margin_db[t_idx].tolist(),
                    rf_margin_db=link_res.rf_margin_db[t_idx].tolist(),
                    downlink_gbps=link_res.downlink_gbps[t_idx].tolist(),
                    nvme_buffer_tb=link_res.nvme_buffer_tb[t_idx].tolist(),
                    nvme_dropped_gb=link_res.nvme_dropped_gb[t_idx].tolist(),
                    isl_edges=orbit_res.isl_edges[t_idx],
                )
            )

        mean_sat_drag_dv = float(np.mean(np.sum(orbit_res.drag_accel_m_s2 * dt_s, axis=0)))
        sim_duration_s = n_steps * dt_s
        annualized_dv = mean_sat_drag_dv * (SECONDS_PER_YEAR / sim_duration_s)

        summary = SimulationSummary(
            scenario_id=config.scenario_id,
            duration_minutes=float(config.duration_minutes),
            mean_sun_fraction=float(np.mean(orbit_res.sun_fraction)),
            mean_goodput_u_eff=float(np.mean(rad_res.goodput_u_eff)),
            mean_radiator_temp_k=float(np.mean(thermal_res.radiator_temp_k)),
            min_battery_soc=float(np.min(thermal_res.battery_soc)),
            total_drag_dv_m_s=mean_sat_drag_dv,
            annualized_drag_dv_m_s_yr=annualized_dv,
            peak_nvme_tb=float(np.max(link_res.nvme_buffer_tb)),
            total_dropped_gb=link_res.total_dropped_gb,
            total_downlinked_gb=link_res.total_downlinked_gb,
            empirical_gamma_max_bits_per_j=link_res.empirical_gamma_max_bits_per_j,
            optical_availability_pct=100.0 * opt_count / total_sat_steps,
            rf_fallback_pct=100.0 * rf_count / total_sat_steps,
            blackout_pct=100.0 * blackout_count / total_sat_steps,
            mean_downlink_gbps=float(np.mean(link_res.downlink_gbps)),
        )

        provenance = build_provenance_bundle(
            config=config,
            summary=summary,
            seeds_dir=active_cache.seeds_dir,
            api_sources=active_cache.get_api_lineage(),
        )
        return telemetry, summary, provenance
    finally:
        if owns_cache:
            active_cache.close()
