from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence

import numpy as np
import satkit

from helios_dc.models import GroundStationSpec, OrbitShellSpec, SatelliteNodeSpec

MIN_ISL_ALTITUDE_M = 80_000.0
MIN_ISL_RADIUS_M = satkit.consts.earth_radius + MIN_ISL_ALTITUDE_M


def require_utc(dt: datetime) -> datetime:
    """Enforce explicit timezone awareness and normalize to UTC."""
    if dt.tzinfo is None:
        raise ValueError("UTC tzinfo required")
    return dt.astimezone(timezone.utc)


def to_satkit_time(dt: datetime) -> satkit.time:
    """Convert a tz-aware UTC datetime into ``satkit.time`` avoiding local-tz pitfalls."""
    dt_utc = require_utc(dt)
    sec = dt_utc.second + dt_utc.microsecond / 1_000_000.0
    return satkit.time(
        dt_utc.year,
        dt_utc.month,
        dt_utc.day,
        dt_utc.hour,
        dt_utc.minute,
        sec,
    )


def synthesize_walker_omm(
    shell: OrbitShellSpec,
    epoch_utc: datetime,
    bstar: float = 1.0e-5,
) -> list[dict[str, Any]]:
    """Synthesize CCSDS 502.0-B-3 OMM records for a Walker-Delta constellation shell."""
    dt_utc = require_utc(epoch_utc)
    epoch_str = dt_utc.strftime("%Y-%m-%dT%H:%M:%S.%f")

    semi_major_m = satkit.consts.earth_radius + shell.altitude_km * 1000.0
    n_rad_s = math.sqrt(satkit.consts.mu_earth / (semi_major_m**3))
    mean_motion_rev_day = n_rad_s * 86400.0 / (2.0 * math.pi)

    total_planes = shell.num_planes
    sats_per_plane = shell.sats_per_plane
    records: list[dict[str, Any]] = []
    sat_idx = 0
    for plane_idx in range(total_planes):
        raan_deg = (shell.raan_deg + plane_idx * (360.0 / total_planes)) % 360.0
        for slot_idx in range(sats_per_plane):
            # Walker F=1 phasing distributes intra-plane anomaly across adjacent planes.
            mean_anom_deg = (
                slot_idx * (360.0 / sats_per_plane)
                + plane_idx * (360.0 / (total_planes * sats_per_plane))
            ) % 360.0
            sat_idx += 1
            records.append(
                {
                    "OBJECT_NAME": f"{shell.name}-P{plane_idx + 1:02d}-S{slot_idx + 1:02d}",
                    "OBJECT_ID": f"2026-{sat_idx:03d}A",
                    "EPOCH": epoch_str,
                    "MEAN_MOTION": mean_motion_rev_day,
                    "ECCENTRICITY": shell.eccentricity,
                    "INCLINATION": shell.inclination_deg,
                    "RA_OF_ASC_NODE": raan_deg,
                    "ARG_OF_PERICENTER": shell.arg_perigee_deg,
                    "MEAN_ANOMALY": mean_anom_deg,
                    "EPHEMERIS_TYPE": 0,
                    "CLASSIFICATION_TYPE": "U",
                    "NORAD_CAT_ID": 90000 + sat_idx,
                    "ELEMENT_SET_NO": 999,
                    "REV_AT_EPOCH": 0,
                    "BSTAR": bstar,
                    "MEAN_MOTION_DOT": 0.0,
                    "MEAN_MOTION_DDOT": 0.0,
                }
            )
    return records


def compute_storm_density_scale(kp: float, f107: float) -> float:
    """Thermospheric density multiplier relative to quiet NRLMSISE baseline (F10.7=150, Kp=1)."""
    f107_clamped = max(60.0, min(400.0, float(f107)))
    kp_clamped = max(0.0, min(9.5, float(kp)))
    f107_scale = math.exp(0.005 * (f107_clamped - 150.0))
    kp_scale = 1.0 + 0.12 * (max(0.0, kp_clamped - 1.0) ** 1.9)
    return f107_scale * kp_scale


