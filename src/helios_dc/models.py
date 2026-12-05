from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import pint
from pydantic import BaseModel, ConfigDict, Field, field_validator

UNIT_REGISTRY: pint.UnitRegistry = pint.UnitRegistry()


def validate_quantity(value: float, unit_str: str, target_unit: str) -> float:
    """Convert a scalar physical value from ``unit_str`` to ``target_unit`` via Pint."""
    if not math.isfinite(value):
        raise ValueError(f"Quantity value must be finite, got {value}")
    quantity = UNIT_REGISTRY.Quantity(float(value), unit_str)
    converted = quantity.to(target_unit)
    magnitude = float(converted.magnitude)
    if not math.isfinite(magnitude):
        raise ValueError(f"Converted quantity is not finite: {magnitude}")
    return magnitude


def _require_utc_datetime(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("UTC tzinfo required for all timestamps")
    return dt.astimezone(timezone.utc)


class HeliosBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrbitShellSpec(HeliosBaseModel):
    """Orbital Walker-like shell specification."""

    name: str
    altitude_km: float = Field(gt=80.0, lt=50000.0)
    inclination_deg: float = Field(ge=0.0, le=180.0)
    raan_deg: float = Field(ge=0.0, lt=360.0)
    num_planes: int = Field(ge=1)
    sats_per_plane: int = Field(ge=1)
    eccentricity: float = Field(default=0.0002, ge=0.0, lt=0.95)
    arg_perigee_deg: float = Field(default=0.0, ge=0.0, lt=360.0)


class SatelliteNodeSpec(HeliosBaseModel):
    """Spacecraft bus, compute payload, thermal, radiation, and comms parameters."""

    mass_kg: float = Field(gt=0.0)
    drag_area_m2: float = Field(gt=0.0)
    cd: float = Field(default=2.2, gt=0.0)
    it_power_kw: float = Field(ge=0.0)
    bus_power_kw: float = Field(ge=0.0)
    solar_area_m2: float = Field(ge=0.0)
    solar_eff: float = Field(default=0.30, gt=0.0, le=1.0)
    radiator_area_m2: float = Field(gt=0.0)
    radiator_alpha: float = Field(default=0.18, ge=0.0, le=1.0)
    radiator_epsilon: float = Field(default=0.88, gt=0.0, le=1.0)
    max_junction_temp_k: float = Field(default=358.0, gt=200.0)
    loop_delta_t_k: float = Field(default=15.0, ge=0.0)
    thermal_capacitance_j_per_k: float = Field(default=2.5e5, gt=0.0)
    battery_capacity_kwh: float = Field(gt=0.0)
    battery_max_dod: float = Field(default=0.35, gt=0.0, le=1.0)
    shielding_mm_al: float = Field(default=4.0, ge=0.0)
    seu_cross_section_cm2: float = Field(default=1e-9, ge=0.0)
    checkpoint_seconds: float = Field(default=30.0, gt=0.0)
    nvme_capacity_tb: float = Field(default=8.0, gt=0.0)
    optical_tx_dbm: float = Field(default=40.0)
    optical_aperture_m: float = Field(default=0.15, gt=0.0)
    isl_rate_gbps: float = Field(default=2.5, ge=0.0)
    rf_band_ghz: float = Field(default=26.5, gt=0.0)
    rf_tx_w: float = Field(default=40.0, gt=0.0)
    rf_antenna_gain_dbi: float = Field(default=34.0)


class GroundStationSpec(HeliosBaseModel):
    """Optical and/or RF ground station specification."""

    id: str
    name: str
    lat_deg: float = Field(ge=-90.0, le=90.0)
    lon_deg: float = Field(ge=-180.0, le=180.0)
    alt_m: float = Field(ge=-500.0, le=9000.0)
    has_optical: bool = True
    optical_rx_aperture_m: float = Field(default=0.8, gt=0.0)
    min_elev_opt_deg: float = Field(default=20.0, ge=0.0, le=90.0)
    min_elev_rf_deg: float = Field(default=10.0, ge=0.0, le=90.0)


class CrisisAOISpec(HeliosBaseModel):
    """Planetary emergency or climate monitoring Area of Interest."""

    id: str
    name: str
    category: str
    lat_deg: float = Field(ge=-90.0, le=90.0)
    lon_deg: float = Field(ge=-180.0, le=180.0)
    radius_km: float = Field(gt=0.0)
    raw_frame_gb: float = Field(gt=0.0)
    triaged_alert_kb: float = Field(gt=0.0)
    requires_clear_sky_optical_eo: bool = True
    event_date_utc: datetime | None = None
    source_url: str | None = None

    @field_validator("event_date_utc")
    @classmethod
    def _validate_event_date(cls, v: datetime | None) -> datetime | None:
        return _require_utc_datetime(v) if v is not None else None


class WeatherPoint(HeliosBaseModel):
    """Hourly atmospheric weather sample for a ground station."""

    timestamp_utc: datetime
    cloud_cover_pct: float = Field(ge=0.0, le=100.0)
    cloud_low_pct: float = Field(ge=0.0, le=100.0)
    cloud_mid_pct: float = Field(ge=0.0, le=100.0)
    cloud_high_pct: float = Field(ge=0.0, le=100.0)
    precipitation_mm_h: float = Field(ge=0.0)
    relative_humidity_pct: float = Field(ge=0.0, le=100.0)
    visibility_m: float | None = Field(default=None, ge=0.0)

    @field_validator("timestamp_utc")
    @classmethod
    def _validate_utc(cls, v: datetime) -> datetime:
        return _require_utc_datetime(v)


class SpaceWeatherPoint(HeliosBaseModel):
    """Geomagnetic and solar space-weather state at a UTC timestamp."""

    timestamp_utc: datetime
    kp: float = Field(ge=0.0, le=9.5)
    f107: float = Field(gt=0.0)
    sep_pfu: float = Field(default=0.0, ge=0.0)

    @field_validator("timestamp_utc")
    @classmethod
    def _validate_utc(cls, v: datetime) -> datetime:
        return _require_utc_datetime(v)


class StormOverride(HeliosBaseModel):
    """Deterministic space-weather override for stress scenarios."""

    kp: float = Field(ge=0.0, le=9.5)
    f107: float = Field(gt=0.0)
    sep_pfu: float = Field(default=0.0, ge=0.0)


class SimulationConfig(HeliosBaseModel):
    """Complete configuration for a coupled Helios-DC simulation."""

    scenario_id: str
    start_utc: datetime
    duration_minutes: float = Field(gt=0.0)
    step_seconds: float = Field(gt=0.0)
    shell: OrbitShellSpec
    satellite: SatelliteNodeSpec
    stations: list[GroundStationSpec]
    aois: list[CrisisAOISpec]
    workload_gamma_bits_per_j: float = Field(default=1e-3, ge=0.0)
    optical_wavelength_nm: float = Field(default=1550.0, gt=0.0)
    storm_override: StormOverride | None = None
    omm_records: list[dict[str, Any]] | None = None

    @field_validator("start_utc")
    @classmethod
    def _validate_start_utc(cls, v: datetime) -> datetime:
        return _require_utc_datetime(v)


class TimestepTelemetry(HeliosBaseModel):
    """Per-timestep coupled telemetry across all satellites in the constellation."""

    t_idx: int
    timestamp_utc: datetime
    sat_names: list[str]
    eci_pos_m: list[list[float]]
    itrf_pos_m: list[list[float]]
    lat_deg: list[float]
    lon_deg: list[float]
    alt_km: list[float]
    sun_fraction: list[float]
    is_saa: list[bool]
    drag_accel_m_s2: list[float]
    radiator_temp_k: list[float]
    thermal_throttled: list[bool]
    it_power_actual_kw: list[float]
    solar_power_kw: list[float]
    battery_soc: list[float]
    proton_flux_cm2_s: list[float]
    electron_flux_cm2_s: list[float]
    seu_rate_per_s: list[float]
    goodput_u_eff: list[float]
    best_ogs_id: list[str | None]
    best_link_mode: list[str]
    optical_margin_db: list[float]
    rf_margin_db: list[float]
    downlink_gbps: list[float]
    nvme_buffer_tb: list[float]
    nvme_dropped_gb: list[float]
    isl_edges: list[tuple[int, int]]

    @field_validator("timestamp_utc")
    @classmethod
    def _validate_ts(cls, v: datetime) -> datetime:
        return _require_utc_datetime(v)


class SimulationSummary(HeliosBaseModel):
    """Aggregate KPI summary across an entire coupled simulation."""

    scenario_id: str
    duration_minutes: float
    mean_sun_fraction: float
    mean_goodput_u_eff: float
    mean_radiator_temp_k: float
    min_battery_soc: float
    total_drag_dv_m_s: float
    annualized_drag_dv_m_s_yr: float
    peak_nvme_tb: float
    total_dropped_gb: float
    total_downlinked_gb: float
    empirical_gamma_max_bits_per_j: float
    optical_availability_pct: float
    rf_fallback_pct: float
    blackout_pct: float
    mean_downlink_gbps: float


class ProvenanceBundle(HeliosBaseModel):
    """Deterministic provenance record for simulation reproducibility."""

    schema_version: str = "1.0.0"
    generated_utc: datetime
    config_sha256: str
    seed_manifest: dict[str, str]
    api_sources: dict[str, dict[str, Any]] = Field(default_factory=dict)
    model_versions: dict[str, str]
    summary: SimulationSummary

    @field_validator("generated_utc")
    @classmethod
    def _validate_gen_utc(cls, v: datetime) -> datetime:
        return _require_utc_datetime(v)
