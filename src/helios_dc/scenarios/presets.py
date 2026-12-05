from __future__ import annotations

from datetime import datetime, timezone

from helios_dc.cache import (
    DEFAULT_CRISIS_AOIS,
    DEFAULT_OGS_STATIONS,
    HeliosDataCache,
    _parse_iso_utc,
)
from helios_dc.models import (
    HeliosBaseModel,
    OrbitShellSpec,
    SatelliteNodeSpec,
    SimulationConfig,
)
from helios_dc.ops.planetary_triage import _select_real_triage_constellation


class PresetSpec(HeliosBaseModel):
    """Metadata descriptor for a Helios-DC real-data benchmark preset."""

    preset_id: str
    title: str
    description: str
    data_sources: list[str]
    default_duration_minutes: float
    default_step_seconds: float


PRESETS: dict[str, PresetSpec] = {
    "tanager-eonet-triage": PresetSpec(
        preset_id="tanager-eonet-triage",
        title="Planetary Emergency Edge Triage (Tanager + EONET)",
        description=(
            "Real CelesTrak Tanager/Resource/ISS OMM constellation propagated over active NASA "
            "EONET v3 disasters with Open-Meteo cloud-aware optical OGS & ISL relay."
        ),
        data_sources=["celestrak:tanager", "celestrak:resource", "celestrak:stations", "nasa:eonet", "open_meteo"],
        default_duration_minutes=90.0,
        default_step_seconds=60.0,
    ),
    "starlink-daylight-migration": PresetSpec(
        preset_id="starlink-daylight-migration",
        title="Daylight Compute Live-Migration (24-Plane Starlink Slice)",
        description=(
            "Real 24-satellite multi-plane CelesTrak Starlink OMM slice evaluating eclipse/SAA "
            "lookahead workload live-migration across >=80 km tangent optical ISLs."
        ),
        data_sources=["celestrak:starlink", "noaa:swpc", "open_meteo"],
        default_duration_minutes=90.0,
        default_step_seconds=60.0,
    ),
    "may2024-g5-superstorm": PresetSpec(
        preset_id="may2024-g5-superstorm",
        title="May 2024 G5 Superstorm Stress Replay (DONKI AR3664)",
        description=(
            "Historical May 10-14, 2024 G5 geomagnetic & SEP superstorm from NASA DONKI and "
            "Open-Meteo Archive over an epoch-aligned 450 km LEO compute shell."
        ),
        data_sources=["nasa:donki_gst", "nasa:donki_sep", "open_meteo:archive", "nasa:power"],
        default_duration_minutes=120.0,
        default_step_seconds=60.0,
    ),
    "grid-delay-mdao-trade": PresetSpec(
        preset_id="grid-delay-mdao-trade",
        title="Dawn-Dusk SSO Orbital DC vs 61-Month Grid Queue MDAO Trade",
        description=(
            "High-sunlight 650 km dawn-dusk SSO compute cluster benchmarked against LBNL "
            "61-month terrestrial interconnection queue delays and Sobol/NSGA-II trade studies."
        ),
        data_sources=["noaa:swpc", "open_meteo:forecast"],
        default_duration_minutes=90.0,
        default_step_seconds=60.0,
    ),
}


