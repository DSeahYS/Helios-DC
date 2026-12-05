from __future__ import annotations

import numpy as np
import pytest

from helios_dc.models import SatelliteNodeSpec
from helios_dc.physics.thermal_power import (
    compute_radiator_env_loads_w,
    compute_radiator_rejection_w,
    simulate_thermal_power_constellation,
    solve_steady_state_radiator_temp,
)


def _sat(radiator_area_m2: float = 12.0, it_power_kw: float = 5.0) -> SatelliteNodeSpec:
    return SatelliteNodeSpec(
        mass_kg=500.0,
        drag_area_m2=6.0,
        it_power_kw=it_power_kw,
        bus_power_kw=0.6,
        solar_area_m2=28.0,
        radiator_area_m2=radiator_area_m2,
        battery_capacity_kwh=10.0,
        battery_max_dod=0.35,
    )


def test_steady_state_exact_energy_conservation() -> None:
    sat = _sat(radiator_area_m2=10.0, it_power_kw=5.0)
    t_ss = solve_steady_state_radiator_temp(sat, it_power_kw=5.0, sun_fraction=1.0, alt_km=550.0)
    q_sol, q_alb, q_ir = compute_radiator_env_loads_w(sat, sun_fraction=1.0, alt_km=550.0)
    q_in = (5.0 + sat.bus_power_kw) * 1000.0 + q_sol + q_alb + q_ir
    q_out = compute_radiator_rejection_w(sat, t_ss)
    assert q_out == pytest.approx(q_in, rel=1e-10, abs=1e-6)


def test_transient_converges_to_steady_state() -> None:
    sat = _sat(radiator_area_m2=16.0, it_power_kw=4.0)
    t_ss = solve_steady_state_radiator_temp(sat, it_power_kw=4.0, sun_fraction=1.0, alt_km=550.0)
    n_t = 300
    res = simulate_thermal_power_constellation(
        satellite=sat,
        sun_fraction=np.ones((n_t, 1)),
        alt_km=np.full((n_t, 1), 550.0),
        dt_s=60.0,
        initial_temp_k=260.0,
    )
    assert not np.any(res.thermal_throttled)
    assert res.radiator_temp_k[-1, 0] == pytest.approx(t_ss, abs=1e-3)


def test_thermal_gpu_throttling_protects_junction() -> None:
    # Undersized radiator forces throttling below 358 K - 15 K = 343 K.
    sat = _sat(radiator_area_m2=2.0, it_power_kw=8.0)
    t_rad_max = sat.max_junction_temp_k - sat.loop_delta_t_k
    res = simulate_thermal_power_constellation(
        satellite=sat,
        sun_fraction=np.ones((60, 1)),
        alt_km=np.full((60, 1), 550.0),
        dt_s=60.0,
        initial_temp_k=335.0,
    )
    assert np.any(res.thermal_throttled)
    assert np.min(res.it_power_actual_kw) < sat.it_power_kw
    assert np.max(res.radiator_temp_k) <= t_rad_max + 1e-6


def test_battery_eclipse_discharge_and_dod_guard() -> None:
    sat = _sat(radiator_area_m2=15.0, it_power_kw=6.0)
    sat_no_bus = sat.model_copy(update={"bus_power_kw": 0.0})
    # Pure IT load in eclipse sheds completely at 1 - max_dod, holding SoC >= 0.65.
    res_no_bus = simulate_thermal_power_constellation(
        satellite=sat_no_bus,
        sun_fraction=np.zeros((120, 1)),
        alt_km=np.full((120, 1), 550.0),
        dt_s=60.0,
        initial_soc=1.0,
    )
    min_allowed_soc = 1.0 - sat_no_bus.battery_max_dod
    assert np.min(res_no_bus.battery_soc) >= min_allowed_soc - 1e-6
    assert res_no_bus.it_power_actual_kw[-1, 0] == pytest.approx(0.0, abs=1e-6)

    # With active bus survival load, IT still sheds to 0 once DoD limit is reached.
    res_with_bus = simulate_thermal_power_constellation(
        satellite=sat,
        sun_fraction=np.zeros((120, 1)),
        alt_km=np.full((120, 1), 550.0),
        dt_s=60.0,
        initial_soc=1.0,
    )
    assert res_with_bus.it_power_actual_kw[-1, 0] == pytest.approx(0.0, abs=1e-6)
