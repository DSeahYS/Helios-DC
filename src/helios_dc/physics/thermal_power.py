from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from helios_dc.models import SatelliteNodeSpec

STEFAN_BOLTZMANN_W_M2_K4 = 5.670374419e-8
SOLAR_CONSTANT_W_M2 = 1361.0
EARTH_ALBEDO = 0.30
EARTH_IR_W_M2 = 237.0
DEEP_SPACE_TEMP_K = 3.0
EARTH_RADIUS_KM = 6378.137
BATTERY_EFFICIENCY = 0.95
RADIATOR_SOLAR_INCIDENCE_FACTOR = 0.25


def compute_radiator_env_loads_w(
    satellite: SatelliteNodeSpec,
    sun_fraction: float,
    alt_km: float,
) -> tuple[float, float, float]:
    """Return ``(q_solar_w, q_albedo_w, q_planet_ir_w)`` absorbed by a two-sided radiator."""
    r_ratio = EARTH_RADIUS_KM / (EARTH_RADIUS_KM + max(alt_km, 100.0))
    # Summed Earth view factor across both faces of an edge-oriented deployable panel.
    earth_view_factor = 0.5 * (r_ratio * r_ratio)
    nu = max(0.0, min(1.0, float(sun_fraction)))

    q_solar_w = (
        satellite.radiator_alpha
        * SOLAR_CONSTANT_W_M2
        * nu
        * satellite.radiator_area_m2
        * RADIATOR_SOLAR_INCIDENCE_FACTOR
    )
    q_albedo_w = (
        satellite.radiator_alpha
        * EARTH_ALBEDO
        * SOLAR_CONSTANT_W_M2
        * nu
        * satellite.radiator_area_m2
        * earth_view_factor
    )
    q_planet_ir_w = (
        satellite.radiator_epsilon
        * EARTH_IR_W_M2
        * satellite.radiator_area_m2
        * earth_view_factor
    )
    return q_solar_w, q_albedo_w, q_planet_ir_w


def compute_radiator_rejection_w(
    satellite: SatelliteNodeSpec,
    radiator_temp_k: float,
) -> float:
    """Two-sided Stefan-Boltzmann radiative heat rejection in Watts."""
    t_k = max(DEEP_SPACE_TEMP_K, float(radiator_temp_k))
    return (
        2.0
        * satellite.radiator_epsilon
        * STEFAN_BOLTZMANN_W_M2_K4
        * satellite.radiator_area_m2
        * (t_k**4 - DEEP_SPACE_TEMP_K**4)
    )


def solve_steady_state_radiator_temp(
    satellite: SatelliteNodeSpec,
    it_power_kw: float,
    sun_fraction: float,
    alt_km: float,
) -> float:
    """Exact steady-state radiator equilibrium temperature in Kelvin."""
    q_sol_w, q_alb_w, q_ir_w = compute_radiator_env_loads_w(satellite, sun_fraction, alt_km)
    q_in_w = (it_power_kw + satellite.bus_power_kw) * 1000.0 + q_sol_w + q_alb_w + q_ir_w
    rad_coeff = 2.0 * satellite.radiator_epsilon * STEFAN_BOLTZMANN_W_M2_K4 * satellite.radiator_area_m2
    t4 = (DEEP_SPACE_TEMP_K**4) + q_in_w / rad_coeff
    return float(t4**0.25)


def _advance_radiator_temp(
    t_prev_k: float,
    q_in_w: float,
    satellite: SatelliteNodeSpec,
    dt_s: float,
) -> float:
    """Unconditionally stable Backward-Euler Newton step for the RC radiator thermal node."""
    rad_coeff = 2.0 * satellite.radiator_epsilon * STEFAN_BOLTZMANN_W_M2_K4 * satellite.radiator_area_m2
    alpha = dt_s / satellite.thermal_capacitance_j_per_k
    t = max(DEEP_SPACE_TEMP_K, float(t_prev_k))
    for _ in range(8):
        f = t - t_prev_k - alpha * (q_in_w - rad_coeff * (t**4 - DEEP_SPACE_TEMP_K**4))
        df = 1.0 + alpha * 4.0 * rad_coeff * (t**3)
        t_next = max(DEEP_SPACE_TEMP_K, t - f / df)
        if abs(t_next - t) < 1e-10:
            return float(t_next)
        t = t_next
    return float(t)


@dataclass
class ThermalPowerResult:
    radiator_temp_k: np.ndarray
    thermal_throttled: np.ndarray
    it_power_actual_kw: np.ndarray
    solar_power_kw: np.ndarray
    battery_soc: np.ndarray


