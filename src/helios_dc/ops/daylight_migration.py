from __future__ import annotations

import math
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Sequence

import numpy as np

from helios_dc.cache import DEFAULT_OGS_STATIONS, HeliosDataCache, _parse_iso_utc
from helios_dc.models import HeliosBaseModel, SatelliteNodeSpec
from helios_dc.physics.link_budget import SPEED_OF_LIGHT_M_S
from helios_dc.physics.orbit import propagate_constellation
from helios_dc.physics.radiation import evaluate_radiation_constellation
from helios_dc.physics.thermal_power import BATTERY_EFFICIENCY, SOLAR_CONSTANT_W_M2

T_LOOKAHEAD_S = 120.0
LI_ION_KWH_PER_KG = 0.16
SOLAR_ARRAY_KG_PER_M2 = 2.8
LAUNCH_COST_USD_PER_KG = 2500.0
GPU_KW_PER_CHIP = 0.7
AMORTIZATION_HOURS_5YR = 5.0 * 365.25 * 24.0
HARDWARE_CAPEX_PER_GPU_USD = 35_000.0

DEFAULT_STATE_SIZES_GB: list[float] = [0.05, 0.5, 5.0, 25.0, 100.0, 250.0]

DEFAULT_STARLINK_COMPUTE_SPEC = SatelliteNodeSpec(
    mass_kg=450.0,
    drag_area_m2=6.0,
    it_power_kw=10.0,
    bus_power_kw=1.0,
    solar_area_m2=40.0,
    radiator_area_m2=16.0,
    battery_capacity_kwh=20.0,
    battery_max_dod=0.35,
    isl_rate_gbps=2.5,
)


class MigrationSweepPoint(HeliosBaseModel):
    """Economics and physics tradeoff for one checkpoint state size."""

    state_size_gb: float
    transfer_duration_s: float
    fits_in_lookahead: bool
    migration_overhead_fraction: float
    battery_mass_deleted_kg: float
    solar_area_saved_m2: float
    launch_capex_saved_usd: float
    lcoc_baseline_usd_per_gpu_hr: float
    lcoc_migrated_usd_per_gpu_hr: float
    lcoc_delta_usd_per_gpu_hr: float
    viable: bool


class DaylightMigrationReport(HeliosBaseModel):
    """Aggregate report for real Starlink multi-plane daylight live-migration."""

    start_utc: datetime
    duration_minutes: float
    step_seconds: float
    constellation_size: int
    lookahead_seconds: float
    isl_rate_gbps: float
    eclipse_fraction: float
    saa_fraction: float
    hazard_fraction: float
    min_sunlit_sats: int
    mean_isl_edges: float
    migrations_scheduled: int
    migrations_routed: int
    isl_reachability_pct: float
    mean_isl_hops: float
    mean_prop_delay_ms: float
    max_viable_state_gb: float
    sweep: list[MigrationSweepPoint]


def _bfs_shortest_isl_path(
    start_sat: int,
    target_candidates: set[int],
    isl_edges: list[tuple[int, int]],
    eci_pos_m: np.ndarray,
) -> tuple[int, float] | None:
    if start_sat in target_candidates:
        return 0, 0.0
    adj: dict[int, list[int]] = defaultdict(list)
    for u, v in isl_edges:
        adj[u].append(v)
        adj[v].append(u)

    visited = {start_sat}
    parent: dict[int, int | None] = {start_sat: None}
    queue: deque[int] = deque([start_sat])
    target: int | None = None
    while queue:
        u = queue.popleft()
        if u in target_candidates:
            target = u
            break
        for v in adj.get(u, ()):
            if v not in visited:
                visited.add(v)
                parent[v] = u
                queue.append(v)
    if target is None:
        return None
    hops = 0
    prop_s = 0.0
    cur = target
    while parent[cur] is not None:
        prev = parent[cur]
        assert prev is not None
        hops += 1
        prop_s += float(np.linalg.norm(eci_pos_m[cur] - eci_pos_m[prev])) / SPEED_OF_LIGHT_M_S
        cur = prev
    return hops, prop_s


def _mean_run_duration_s(mask: np.ndarray, dt_s: float, default_s: float) -> float:
    durations: list[float] = []
    n_t, n_sat = mask.shape
    for s_idx in range(n_sat):
        run = 0
        for t_idx in range(n_t):
            if mask[t_idx, s_idx]:
                run += 1
            elif run > 0:
                if run < n_t:
                    durations.append(run * dt_s)
                run = 0
        if 0 < run < n_t:
            durations.append(run * dt_s)
    return float(np.mean(durations)) if durations else default_s


