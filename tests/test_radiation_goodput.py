from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from helios_dc.models import SatelliteNodeSpec
from helios_dc.physics.radiation import (
    evaluate_radiation_constellation,
    young_daly_goodput,
    young_daly_optimal_checkpoint_s,
)


def _sat(shielding_mm_al: float = 4.0) -> SatelliteNodeSpec:
    return SatelliteNodeSpec(
        mass_kg=500.0,
        drag_area_m2=5.0,
        it_power_kw=5.0,
        bus_power_kw=0.5,
        solar_area_m2=25.0,
        radiator_area_m2=10.0,
        battery_capacity_kwh=10.0,
        shielding_mm_al=shielding_mm_al,
        seu_cross_section_cm2=1.0e-9,
        checkpoint_seconds=30.0,
    )


def test_aep8_saa_vs_quiet_and_nan_safety() -> None:
    ts = [datetime(2024, 5, 11, 12, 0, 0, tzinfo=timezone.utc)]
    # Col 0: SAA core (-25, -45); Col 1: Quiet mid-latitude (35, -120); Col 2: North polar (75, 10)
    lats = np.array([[-25.0, 35.0, 75.0]])
    lons = np.array([[-45.0, -120.0, 10.0]])
    alts = np.array([[550.0, 550.0, 550.0]])

    res = evaluate_radiation_constellation(lats, lons, alts, ts, _sat(), sep_pfu_series=[0.0])
    assert np.all(np.isfinite(res.proton_flux_cm2_s))
    assert np.all(np.isfinite(res.electron_flux_cm2_s))
    assert bool(res.is_saa[0, 0]) is True
    assert bool(res.is_saa[0, 1]) is False
    assert res.seu_rate_per_s[0, 0] > res.seu_rate_per_s[0, 1]
    assert res.goodput_u_eff[0, 0] < res.goodput_u_eff[0, 1]


def test_polar_sep_injection_and_shielding_attenuation() -> None:
    ts = [datetime(2024, 5, 11, 12, 0, 0, tzinfo=timezone.utc)]
    lats = np.array([[70.0, 20.0]])
    lons = np.array([[0.0, 0.0]])
    alts = np.array([[550.0, 550.0]])

    thin = evaluate_radiation_constellation(
        lats, lons, alts, ts, _sat(shielding_mm_al=2.0), sep_pfu_series=[500.0]
    )
    thick = evaluate_radiation_constellation(
        lats, lons, alts, ts, _sat(shielding_mm_al=12.0), sep_pfu_series=[500.0]
    )
    # Polar latitude receives SEP injection while low-latitude (20 deg) does not.
    assert thin.proton_flux_cm2_s[0, 0] > 100.0
    assert thin.proton_flux_cm2_s[0, 1] < 10.0
    assert thin.goodput_u_eff[0, 0] < thin.goodput_u_eff[0, 1]
    assert thick.seu_rate_per_s[0, 0] < thin.seu_rate_per_s[0, 0]
    assert thick.goodput_u_eff[0, 0] > thin.goodput_u_eff[0, 0]


def test_young_daly_optimal_checkpoint_unimodal() -> None:
    lam = 0.01
    tau_opt = young_daly_optimal_checkpoint_s(lam)
    u_too_fast = float(young_daly_goodput(lam, checkpoint_seconds=2.0))
    u_opt = float(young_daly_goodput(lam, checkpoint_seconds=tau_opt))
    u_too_slow = float(young_daly_goodput(lam, checkpoint_seconds=300.0))
    assert u_opt > u_too_fast
    assert u_opt > u_too_slow
