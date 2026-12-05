from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from helios_dc.models import GroundStationSpec, SatelliteNodeSpec, WeatherPoint

SPEED_OF_LIGHT_M_S = 299_792_458.0
LN10_OVER_10 = 4.342944819032518
OPTICAL_RX_SENSITIVITY_DBM = -32.0
OPTICAL_SYSTEM_LOSS_DB = 16.0
OPTICAL_MAX_RATE_GBPS = 100.0
RF_RX_GAIN_DBI = 48.0
RF_RX_SENSITIVITY_DBM = -79.0
RF_MAX_RATE_GBPS = 2.4

# ITU-R P.838-3 circular-polarization rain attenuation coefficients (freq_GHz, k, alpha).
_P838_TABLE: tuple[tuple[float, float, float], ...] = (
    (8.0, 0.0043, 1.320),
    (12.0, 0.0215, 1.190),
    (18.0, 0.0730, 1.075),
    (26.5, 0.1450, 1.020),
    (32.0, 0.2350, 0.960),
    (40.0, 0.3700, 0.900),
)


def _interp_p838_coeffs(freq_ghz: float) -> tuple[float, float]:
    if freq_ghz <= _P838_TABLE[0][0]:
        return _P838_TABLE[0][1], _P838_TABLE[0][2]
    if freq_ghz >= _P838_TABLE[-1][0]:
        return _P838_TABLE[-1][1], _P838_TABLE[-1][2]
    for (f0, k0, a0), (f1, k1, a1) in zip(_P838_TABLE[:-1], _P838_TABLE[1:]):
        if f0 <= freq_ghz <= f1:
            frac = (freq_ghz - f0) / (f1 - f0)
            return k0 + frac * (k1 - k0), a0 + frac * (a1 - a0)
    return 0.1450, 1.020


def _itu_p1622_mie_optical_depth(alt_m: float) -> float:
    """ITU-R P.1622-1 cubic-polynomial zenith Mie aerosol optical depth at 1550 nm."""
    h_km = max(0.0, min(5.0, float(alt_m) / 1000.0))
    tau = 0.125 - 0.055 * h_km + 0.0095 * (h_km**2) - 0.00058 * (h_km**3)
    return max(0.01, tau)


def _kim_kruse_exponent(vis_km: float) -> float:
    if vis_km > 50.0:
        return 1.6
    if vis_km > 6.0:
        return 1.3
    if vis_km > 1.0:
        return 0.16 * vis_km + 0.34
    if vis_km > 0.5:
        return vis_km - 0.5
    return 0.0


def compute_optical_link(
    satellite: SatelliteNodeSpec,
    station: GroundStationSpec,
    weather: WeatherPoint,
    elev_deg: float,
    range_m: float,
    wavelength_nm: float = 1550.0,
) -> tuple[float, float]:
    """Compute 1550 nm FSO ``(margin_db, rate_gbps)`` handling ``visibility_m=None`` safely."""
    if not station.has_optical or elev_deg < station.min_elev_opt_deg or range_m <= 0.0:
        return -100.0, 0.0

    lam_m = wavelength_nm * 1.0e-9
    sin_el = max(math.sin(math.radians(elev_deg)), 0.08)

    fspl_db = 20.0 * math.log10((4.0 * math.pi * range_m) / lam_m)
    g_tx_dbi = 10.0 * math.log10(0.70 * ((math.pi * satellite.optical_aperture_m / lam_m) ** 2))
    g_rx_dbi = 10.0 * math.log10(0.65 * ((math.pi * station.optical_rx_aperture_m / lam_m) ** 2))
    scint_loss_db = 1.5 / math.sqrt(sin_el)

    tau_mie = _itu_p1622_mie_optical_depth(station.alt_m)
    loss_mie_db = LN10_OVER_10 * tau_mie / sin_el

    tau_cloud = (
        0.4 * (weather.cloud_high_pct / 100.0)
        + 2.5 * (weather.cloud_mid_pct / 100.0)
        + 8.0 * (weather.cloud_low_pct / 100.0)
    )
    if weather.relative_humidity_pct > 80.0:
        tau_cloud += 0.015 * (weather.relative_humidity_pct - 80.0)
    loss_cloud_db = LN10_OVER_10 * tau_cloud / sin_el

    rain_rate = max(0.0, float(weather.precipitation_mm_h))
    if rain_rate > 0.0:
        gamma_rain_db_km = 1.076 * (rain_rate**0.67)
        rain_path_km = min(range_m / 1000.0, 3.0 / sin_el)
        loss_rain_db = gamma_rain_db_km * rain_path_km
    else:
        loss_rain_db = 0.0

    loss_vis_db = 0.0
    if weather.visibility_m is not None:
        vis_km = max(float(weather.visibility_m) / 1000.0, 0.05)
        q_exp = _kim_kruse_exponent(vis_km)
        beta_vis_per_km = (3.912 / vis_km) * ((wavelength_nm / 550.0) ** (-q_exp))
        loss_vis_db = LN10_OVER_10 * beta_vis_per_km * (1.5 / sin_el)

    p_rx_dbm = (
        satellite.optical_tx_dbm
        + g_tx_dbi
        + g_rx_dbi
        - fspl_db
        - OPTICAL_SYSTEM_LOSS_DB
        - scint_loss_db
        - loss_mie_db
        - loss_cloud_db
        - loss_rain_db
        - loss_vis_db
    )
    margin_db = p_rx_dbm - OPTICAL_RX_SENSITIVITY_DBM
    if margin_db <= 0.0:
        return float(margin_db), 0.0
    rate_gbps = min(OPTICAL_MAX_RATE_GBPS, 1.0 * (2.0 ** (margin_db / 3.0)))
    return float(margin_db), float(rate_gbps)