def simulate_thermal_power_constellation(
    satellite: SatelliteNodeSpec,
    sun_fraction: np.ndarray,
    alt_km: np.ndarray,
    dt_s: float,
    initial_temp_k: float | None = None,
    initial_soc: float = 1.0,
) -> ThermalPowerResult:
    """Couple RC radiator transient, junction thermal throttling, solar generation, and battery SoC."""
    n_t, n_sat = sun_fraction.shape
    radiator_temp_k = np.empty((n_t, n_sat), dtype=np.float64)
    thermal_throttled = np.zeros((n_t, n_sat), dtype=bool)
    it_power_actual_kw = np.empty((n_t, n_sat), dtype=np.float64)
    solar_power_kw = np.empty((n_t, n_sat), dtype=np.float64)
    battery_soc = np.empty((n_t, n_sat), dtype=np.float64)

    t_rad_max_k = satellite.max_junction_temp_k - satellite.loop_delta_t_k
    min_soc = 1.0 - satellite.battery_max_dod
    dt_hr = dt_s / 3600.0

    t_curr = np.empty(n_sat, dtype=np.float64)
    for s_idx in range(n_sat):
        if initial_temp_k is not None:
            t_curr[s_idx] = float(initial_temp_k)
        else:
            t_eq = solve_steady_state_radiator_temp(
                satellite,
                satellite.it_power_kw,
                float(sun_fraction[0, s_idx]),
                float(alt_km[0, s_idx]),
            )
            t_curr[s_idx] = min(t_eq, t_rad_max_k)

    soc_curr = np.full(n_sat, float(max(0.0, min(1.0, initial_soc))), dtype=np.float64)

    for t_idx in range(n_t):
        for s_idx in range(n_sat):
            nu = float(sun_fraction[t_idx, s_idx])
            alt = float(alt_km[t_idx, s_idx])

            p_sol_kw = (SOLAR_CONSTANT_W_M2 * satellite.solar_area_m2 * satellite.solar_eff * nu) / 1000.0
            solar_power_kw[t_idx, s_idx] = p_sol_kw

            avail_batt_kwh = max(0.0, soc_curr[s_idx] - min_soc) * satellite.battery_capacity_kwh
            max_discharge_kw = (avail_batt_kwh * BATTERY_EFFICIENCY) / dt_hr
            max_load_kw = p_sol_kw + max_discharge_kw
            it_power_cap_kw = max(0.0, min(satellite.it_power_kw, max_load_kw - satellite.bus_power_kw))

            q_sol_w, q_alb_w, q_ir_w = compute_radiator_env_loads_w(satellite, nu, alt)
            q_env_w = q_sol_w + q_alb_w + q_ir_w

            q_trial_w = (it_power_cap_kw + satellite.bus_power_kw) * 1000.0 + q_env_w
            t_trial = _advance_radiator_temp(t_curr[s_idx], q_trial_w, satellite, dt_s)

            if t_trial > t_rad_max_k:
                thermal_throttled[t_idx, s_idx] = True
                q_emit_max_w = compute_radiator_rejection_w(satellite, t_rad_max_k)
                q_cap_w = satellite.thermal_capacitance_j_per_k * (t_rad_max_k - t_curr[s_idx]) / dt_s
                max_total_in_w = q_emit_max_w + q_cap_w
                it_therm_kw = max(
                    0.0,
                    (max_total_in_w - q_env_w) / 1000.0 - satellite.bus_power_kw,
                )
                p_it_kw = min(it_power_cap_kw, it_therm_kw)
                q_actual_w = (p_it_kw + satellite.bus_power_kw) * 1000.0 + q_env_w
                t_next = _advance_radiator_temp(t_curr[s_idx], q_actual_w, satellite, dt_s)
            else:
                p_it_kw = it_power_cap_kw
                t_next = t_trial

            t_curr[s_idx] = t_next
            radiator_temp_k[t_idx, s_idx] = t_next
            it_power_actual_kw[t_idx, s_idx] = p_it_kw

            net_kw = p_sol_kw - (p_it_kw + satellite.bus_power_kw)
            if net_kw >= 0.0:
                delta_kwh = net_kw * dt_hr * BATTERY_EFFICIENCY
            else:
                delta_kwh = net_kw * dt_hr / BATTERY_EFFICIENCY
            soc_curr[s_idx] = min(1.0, max(0.0, soc_curr[s_idx] + delta_kwh / satellite.battery_capacity_kwh))
            battery_soc[t_idx, s_idx] = soc_curr[s_idx]

    return ThermalPowerResult(
        radiator_temp_k=radiator_temp_k,
        thermal_throttled=thermal_throttled,
        it_power_actual_kw=it_power_actual_kw,
        solar_power_kw=solar_power_kw,
        battery_soc=battery_soc,
    )