def compute_isl_edges(
    eci_positions_m: np.ndarray,
    min_tangent_radius_m: float = MIN_ISL_RADIUS_M,
) -> list[tuple[int, int]]:
    """Return pairwise ISL edges whose chord maintains >= 80 km atmospheric tangent clearance."""
    n_sat = eci_positions_m.shape[0]
    if n_sat < 2:
        return []
    edges: list[tuple[int, int]] = []
    for i in range(n_sat - 1):
        ri = eci_positions_m[i]
        rj = eci_positions_m[i + 1 :]
        diff = rj - ri
        denom = np.einsum("ij,ij->i", diff, diff)
        safe_denom = np.where(denom > 0.0, denom, 1.0)
        u = np.clip(-np.einsum("j,ij->i", ri, diff) / safe_denom, 0.0, 1.0)
        closest = ri + u[:, None] * diff
        r_min = np.linalg.norm(closest, axis=1)
        valid_mask = (denom > 0.0) & (r_min >= min_tangent_radius_m)
        for offset in np.flatnonzero(valid_mask):
            edges.append((i, i + 1 + int(offset)))
    return edges


@dataclass
class OrbitPropagationResult:
    sat_names: list[str]
    eci_pos_m: np.ndarray
    eci_vel_m_s: np.ndarray
    itrf_pos_m: np.ndarray
    itrf_vel_m_s: np.ndarray
    lat_deg: np.ndarray
    lon_deg: np.ndarray
    alt_km: np.ndarray
    sun_fraction: np.ndarray
    drag_accel_m_s2: np.ndarray
    station_elev_deg: np.ndarray
    station_az_deg: np.ndarray
    station_range_m: np.ndarray
    isl_edges: list[list[tuple[int, int]]]