def run_daylight_migration(
    cache: HeliosDataCache | None = None,
    duration_minutes: float = 120.0,
    step_seconds: float = 30.0,
    state_sizes_gb: Sequence[float] | None = None,
) -> DaylightMigrationReport:
    """Evaluate lookahead eclipse/SAA live-migration over the real 24-sat Starlink OMM slice."""
    owns_cache = cache is None
    active_cache = cache if cache is not None else HeliosDataCache()
    try:
        starlink_omms = active_cache.get_omm_records("starlink")
        if not starlink_omms:
            raise RuntimeError("Starlink OMM cache is empty")

        epochs = [_parse_iso_utc(str(rec["EPOCH"])) for rec in starlink_omms]
        start_utc = max(epochs)
        dt_s = float(step_seconds)
        n_steps = max(2, int(math.ceil((duration_minutes * 60.0) / dt_s)))
        timestamps_utc = [start_utc + timedelta(seconds=idx * dt_s) for idx in range(n_steps)]

        sat = DEFAULT_STARLINK_COMPUTE_SPEC
        orbit_res = propagate_constellation(
            omm_records=starlink_omms,
            timestamps_utc=timestamps_utc,
            stations=DEFAULT_OGS_STATIONS,
            satellite=sat,
        )
        rad_res = evaluate_radiation_constellation(
            lat_deg=orbit_res.lat_deg,
            lon_deg=orbit_res.lon_deg,
            alt_km=orbit_res.alt_km,
            timestamps_utc=timestamps_utc,
            satellite=sat,
        )

        eclipse_mask = orbit_res.sun_fraction < 0.10
        hazard_mask = eclipse_mask | rad_res.is_saa
        n_sat = len(starlink_omms)

        k_look = max(1, int(round(T_LOOKAHEAD_S / dt_s)))
        migrations_scheduled = 0
        migrations_routed = 0
        hops_list: list[int] = []
        prop_delays_s: list[float] = []

        for t_idx in range(max(1, n_steps - k_look)):
            window_end = min(n_steps, t_idx + k_look + 1)
            healthy_peers = {
                s_idx
                for s_idx in range(n_sat)
                if not np.any(hazard_mask[t_idx:window_end, s_idx])
            }
            if not healthy_peers:
                healthy_peers = {s_idx for s_idx in range(n_sat) if not hazard_mask[t_idx, s_idx]}

            for s_idx in range(n_sat):
                entering_hazard = (
                    (not hazard_mask[t_idx, s_idx])
                    and bool(np.any(hazard_mask[t_idx + 1 : window_end, s_idx]))
                )
                if entering_hazard:
                    migrations_scheduled += 1
                    routed = _bfs_shortest_isl_path(
                        s_idx,
                        healthy_peers - {s_idx},
                        orbit_res.isl_edges[t_idx],
                        orbit_res.eci_pos_m[t_idx],
                    )
                    if routed is not None:
                        migrations_routed += 1
                        hops_list.append(routed[0])
                        prop_delays_s.append(routed[1])

        reach_ratio = (
            migrations_routed / migrations_scheduled if migrations_scheduled > 0 else 1.0
        )
        mean_hops = float(np.mean(hops_list)) if hops_list else 1.0
        mean_prop_s = float(np.mean(prop_delays_s)) if prop_delays_s else 0.005

        eclipse_frac = float(np.mean(eclipse_mask))
        saa_frac = float(np.mean(rad_res.is_saa))
        hazard_frac = float(np.mean(hazard_mask))
        min_sunlit = int(np.min(np.sum(~hazard_mask, axis=1)))
        mean_edges = float(np.mean([len(e) for e in orbit_res.isl_edges]))

        t_ecl_s = _mean_run_duration_s(eclipse_mask, dt_s, default_s=2100.0)
        t_sun_s = _mean_run_duration_s(~hazard_mask, dt_s, default_s=3400.0)

        p_full_kw = sat.it_power_kw + sat.bus_power_kw
        p_hk_kw = 0.25 * sat.bus_power_kw
        e_full_kwh = (p_full_kw * (t_ecl_s / 3600.0)) / (sat.battery_max_dod * BATTERY_EFFICIENCY)
        e_hk_kwh = (p_hk_kw * (t_ecl_s / 3600.0)) / (sat.battery_max_dod * BATTERY_EFFICIENCY)

        p_rech_full_kw = (e_full_kwh * sat.battery_max_dod) / (
            BATTERY_EFFICIENCY * max(1e-3, t_sun_s / 3600.0)
        )
        p_rech_hk_kw = (e_hk_kwh * sat.battery_max_dod) / (
            BATTERY_EFFICIENCY * max(1e-3, t_sun_s / 3600.0)
        )
        solar_full_m2 = (p_rech_full_kw * 1000.0) / (SOLAR_CONSTANT_W_M2 * sat.solar_eff)
        solar_hk_m2 = (p_rech_hk_kw * 1000.0) / (SOLAR_CONSTANT_W_M2 * sat.solar_eff)

        gpu_count = sat.it_power_kw / GPU_KW_PER_CHIP
        mean_goodput = float(np.mean(rad_res.goodput_u_eff))

        batt_full_mass_kg = e_full_kwh / LI_ION_KWH_PER_KG
        solar_full_mass_kg = solar_full_m2 * SOLAR_ARRAY_KG_PER_M2
        base_mass_kg = sat.mass_kg + batt_full_mass_kg + solar_full_mass_kg
        base_capex_usd = (
            base_mass_kg * LAUNCH_COST_USD_PER_KG + gpu_count * HARDWARE_CAPEX_PER_GPU_USD
        )
        base_gpu_hrs = gpu_count * AMORTIZATION_HOURS_5YR * mean_goodput
        lcoc_baseline = base_capex_usd / max(1.0, base_gpu_hrs)

        sizes = list(state_sizes_gb) if state_sizes_gb is not None else list(DEFAULT_STATE_SIZES_GB)
        sweep: list[MigrationSweepPoint] = []
        max_viable = 0.0

        for state_gb in sizes:
            transfer_s = (float(state_gb) * 8.0) / sat.isl_rate_gbps + mean_prop_s
            overhead_frac = min(1.0, transfer_s / max(1.0, t_sun_s))
            fits_lookahead = transfer_s <= T_LOOKAHEAD_S

            if fits_lookahead:
                ride_through_frac = 0.0
            else:
                overflow_s = transfer_s - T_LOOKAHEAD_S
                ride_through_frac = min(1.0, overflow_s / max(1.0, t_ecl_s))

            batt_saved_kg = max(
                0.0,
                ((e_full_kwh - e_hk_kwh) / LI_ION_KWH_PER_KG)
                * reach_ratio
                * (1.0 - ride_through_frac),
            )
            solar_saved_m2 = max(
                0.0,
                (solar_full_m2 - solar_hk_m2) * reach_ratio * (1.0 - ride_through_frac),
            )
            solar_saved_mass_kg = solar_saved_m2 * SOLAR_ARRAY_KG_PER_M2
            capex_saved_usd = (batt_saved_kg + solar_saved_mass_kg) * LAUNCH_COST_USD_PER_KG

            mig_capex_usd = max(0.0, base_capex_usd - capex_saved_usd)
            duty_factor = max(0.05, 1.0 - overhead_frac)
            if not fits_lookahead:
                duty_factor *= max(0.05, 1.0 - 0.5 * ride_through_frac)
            mig_gpu_hrs = base_gpu_hrs * duty_factor
            lcoc_migrated = mig_capex_usd / max(1.0, mig_gpu_hrs)
            lcoc_delta = lcoc_migrated - lcoc_baseline

            viable = bool(fits_lookahead and lcoc_delta < 0.0 and batt_saved_kg > 0.0)
            if viable:
                max_viable = max(max_viable, float(state_gb))

            sweep.append(
                MigrationSweepPoint(
                    state_size_gb=float(state_gb),
                    transfer_duration_s=round(transfer_s, 4),
                    fits_in_lookahead=fits_lookahead,
                    migration_overhead_fraction=round(overhead_frac, 6),
                    battery_mass_deleted_kg=round(batt_saved_kg, 4),
                    solar_area_saved_m2=round(solar_saved_m2, 4),
                    launch_capex_saved_usd=round(capex_saved_usd, 2),
                    lcoc_baseline_usd_per_gpu_hr=round(lcoc_baseline, 4),
                    lcoc_migrated_usd_per_gpu_hr=round(lcoc_migrated, 4),
                    lcoc_delta_usd_per_gpu_hr=round(lcoc_delta, 4),
                    viable=viable,
                )
            )

        return DaylightMigrationReport(
            start_utc=start_utc,
            duration_minutes=float(duration_minutes),
            step_seconds=float(step_seconds),
            constellation_size=n_sat,
            lookahead_seconds=T_LOOKAHEAD_S,
            isl_rate_gbps=sat.isl_rate_gbps,
            eclipse_fraction=round(eclipse_frac, 6),
            saa_fraction=round(saa_frac, 6),
            hazard_fraction=round(hazard_frac, 6),
            min_sunlit_sats=min_sunlit,
            mean_isl_edges=round(mean_edges, 2),
            migrations_scheduled=migrations_scheduled,
            migrations_routed=migrations_routed,
            isl_reachability_pct=round(100.0 * reach_ratio, 2),
            mean_isl_hops=round(mean_hops, 3),
            mean_prop_delay_ms=round(mean_prop_s * 1000.0, 4),
            max_viable_state_gb=max_viable,
            sweep=sweep,
        )
    finally:
        if owns_cache:
            active_cache.close()