def compute_rf_link(
    satellite: SatelliteNodeSpec,
    station: GroundStationSpec,
    weather: WeatherPoint,
    elev_deg: float,
    range_m: float,
) -> tuple[float, float]:
    """Compute Ka/X-band RF fallback ``(margin_db, rate_gbps)`` with ITU-R P.838 rain fade."""
    if elev_deg < station.min_elev_rf_deg or range_m <= 0.0:
        return -100.0, 0.0

    lam_rf_m = SPEED_OF_LIGHT_M_S / (satellite.rf_band_ghz * 1.0e9)
    sin_el = max(math.sin(math.radians(elev_deg)), 0.08)

    p_tx_dbm = 10.0 * math.log10(satellite.rf_tx_w * 1000.0)
    fspl_db = 20.0 * math.log10((4.0 * math.pi * range_m) / lam_rf_m)
    atm_gas_cloud_db = (1.2 + 0.8 * (weather.cloud_low_pct / 100.0)) / sin_el

    rain_rate = max(0.0, float(weather.precipitation_mm_h))
    if rain_rate > 0.0:
        k_coeff, alpha_exp = _interp_p838_coeffs(satellite.rf_band_ghz)
        gamma_r = k_coeff * (rain_rate**alpha_exp)
        l_slant_km = 3.5 / sin_el
        l_horiz_km = l_slant_km * math.cos(math.radians(elev_deg))
        r_red = 1.0 / (1.0 + 0.04 * l_horiz_km)
        loss_rain_db = gamma_r * l_slant_km * r_red
    else:
        loss_rain_db = 0.0

    p_rx_dbm = (
        p_tx_dbm
        + satellite.rf_antenna_gain_dbi
        + RF_RX_GAIN_DBI
        - fspl_db
        - 2.0
        - atm_gas_cloud_db
        - loss_rain_db
    )
    margin_db = p_rx_dbm - RF_RX_SENSITIVITY_DBM
    if margin_db <= 0.0:
        return float(margin_db), 0.0
    rate_gbps = min(RF_MAX_RATE_GBPS, 0.2 * (2.0 ** (margin_db / 6.0)))
    return float(margin_db), float(rate_gbps)


@dataclass
class LinkBufferResult:
    best_ogs_id: list[list[str | None]]
    best_link_mode: list[list[str]]
    optical_margin_db: np.ndarray
    rf_margin_db: np.ndarray
    downlink_gbps: np.ndarray
    nvme_buffer_tb: np.ndarray
    nvme_dropped_gb: np.ndarray
    total_downlinked_gb: float
    total_dropped_gb: float
    empirical_gamma_max_bits_per_j: float