def build_simulation_config(
    preset_id: str,
    cache: HeliosDataCache | None = None,
) -> SimulationConfig:
    """Build a ready-to-run ``SimulationConfig`` populated from real ``HeliosDataCache`` feeds."""
    if preset_id not in PRESETS:
        raise ValueError(f"Unknown preset_id '{preset_id}'. Available: {sorted(PRESETS)}")

    owns_cache = cache is None
    active_cache = cache if cache is not None else HeliosDataCache()
    try:
        preset = PRESETS[preset_id]

        if preset_id == "tanager-eonet-triage":
            omms = _select_real_triage_constellation(active_cache)
            aois = active_cache.get_active_eonet_aois(limit=20) or DEFAULT_CRISIS_AOIS
            start_utc = max(_parse_iso_utc(str(r["EPOCH"])) for r in omms)
            return SimulationConfig(
                scenario_id=preset_id,
                start_utc=start_utc,
                duration_minutes=preset.default_duration_minutes,
                step_seconds=preset.default_step_seconds,
                shell=OrbitShellSpec(
                    name="TANAGER-EONET-REAL",
                    altitude_km=520.0,
                    inclination_deg=97.4,
                    raan_deg=70.0,
                    num_planes=1,
                    sats_per_plane=len(omms),
                ),
                satellite=SatelliteNodeSpec(
                    mass_kg=450.0,
                    drag_area_m2=6.0,
                    it_power_kw=5.0,
                    bus_power_kw=0.6,
                    solar_area_m2=28.0,
                    radiator_area_m2=10.0,
                    battery_capacity_kwh=12.0,
                ),
                stations=DEFAULT_OGS_STATIONS,
                aois=aois,
                workload_gamma_bits_per_j=5.0e-4,
                omm_records=omms,
            )

        if preset_id == "starlink-daylight-migration":
            omms = active_cache.get_omm_records("starlink")
            start_utc = max(_parse_iso_utc(str(r["EPOCH"])) for r in omms)
            return SimulationConfig(
                scenario_id=preset_id,
                start_utc=start_utc,
                duration_minutes=preset.default_duration_minutes,
                step_seconds=preset.default_step_seconds,
                shell=OrbitShellSpec(
                    name="STARLINK-24P-REAL",
                    altitude_km=550.0,
                    inclination_deg=53.0,
                    raan_deg=0.0,
                    num_planes=24,
                    sats_per_plane=1,
                ),
                satellite=SatelliteNodeSpec(
                    mass_kg=450.0,
                    drag_area_m2=6.0,
                    it_power_kw=10.0,
                    bus_power_kw=1.0,
                    solar_area_m2=40.0,
                    radiator_area_m2=16.0,
                    battery_capacity_kwh=20.0,
                ),
                stations=DEFAULT_OGS_STATIONS,
                aois=DEFAULT_CRISIS_AOIS,
                workload_gamma_bits_per_j=1.0e-3,
                omm_records=omms,
            )

        if preset_id == "may2024-g5-superstorm":
            storm_pts = active_cache.get_may2024_storm_series()
            peak_pt = max(storm_pts, key=lambda pt: pt.kp) if storm_pts else None
            start_utc = (
                peak_pt.timestamp_utc
                if peak_pt is not None
                else datetime(2024, 5, 11, 0, 0, tzinfo=timezone.utc)
            )
            return SimulationConfig(
                scenario_id=preset_id,
                start_utc=start_utc,
                duration_minutes=preset.default_duration_minutes,
                step_seconds=preset.default_step_seconds,
                shell=OrbitShellSpec(
                    name="LEO-450-G5",
                    altitude_km=450.0,
                    inclination_deg=53.0,
                    raan_deg=15.0,
                    num_planes=2,
                    sats_per_plane=3,
                ),
                satellite=SatelliteNodeSpec(
                    mass_kg=450.0,
                    drag_area_m2=6.0,
                    it_power_kw=10.0,
                    bus_power_kw=1.0,
                    solar_area_m2=40.0,
                    radiator_area_m2=16.0,
                    battery_capacity_kwh=20.0,
                    shielding_mm_al=4.0,
                    seu_cross_section_cm2=1.0e-9,
                ),
                stations=DEFAULT_OGS_STATIONS,
                aois=DEFAULT_CRISIS_AOIS,
                workload_gamma_bits_per_j=1.0e-3,
            )

        sw_latest = active_cache.get_space_weather_series()
        start_utc = (
            sw_latest[-1].timestamp_utc
            if sw_latest
            else datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
        )
        return SimulationConfig(
            scenario_id=preset_id,
            start_utc=start_utc,
            duration_minutes=preset.default_duration_minutes,
            step_seconds=preset.default_step_seconds,
            shell=OrbitShellSpec(
                name="DAWN-DUSK-SSO-650",
                altitude_km=650.0,
                inclination_deg=97.98,
                raan_deg=76.0,
                num_planes=2,
                sats_per_plane=4,
            ),
            satellite=SatelliteNodeSpec(
                mass_kg=620.0,
                drag_area_m2=8.5,
                it_power_kw=15.0,
                bus_power_kw=1.4,
                solar_area_m2=62.0,
                radiator_area_m2=28.0,
                battery_capacity_kwh=18.0,
                shielding_mm_al=6.0,
                seu_cross_section_cm2=5.0e-10,
            ),
            stations=DEFAULT_OGS_STATIONS,
            aois=DEFAULT_CRISIS_AOIS,
            workload_gamma_bits_per_j=1.0e-3,
        )
    finally:
        if owns_cache:
            active_cache.close()