def propagate_constellation(
    omm_records: Sequence[dict[str, Any]],
    timestamps_utc: Sequence[datetime],
    stations: Sequence[GroundStationSpec],
    satellite: SatelliteNodeSpec,
    kp_series: Sequence[float] | None = None,
    f107_series: Sequence[float] | None = None,
    force_storm_scaling: bool = False,
) -> OrbitPropagationResult:
    """Propagate OMM states with ``satkit.sgp4`` and compute eclipse, ENU, ISL, and drag."""
    if not omm_records:
        raise ValueError("omm_records must be non-empty")
    if not timestamps_utc:
        raise ValueError("timestamps_utc must be non-empty")

    sk_times = [to_satkit_time(ts) for ts in timestamps_utc]
    tles = [satkit.TLE.from_omm(rec) for rec in omm_records]
    sat_names = [str(rec.get("OBJECT_NAME", tle.name or f"SAT-{idx}")) for idx, (rec, tle) in enumerate(zip(omm_records, tles))]

    n_t = len(sk_times)
    n_sat = len(tles)
    n_gs = len(stations)

    pos_teme, vel_teme, err = satkit.sgp4(tles, sk_times, errflag=True)
    if np.any(err != 0):
        bad = np.argwhere(err != 0)
        raise RuntimeError(f"SGP4 propagation failed at indices {bad[:5].tolist()}")

    # Normalize shape to (n_sat, n_t, 3) then transpose to (n_t, n_sat, 3).
    pos_teme = np.asarray(pos_teme, dtype=np.float64).reshape(n_sat, n_t, 3).transpose(1, 0, 2)
    vel_teme = np.asarray(vel_teme, dtype=np.float64).reshape(n_sat, n_t, 3).transpose(1, 0, 2)

    q_gcrf_raw = satkit.frametransform.qteme2gcrf(sk_times)
    q_itrf_raw = satkit.frametransform.qteme2itrf(sk_times)
    q_gcrf = q_gcrf_raw if isinstance(q_gcrf_raw, list) else [q_gcrf_raw]
    q_itrf = q_itrf_raw if isinstance(q_itrf_raw, list) else [q_itrf_raw]

    sun_pos = np.asarray(satkit.sun.pos_gcrf(sk_times), dtype=np.float64).reshape(n_t, 3)
    station_coords = [
        satkit.itrfcoord(latitude_deg=st.lat_deg, longitude_deg=st.lon_deg, altitude=st.alt_m)
        for st in stations
    ]

    eci_pos_m = np.empty((n_t, n_sat, 3), dtype=np.float64)
    eci_vel_m_s = np.empty((n_t, n_sat, 3), dtype=np.float64)
    itrf_pos_m = np.empty((n_t, n_sat, 3), dtype=np.float64)
    itrf_vel_m_s = np.empty((n_t, n_sat, 3), dtype=np.float64)
    lat_deg = np.empty((n_t, n_sat), dtype=np.float64)
    lon_deg = np.empty((n_t, n_sat), dtype=np.float64)
    alt_km = np.empty((n_t, n_sat), dtype=np.float64)
    sun_fraction = np.empty((n_t, n_sat), dtype=np.float64)
    drag_accel_m_s2 = np.empty((n_t, n_sat), dtype=np.float64)
    station_elev_deg = np.empty((n_t, n_sat, n_gs), dtype=np.float64)
    station_az_deg = np.empty((n_t, n_sat, n_gs), dtype=np.float64)
    station_range_m = np.empty((n_t, n_sat, n_gs), dtype=np.float64)
    isl_edges: list[list[tuple[int, int]]] = []

    omega_vec = np.array([0.0, 0.0, satkit.consts.omega_earth], dtype=np.float64)
    ballistic_factor = 0.5 * (satellite.cd * satellite.drag_area_m2) / satellite.mass_kg

    for t_idx in range(n_t):
        r_gcrf = q_gcrf[t_idx].to_rotation_matrix()
        r_itrf = q_itrf[t_idx].to_rotation_matrix()

        eci_pos_m[t_idx] = pos_teme[t_idx] @ r_gcrf.T
        eci_vel_m_s[t_idx] = vel_teme[t_idx] @ r_gcrf.T

        p_itrf_t = pos_teme[t_idx] @ r_itrf.T
        v_rot_t = vel_teme[t_idx] @ r_itrf.T - np.cross(omega_vec, p_itrf_t)
        itrf_pos_m[t_idx] = p_itrf_t
        itrf_vel_m_s[t_idx] = v_rot_t

        kp_val = float(kp_series[t_idx]) if kp_series is not None else 2.0
        f107_val = float(f107_series[t_idx]) if f107_series is not None else 150.0
        storm_scale = compute_storm_density_scale(kp_val, f107_val)

        sun_t = sun_pos[t_idx]
        sk_t = sk_times[t_idx]

        for s_idx in range(n_sat):
            coord = satkit.itrfcoord(p_itrf_t[s_idx])
            lat_deg[t_idx, s_idx] = coord.latitude_deg
            lon_deg[t_idx, s_idx] = coord.longitude_deg
            alt_km[t_idx, s_idx] = coord.altitude / 1000.0
            sun_fraction[t_idx, s_idx] = float(
                satkit.sun.shadowfunc(sun_t, eci_pos_m[t_idx, s_idx])
            )

            if force_storm_scaling:
                rho_base, _ = satkit.density.nrlmsise(coord)
                rho = rho_base * storm_scale
            else:
                rho_nrl, _ = satkit.density.nrlmsise(coord, sk_t)
                if kp_val >= 5.0:
                    rho_base, _ = satkit.density.nrlmsise(coord)
                    rho = max(rho_nrl, rho_base * storm_scale)
                else:
                    rho = rho_nrl

            v_rel_sq = float(np.dot(v_rot_t[s_idx], v_rot_t[s_idx]))
            drag_accel_m_s2[t_idx, s_idx] = ballistic_factor * rho * v_rel_sq

            for g_idx, st_coord in enumerate(station_coords):
                enu = coord.to_enu(st_coord)
                east, north, up = float(enu[0]), float(enu[1]), float(enu[2])
                rng = math.sqrt(east * east + north * north + up * up)
                horiz = math.hypot(east, north)
                station_range_m[t_idx, s_idx, g_idx] = rng
                station_elev_deg[t_idx, s_idx, g_idx] = math.degrees(math.atan2(up, horiz))
                station_az_deg[t_idx, s_idx, g_idx] = math.degrees(math.atan2(east, north)) % 360.0

        isl_edges.append(compute_isl_edges(eci_pos_m[t_idx]))

    return OrbitPropagationResult(
        sat_names=sat_names,
        eci_pos_m=eci_pos_m,
        eci_vel_m_s=eci_vel_m_s,
        itrf_pos_m=itrf_pos_m,
        itrf_vel_m_s=itrf_vel_m_s,
        lat_deg=lat_deg,
        lon_deg=lon_deg,
        alt_km=alt_km,
        sun_fraction=sun_fraction,
        drag_accel_m_s2=drag_accel_m_s2,
        station_elev_deg=station_elev_deg,
        station_az_deg=station_az_deg,
        station_range_m=station_range_m,
        isl_edges=isl_edges,
    )
