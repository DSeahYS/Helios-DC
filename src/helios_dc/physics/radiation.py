from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

import aep8
import astropy.units as u
import numpy as np
from astropy.coordinates import EarthLocation
from astropy.time import Time

from helios_dc.models import SatelliteNodeSpec

# Effective count of vulnerable SRAM/control devices per compute node for node-level SEU rate.
EFFECTIVE_VULNERABLE_DEVICES_PER_NODE = 1.0e4
GCR_BACKGROUND_FLUX_CM2_S = 4.0
DEFAULT_CHECKPOINT_DUMP_S = 1.5
DEFAULT_RECOVERY_S = 2.0

_PROTON_MODEL = None
_ELECTRON_MODEL = None


def _get_aep8_models():
    global _PROTON_MODEL, _ELECTRON_MODEL
    if _PROTON_MODEL is None:
        _PROTON_MODEL = aep8.model(particle="p", solar="max")
    if _ELECTRON_MODEL is None:
        _ELECTRON_MODEL = aep8.model(particle="e", solar="max")
    return _PROTON_MODEL, _ELECTRON_MODEL


def proton_shielding_transmittance(shielding_mm_al: float) -> float:
    """Exponential attenuation factor for >10 MeV protons through aluminum shielding."""
    return math.exp(-max(0.0, float(shielding_mm_al)) / 6.5)


def electron_shielding_transmittance(shielding_mm_al: float) -> float:
    """Range + bremsstrahlung attenuation factor for >1 MeV electrons through aluminum."""
    d_mm = max(0.0, float(shielding_mm_al))
    return 0.98 * math.exp(-d_mm / 1.5) + 0.02 * math.exp(-d_mm / 15.0)


def young_daly_optimal_checkpoint_s(
    seu_rate_per_s: float,
    dump_overhead_s: float = DEFAULT_CHECKPOINT_DUMP_S,
) -> float:
    """Young-Daly optimal checkpoint interval ``sqrt(2 * delta / lambda)`` in seconds."""
    if seu_rate_per_s <= 0.0:
        return 3600.0
    return math.sqrt(2.0 * max(1e-6, dump_overhead_s) / seu_rate_per_s)


def young_daly_goodput(
    seu_rate_per_s: np.ndarray | float,
    checkpoint_seconds: float,
    dump_overhead_s: float = DEFAULT_CHECKPOINT_DUMP_S,
    recovery_s: float = DEFAULT_RECOVERY_S,
) -> np.ndarray | float:
    """Compute Young-Daly compute goodput efficiency ``U_eff in [0, 1]``."""
    tau_c = max(1e-3, float(checkpoint_seconds))
    delta = min(float(dump_overhead_s), 0.9 * tau_c)
    raw = (1.0 - delta / tau_c) / (1.0 + np.maximum(seu_rate_per_s, 0.0) * (0.5 * tau_c + recovery_s))
    return np.clip(raw, 0.0, 1.0)


@dataclass
class RadiationResult:
    proton_flux_cm2_s: np.ndarray
    electron_flux_cm2_s: np.ndarray
    is_saa: np.ndarray
    seu_rate_per_s: np.ndarray
    goodput_u_eff: np.ndarray


def evaluate_radiation_constellation(
    lat_deg: np.ndarray,
    lon_deg: np.ndarray,
    alt_km: np.ndarray,
    timestamps_utc: Sequence[datetime],
    satellite: SatelliteNodeSpec,
    sep_pfu_series: Sequence[float] | None = None,
) -> RadiationResult:
    """Evaluate vectorized AE-8/AP-8 trapped flux, polar SEP injection, SAA mask, SEU rate, and goodput."""
    n_t, n_sat = lat_deg.shape
    if len(timestamps_utc) != n_t:
        raise ValueError("timestamps_utc length must match lat_deg first axis")

    flat_lat = lat_deg.ravel()
    flat_lon = lon_deg.ravel()
    flat_alt = np.clip(alt_km.ravel(), 100.0, 20000.0)

    loc = EarthLocation.from_geodetic(
        lon=flat_lon * u.deg,
        lat=flat_lat * u.deg,
        height=flat_alt * u.km,
    )
    repeated_times = [ts for ts in timestamps_utc for _ in range(n_sat)]
    astropy_times = Time(repeated_times, scale="utc")

    p_model, e_model = _get_aep8_models()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        raw_p = p_model.integral_flux(loc, astropy_times, 10.0 * u.MeV).to_value(u.cm**-2 * u.s**-1)
        raw_e = e_model.integral_flux(loc, astropy_times, 1.0 * u.MeV).to_value(u.cm**-2 * u.s**-1)

    raw_p = np.maximum(np.nan_to_num(raw_p, nan=0.0, posinf=0.0, neginf=0.0), 0.0).reshape(n_t, n_sat)
    raw_e = np.maximum(np.nan_to_num(raw_e, nan=0.0, posinf=0.0, neginf=0.0), 0.0).reshape(n_t, n_sat)

    t_p = proton_shielding_transmittance(satellite.shielding_mm_al)
    t_e = electron_shielding_transmittance(satellite.shielding_mm_al)

    if sep_pfu_series is not None:
        sep_arr = np.asarray(sep_pfu_series, dtype=np.float64).reshape(n_t, 1)
    else:
        sep_arr = np.zeros((n_t, 1), dtype=np.float64)

    polar_mask = np.abs(lat_deg) > 50.0
    sep_flux_cm2_s = 2.0 * math.pi * np.maximum(sep_arr, 0.0) * polar_mask

    eff_proton_flux = (raw_p + sep_flux_cm2_s) * t_p
    eff_electron_flux = raw_e * t_e

    is_saa = (
        (lat_deg >= -55.0)
        & (lat_deg <= 10.0)
        & (lon_deg >= -100.0)
        & (lon_deg <= 35.0)
        & (raw_p > 10.0)
    )

    seu_rate_per_s = (
        satellite.seu_cross_section_cm2
        * EFFECTIVE_VULNERABLE_DEVICES_PER_NODE
        * (eff_proton_flux + 0.05 * eff_electron_flux + GCR_BACKGROUND_FLUX_CM2_S)
    )
    goodput_u_eff = np.asarray(
        young_daly_goodput(seu_rate_per_s, satellite.checkpoint_seconds),
        dtype=np.float64,
    )

    return RadiationResult(
        proton_flux_cm2_s=eff_proton_flux,
        electron_flux_cm2_s=eff_electron_flux,
        is_saa=is_saa,
        seu_rate_per_s=seu_rate_per_s,
        goodput_u_eff=goodput_u_eff,
    )
