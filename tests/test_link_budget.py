from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from helios_dc.models import GroundStationSpec, SatelliteNodeSpec, WeatherPoint
from helios_dc.physics.link_budget import (
    compute_optical_link,
    compute_rf_link,
    evaluate_links_and_buffers,
)


def _sat(nvme_capacity_tb: float = 0.01) -> SatelliteNodeSpec:
    return SatelliteNodeSpec(
        mass_kg=500.0,
        drag_area_m2=5.0,
        it_power_kw=10.0,
        bus_power_kw=0.5,
        solar_area_m2=30.0,
        radiator_area_m2=12.0,
        battery_capacity_kwh=12.0,
        nvme_capacity_tb=nvme_capacity_tb,
    )


def _station(sid: str = "ogs-test") -> GroundStationSpec:
    return GroundStationSpec(
        id=sid,
        name=sid,
        lat_deg=-24.6,
        lon_deg=-70.4,
        alt_m=2600.0,
        has_optical=True,
        optical_rx_aperture_m=0.8,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    )


def _weather(
    low: float = 0.0,
    mid: float = 0.0,
    high: float = 0.0,
    rain: float = 0.0,
    vis: float | None = None,
) -> WeatherPoint:
    return WeatherPoint(
        timestamp_utc=datetime(2024, 5, 11, 0, 0, tzinfo=timezone.utc),
        cloud_cover_pct=max(low, mid, high),
        cloud_low_pct=low,
        cloud_mid_pct=mid,
        cloud_high_pct=high,
        precipitation_mm_h=rain,
        relative_humidity_pct=40.0,
        visibility_m=vis,
    )


def test_optical_handles_none_visibility_and_kim_kruse() -> None:
    sat = _sat()
    st = _station()
    clear_none = _weather(vis=None)
    clear_vis = _weather(vis=50_000.0)
    fog_vis = _weather(vis=500.0)

    m_none, r_none = compute_optical_link(sat, st, clear_none, elev_deg=45.0, range_m=800_000.0)
    m_clear, r_clear = compute_optical_link(sat, st, clear_vis, elev_deg=45.0, range_m=800_000.0)
    m_fog, r_fog = compute_optical_link(sat, st, fog_vis, elev_deg=45.0, range_m=800_000.0)

    assert m_none > 0.0 and r_none > 1.0
    assert m_clear < m_none
    assert m_fog < m_clear
    assert r_fog == 0.0


def test_low_cloud_triggers_rf_fallback() -> None:
    sat = _sat()
    st = _station()
    overcast = _weather(low=95.0, rain=0.0, vis=None)

    opt_m, opt_r = compute_optical_link(sat, st, overcast, elev_deg=45.0, range_m=800_000.0)
    rf_m, rf_r = compute_rf_link(sat, st, overcast, elev_deg=45.0, range_m=800_000.0)
    assert opt_m < 0.0 and opt_r == 0.0
    assert rf_m > 0.0 and rf_r > 0.0

    res = evaluate_links_and_buffers(
        satellite=sat,
        stations=[st],
        station_elev_deg=np.array([[[45.0]]]),
        station_range_m=np.array([[[800_000.0]]]),
        weather_by_station_t=[[overcast]],
        it_power_actual_kw=np.array([[10.0]]),
        dt_s=60.0,
    )
    assert res.best_link_mode[0][0] == "rf"
    assert res.best_ogs_id[0][0] == st.id


def test_greedy_single_beam_and_nvme_overflow() -> None:
    sat = _sat(nvme_capacity_tb=0.001)  # 1 GB NVMe buffer
    st = _station("ogs-1")
    w_clear = _weather(low=0.0)

    # 2 satellites competing for 1 OGS -> only 1 satellite gets assigned; other drops overflow.
    elev = np.array([[[45.0], [45.0]]])
    rng = np.array([[[800_000.0], [800_000.0]]])
    res = evaluate_links_and_buffers(
        satellite=sat,
        stations=[st],
        station_elev_deg=elev,
        station_range_m=rng,
        weather_by_station_t=[[w_clear]],
        it_power_actual_kw=np.array([[10.0, 10.0]]),
        dt_s=60.0,
        workload_gamma_bits_per_j=2.0e5,  # 10 kW * 60s * 2e5 = 1.2e11 bits = 15 GB > 1 GB buffer
    )
    assigned_count = sum(1 for ogs in res.best_ogs_id[0] if ogs is not None)
    assert assigned_count == 1
    assert res.total_dropped_gb > 0.0
    assert res.total_downlinked_gb > 0.0