def evaluate_links_and_buffers(
    satellite: SatelliteNodeSpec,
    stations: Sequence[GroundStationSpec],
    station_elev_deg: np.ndarray,
    station_range_m: np.ndarray,
    weather_by_station_t: Sequence[Sequence[WeatherPoint]],
    it_power_actual_kw: np.ndarray,
    dt_s: float,
    workload_gamma_bits_per_j: float = 1.0e-3,
    optical_wavelength_nm: float = 1550.0,
    initial_buffer_tb: float = 0.0,
) -> LinkBufferResult:
    """Run greedy single-beam-per-OGS scheduler and stateful NVMe queue dynamics."""
    n_t, n_sat, n_gs = station_elev_deg.shape
    best_ogs_id: list[list[str | None]] = []
    best_link_mode: list[list[str]] = []
    optical_margin_db = np.full((n_t, n_sat), -100.0, dtype=np.float64)
    rf_margin_db = np.full((n_t, n_sat), -100.0, dtype=np.float64)
    downlink_gbps = np.zeros((n_t, n_sat), dtype=np.float64)
    nvme_buffer_tb = np.zeros((n_t, n_sat), dtype=np.float64)
    nvme_dropped_gb = np.zeros((n_t, n_sat), dtype=np.float64)

    buf_tb = np.full(n_sat, float(max(0.0, min(satellite.nvme_capacity_tb, initial_buffer_tb))), dtype=np.float64)
    total_downlinked_gb = 0.0
    total_dropped_gb = 0.0
    total_capacity_bits = 0.0
    total_it_energy_j = 0.0

    for t_idx in range(n_t):
        candidates: list[tuple[int, float, float, float, int, int, str, float, float]] = []
        sat_best_opt = np.full(n_sat, -100.0, dtype=np.float64)
        sat_best_rf = np.full(n_sat, -100.0, dtype=np.float64)

        for s_idx in range(n_sat):
            for g_idx, station in enumerate(stations):
                elev = float(station_elev_deg[t_idx, s_idx, g_idx])
                rng = float(station_range_m[t_idx, s_idx, g_idx])
                weather = weather_by_station_t[g_idx][t_idx]

                opt_m, opt_r = compute_optical_link(
                    satellite, station, weather, elev, rng, wavelength_nm=optical_wavelength_nm
                )
                rf_m, rf_r = compute_rf_link(satellite, station, weather, elev, rng)

                if opt_m > sat_best_opt[s_idx]:
                    sat_best_opt[s_idx] = opt_m
                if rf_m > sat_best_rf[s_idx]:
                    sat_best_rf[s_idx] = rf_m

                if opt_r > 0.0:
                    candidates.append((1, opt_r, buf_tb[s_idx], opt_m, s_idx, g_idx, "optical", opt_m, rf_m))
                elif rf_r > 0.0:
                    candidates.append((0, rf_r, buf_tb[s_idx], rf_m, s_idx, g_idx, "rf", opt_m, rf_m))

        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)

        assigned_sats: set[int] = set()
        assigned_gs: set[int] = set()
        t_ogs_ids: list[str | None] = [None] * n_sat
        t_modes: list[str] = ["blackout"] * n_sat

        for _, rate, _, _, s_idx, g_idx, mode, opt_m, rf_m in candidates:
            if s_idx in assigned_sats or g_idx in assigned_gs:
                continue
            assigned_sats.add(s_idx)
            assigned_gs.add(g_idx)
            t_ogs_ids[s_idx] = stations[g_idx].id
            t_modes[s_idx] = mode
            downlink_gbps[t_idx, s_idx] = rate
            optical_margin_db[t_idx, s_idx] = opt_m
            rf_margin_db[t_idx, s_idx] = rf_m

        for s_idx in range(n_sat):
            if s_idx not in assigned_sats:
                optical_margin_db[t_idx, s_idx] = sat_best_opt[s_idx]
                rf_margin_db[t_idx, s_idx] = sat_best_rf[s_idx]

            p_it_w = float(it_power_actual_kw[t_idx, s_idx]) * 1000.0
            e_it_j = p_it_w * dt_s
            total_it_energy_j += e_it_j

            gen_gb = (workload_gamma_bits_per_j * e_it_j) / 8.0e9
            pre_tb = buf_tb[s_idx] + gen_gb / 1000.0

            cap_gb = (downlink_gbps[t_idx, s_idx] * dt_s) / 8.0
            total_capacity_bits += downlink_gbps[t_idx, s_idx] * 1.0e9 * dt_s
            down_tb = min(pre_tb, cap_gb / 1000.0)
            total_downlinked_gb += down_tb * 1000.0

            post_tb = pre_tb - down_tb
            if post_tb > satellite.nvme_capacity_tb:
                drop_gb = (post_tb - satellite.nvme_capacity_tb) * 1000.0
                buf_tb[s_idx] = satellite.nvme_capacity_tb
            else:
                drop_gb = 0.0
                buf_tb[s_idx] = post_tb

            total_dropped_gb += drop_gb
            nvme_buffer_tb[t_idx, s_idx] = buf_tb[s_idx]
            nvme_dropped_gb[t_idx, s_idx] = drop_gb

        best_ogs_id.append(t_ogs_ids)
        best_link_mode.append(t_modes)

    gamma_max = total_capacity_bits / total_it_energy_j if total_it_energy_j > 0.0 else 0.0
    return LinkBufferResult(
        best_ogs_id=best_ogs_id,
        best_link_mode=best_link_mode,
        optical_margin_db=optical_margin_db,
        rf_margin_db=rf_margin_db,
        downlink_gbps=downlink_gbps,
        nvme_buffer_tb=nvme_buffer_tb,
        nvme_dropped_gb=nvme_dropped_gb,
        total_downlinked_gb=float(total_downlinked_gb),
        total_dropped_gb=float(total_dropped_gb),
        empirical_gamma_max_bits_per_j=float(gamma_max),
    )
