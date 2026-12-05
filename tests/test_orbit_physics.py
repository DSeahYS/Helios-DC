from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from helios_dc.cache import DEFAULT_OGS_STATIONS, HeliosDataCache
from helios_dc.models import GroundStationSpec, OrbitShellSpec, SatelliteNodeSpec
from helios_dc.physics.orbit import (
    MIN_ISL_RADIUS_M,
    compute_isl_edges,
    propagate_constellation,
    synthesize_walker_omm,
    to_satkit_time,
)


def _sample_sat() -> SatelliteNodeSpec:
    return SatelliteNodeSpec(
        mass_kg=450.0,
        drag_area_m2=6.0,
        it_power_kw=5.0,
        bus_power_kw=0.6,
        solar_area_m2=28.0,
        radiator_area_m2=10.0,
        battery_capacity_kwh=12.0,
    )


def test_naive_datetime_rejected() -> None:
    naive = datetime(2026, 5, 1, 12, 0, 0)
    with pytest.raises(ValueError, match="UTC tzinfo required"):
        to_satkit_time(naive)

    shell = OrbitShellSpec(
        name="TEST",
        altitude_km=550.0,
        inclination_deg=53.0,
        raan_deg=0.0,
        num_planes=1,
        sats_per_plane=1,
    )
    with pytest.raises(ValueError, match="UTC tzinfo required"):
        synthesize_walker_omm(shell, naive)


def test_real_celestrak_tanager_and_stations_propagation(tmp_path) -> None:
    with HeliosDataCache(db_path=tmp_path / "cache.duckdb") as cache:
        tanager_omms = cache.get_omm_records("tanager")
        station_omms = cache.get_omm_records("stations")[:2]
    assert len(tanager_omms) >= 1
    assert len(station_omms) >= 1

    epoch_str = str(tanager_omms[0]["EPOCH"]).rstrip("Z")
    start_utc = datetime.fromisoformat(epoch_str).replace(tzinfo=timezone.utc)
    times = [start_utc + timedelta(seconds=60 * i) for i in range(10)]
    res = propagate_constellation(
        omm_records=tanager_omms + station_omms,
        timestamps_utc=times,
        stations=DEFAULT_OGS_STATIONS[:2],
        satellite=_sample_sat(),
    )
    assert res.eci_pos_m.shape == (10, len(tanager_omms) + len(station_omms), 3)
    assert np.all(np.isfinite(res.eci_pos_m))
    assert np.all((res.alt_km > 300.0) & (res.alt_km < 800.0))
    assert np.all((res.sun_fraction >= 0.0) & (res.sun_fraction <= 1.0))


def test_dawn_dusk_sso_vs_inclined_eclipse() -> None:
    # Near June solstice, sun RA ~ 90 deg; dawn-dusk terminator plane has RAAN ~ 0 deg or 180 deg.
    epoch = datetime(2026, 6, 21, 0, 0, 0, tzinfo=timezone.utc)
    times = [epoch + timedelta(minutes=2 * i) for i in range(50)]

    sso_shell = OrbitShellSpec(
        name="SSO-DD",
        altitude_km=600.0,
        inclination_deg=97.8,
        raan_deg=0.0,
        num_planes=1,
        sats_per_plane=1,
    )
    inc_shell = OrbitShellSpec(
        name="INC-53",
        altitude_km=550.0,
        inclination_deg=53.0,
        raan_deg=90.0,
        num_planes=1,
        sats_per_plane=1,
    )
    sat = _sample_sat()
    res_sso = propagate_constellation(
        synthesize_walker_omm(sso_shell, epoch),
        times,
        DEFAULT_OGS_STATIONS[:1],
        sat,
    )
    res_inc = propagate_constellation(
        synthesize_walker_omm(inc_shell, epoch),
        times,
        DEFAULT_OGS_STATIONS[:1],
        sat,
    )
    assert float(np.mean(res_sso.sun_fraction)) > 0.95
    assert float(np.mean(res_inc.sun_fraction)) < float(np.mean(res_sso.sun_fraction))


def test_isl_line_of_sight_occlusion() -> None:
    r_orb = 6_928_137.0
    pos = np.array(
        [
            [r_orb, 0.0, 0.0],
            [0.0, r_orb, 0.0],
            [-r_orb, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    # 0<->1 and 1<->2 have tangent radius r_orb / sqrt(2) ~ 4899 km < R_E + 80 km -> occluded!
    # Wait: test an unoccluded close pair vs occluded opposite pair.
    theta = np.radians(20.0)
    pos2 = np.array(
        [
            [r_orb, 0.0, 0.0],
            [r_orb * np.cos(theta), r_orb * np.sin(theta), 0.0],
            [-r_orb, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    edges = compute_isl_edges(pos2, min_tangent_radius_m=MIN_ISL_RADIUS_M)
    assert (0, 1) in edges
    assert (0, 2) not in edges


def test_storm_drag_scaling() -> None:
    epoch = datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc)
    times = [epoch + timedelta(seconds=60 * i) for i in range(5)]
    shell = OrbitShellSpec(
        name="DRAG-TEST",
        altitude_km=420.0,
        inclination_deg=53.0,
        raan_deg=0.0,
        num_planes=1,
        sats_per_plane=1,
    )
    omms = synthesize_walker_omm(shell, epoch)
    sat = _sample_sat()
    gs = [
        GroundStationSpec(
            id="gs0",
            name="GS0",
            lat_deg=0.0,
            lon_deg=0.0,
            alt_m=0.0,
        )
    ]
    quiet = propagate_constellation(
        omms, times, gs, sat, kp_series=[1.0] * 5, f107_series=[100.0] * 5, force_storm_scaling=True
    )
    storm = propagate_constellation(
        omms, times, gs, sat, kp_series=[9.0] * 5, f107_series=[240.0] * 5, force_storm_scaling=True
    )
    ratio = float(np.mean(storm.drag_accel_m_s2) / np.mean(quiet.drag_accel_m_s2))
    assert ratio > 5.0
