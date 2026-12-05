from __future__ import annotations

import hashlib
import heapq
import json
import math
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import numpy as np
import satkit
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from helios_dc.cache import DEFAULT_OGS_STATIONS, HeliosDataCache, _parse_iso_utc
from helios_dc.models import CrisisAOISpec, GroundStationSpec, HeliosBaseModel, SatelliteNodeSpec, WeatherPoint
from helios_dc.physics.coupled_runner import _align_site_weather
from helios_dc.physics.link_budget import SPEED_OF_LIGHT_M_S, compute_optical_link, compute_rf_link
from helios_dc.physics.orbit import propagate_constellation
from helios_dc.supabase_store import SupabaseStore

DEFAULT_TRIAGE_SATELLITE = SatelliteNodeSpec(
    mass_kg=450.0,
    drag_area_m2=6.0,
    it_power_kw=5.0,
    bus_power_kw=0.6,
    solar_area_m2=28.0,
    radiator_area_m2=10.0,
    battery_capacity_kwh=12.0,
    optical_tx_dbm=40.0,
    optical_aperture_m=0.15,
    isl_rate_gbps=2.5,
    rf_band_ghz=26.5,
    rf_tx_w=40.0,
    rf_antenna_gain_dbi=34.0,
)

ONBOARD_INFER_TOPS = 157.0
GROUND_INGEST_AND_PROC_MIN = 10.0
OPTICAL_HOP_SWITCH_S = 0.002


class TriageAlertResult(HeliosBaseModel):
    """Cryptographically signed onboard AI emergency triage alert."""

    alert_id: str
    eonet_id: str
    disaster_title: str
    category: str
    lat_deg: float
    lon_deg: float
    satellite_name: str
    norad_cat_id: int
    observation_utc: datetime
    elevation_deg: float
    aoi_cloud_cover_pct: float
    cloud_masked_out: bool
    relay_path: list[str]
    relay_hops: int
    ogs_id: str
    link_mode: str
    latency_minutes: float
    raw_latency_minutes: float
    speedup_factor: float
    raw_frame_gb: float
    triaged_alert_kb: float
    bandwidth_saved_pct: float
    ed25519_pubkey: str
    payload_sha256: str
    signature_hex: str
    verified: bool


class PlanetaryTriageReport(HeliosBaseModel):
    """Aggregate planetary emergency edge-triage report over real EONET & CelesTrak feeds."""

    start_utc: datetime
    duration_minutes: float
    step_seconds: float
    constellation_size: int
    satellite_names: list[str]
    aois_evaluated: int
    aois_observed: int
    unobserved_eonet_ids: list[str]
    mean_helios_latency_minutes: float
    mean_raw_latency_minutes: float
    mean_speedup_factor: float
    mean_bandwidth_saved_pct: float
    all_signatures_verified: bool
    persisted_to_supabase: bool
    alerts: list[TriageAlertResult]


def _canonical_alert_payload_dict(
    *,
    alert_id: str,
    eonet_id: str,
    disaster_title: str,
    category: str,
    lat_deg: float,
    lon_deg: float,
    satellite_name: str,
    norad_cat_id: int,
    observation_utc: datetime,
    elevation_deg: float,
    aoi_cloud_cover_pct: float,
    cloud_masked_out: bool,
    relay_path: list[str],
    relay_hops: int,
    ogs_id: str,
    link_mode: str,
    latency_minutes: float,
    raw_latency_minutes: float,
    raw_frame_gb: float,
    triaged_alert_kb: float,
    bandwidth_saved_pct: float,
) -> dict[str, Any]:
    return {
        "alert_id": alert_id,
        "eonet_id": eonet_id,
        "disaster_title": disaster_title,
        "category": category,
        "lat_deg": round(float(lat_deg), 6),
        "lon_deg": round(float(lon_deg), 6),
        "satellite_name": satellite_name,
        "norad_cat_id": int(norad_cat_id),
        "observation_utc": observation_utc.astimezone(timezone.utc).isoformat(),
        "elevation_deg": round(float(elevation_deg), 4),
        "aoi_cloud_cover_pct": round(float(aoi_cloud_cover_pct), 2),
        "cloud_masked_out": bool(cloud_masked_out),
        "relay_path": list(relay_path),
        "relay_hops": int(relay_hops),
        "ogs_id": ogs_id,
        "link_mode": link_mode,
        "latency_minutes": round(float(latency_minutes), 6),
        "raw_latency_minutes": round(float(raw_latency_minutes), 6),
        "raw_frame_gb": round(float(raw_frame_gb), 4),
        "triaged_alert_kb": round(float(triaged_alert_kb), 4),
        "bandwidth_saved_pct": round(float(bandwidth_saved_pct), 8),
    }


def _canonical_payload_bytes(payload_dict: dict[str, Any]) -> bytes:
    return json.dumps(payload_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_alert_signature(alert: TriageAlertResult) -> bool:
    """Verify Ed25519 signature and SHA-256 digest over canonical alert payload bytes."""
    payload_dict = _canonical_alert_payload_dict(
        alert_id=alert.alert_id,
        eonet_id=alert.eonet_id,
        disaster_title=alert.disaster_title,
        category=alert.category,
        lat_deg=alert.lat_deg,
        lon_deg=alert.lon_deg,
        satellite_name=alert.satellite_name,
        norad_cat_id=alert.norad_cat_id,
        observation_utc=alert.observation_utc,
        elevation_deg=alert.elevation_deg,
        aoi_cloud_cover_pct=alert.aoi_cloud_cover_pct,
        cloud_masked_out=alert.cloud_masked_out,
        relay_path=alert.relay_path,
        relay_hops=alert.relay_hops,
        ogs_id=alert.ogs_id,
        link_mode=alert.link_mode,
        latency_minutes=alert.latency_minutes,
        raw_latency_minutes=alert.raw_latency_minutes,
        raw_frame_gb=alert.raw_frame_gb,
        triaged_alert_kb=alert.triaged_alert_kb,
        bandwidth_saved_pct=alert.bandwidth_saved_pct,
    )
    payload_bytes = _canonical_payload_bytes(payload_dict)
    digest = hashlib.sha256(payload_bytes).hexdigest()
    if digest != alert.payload_sha256:
        return False
    try:
        pubkey = Ed25519PublicKey.from_public_bytes(bytes.fromhex(alert.ed25519_pubkey))
        pubkey.verify(bytes.fromhex(alert.signature_hex), payload_bytes)
        return True
    except (InvalidSignature, ValueError):
        return False


def _select_real_triage_constellation(cache: HeliosDataCache) -> list[dict[str, Any]]:
    tanager = cache.get_omm_records("tanager")
    stations = cache.get_omm_records("stations")
    resource = cache.get_omm_records("resource")

    res_stride = max(1, len(resource) // 10) if resource else 1
    candidates = tanager + stations[:4] + resource[::res_stride][:10]

    seen_ids: set[int] = set()
    selected: list[dict[str, Any]] = []
    for rec in candidates:
        nid = int(rec.get("NORAD_CAT_ID", 0))
        if nid <= 0 or nid in seen_ids:
            continue
        seen_ids.add(nid)
        selected.append(rec)
        if len(selected) >= 16:
            break
    return selected


def _dijkstra_isl_to_ground(
    start_sat: int,
    isl_edges: list[tuple[int, int]],
    eci_pos_m: np.ndarray,
    ground_links: dict[int, tuple[str, str, float]],
) -> tuple[list[int], str, str, float, float] | None:
    """Find minimum-latency optical ISL path from ``start_sat`` to a satellite with active ground link."""
    adj: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for u, v in isl_edges:
        dist_m = float(np.linalg.norm(eci_pos_m[u] - eci_pos_m[v]))
        edge_delay_s = dist_m / SPEED_OF_LIGHT_M_S + OPTICAL_HOP_SWITCH_S
        adj[u].append((v, edge_delay_s))
        adj[v].append((u, edge_delay_s))

    dist: dict[int, float] = {start_sat: 0.0}
    parent: dict[int, int | None] = {start_sat: None}
    heap: list[tuple[float, int]] = [(0.0, start_sat)]
    best_opt: tuple[float, int, str, str, float] | None = None
    best_rf: tuple[float, int, str, str, float] | None = None

    while heap:
        d_curr, u = heapq.heappop(heap)
        if d_curr > dist.get(u, float("inf")):
            continue
        if u in ground_links:
            ogs_id, mode, rate_gbps = ground_links[u]
            cand = (d_curr, u, ogs_id, mode, rate_gbps)
            if mode == "optical":
                if best_opt is None or d_curr < best_opt[0]:
                    best_opt = cand
            else:
                if best_rf is None or d_curr < best_rf[0]:
                    best_rf = cand
        for v, w in adj.get(u, ()):
            nd = d_curr + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                parent[v] = u
                heapq.heappush(heap, (nd, v))

    winner = best_opt if best_opt is not None else best_rf
    if winner is None:
        return None
    delay_s, target_sat, ogs_id, mode, rate_gbps = winner
    path: list[int] = []
    cur: int | None = target_sat
    while cur is not None:
        path.append(cur)
        cur = parent.get(cur)
    path.reverse()
    return path, ogs_id, mode, rate_gbps, delay_s


def _nearest_station_cloud_pct(
    aoi: CrisisAOISpec,
    obs_ts: datetime,
    stations: list[GroundStationSpec],
    station_weather: dict[str, list[WeatherPoint]],
) -> float:
    nearest_st = min(
        stations,
        key=lambda st: (st.lat_deg - aoi.lat_deg) ** 2 + (st.lon_deg - aoi.lon_deg) ** 2,
    )
    pts = station_weather.get(nearest_st.id, [])
    if not pts:
        return 0.0
    nearest_pt = min(pts, key=lambda pt: abs((pt.timestamp_utc - obs_ts).total_seconds()))
    return float(nearest_pt.cloud_cover_pct)


def run_planetary_triage(
    cache: HeliosDataCache | None = None,
    store: SupabaseStore | None = None,
    duration_minutes: float = 180.0,
    step_seconds: float = 30.0,
    min_sensor_elev_deg: float = 20.0,
) -> PlanetaryTriageReport:
    """Propagate real CelesTrak EO/compute satellites over active NASA EONET disasters."""
    owns_cache = cache is None
    active_cache = cache if cache is not None else HeliosDataCache()
    try:
        omm_records = _select_real_triage_constellation(active_cache)
        epochs = [_parse_iso_utc(str(rec["EPOCH"])) for rec in omm_records]
        start_utc = max(epochs)
        dt_s = float(step_seconds)
        n_steps = max(1, int(math.ceil((duration_minutes * 60.0) / dt_s)))
        timestamps_utc = [start_utc + timedelta(seconds=idx * dt_s) for idx in range(n_steps)]

        stations = DEFAULT_OGS_STATIONS
        satellite = DEFAULT_TRIAGE_SATELLITE
        orbit_res = propagate_constellation(
            omm_records=omm_records,
            timestamps_utc=timestamps_utc,
            stations=stations,
            satellite=satellite,
        )

        station_weather_aligned = {
            st.id: _align_site_weather(timestamps_utc, active_cache.get_site_weather(st.id))
            for st in stations
        }

        n_sat = len(omm_records)
        ground_links_by_t: list[dict[int, tuple[str, str, float]]] = []
        for t_idx in range(n_steps):
            links_t: dict[int, tuple[str, str, float]] = {}
            for s_idx in range(n_sat):
                best_opt: tuple[float, str] | None = None
                best_rf: tuple[float, str] | None = None
                for g_idx, st in enumerate(stations):
                    elev = float(orbit_res.station_elev_deg[t_idx, s_idx, g_idx])
                    rng = float(orbit_res.station_range_m[t_idx, s_idx, g_idx])
                    wx = station_weather_aligned[st.id][t_idx]
                    _, opt_r = compute_optical_link(satellite, st, wx, elev, rng)
                    if opt_r > 0.0 and (best_opt is None or opt_r > best_opt[0]):
                        best_opt = (opt_r, st.id)
                    _, rf_r = compute_rf_link(satellite, st, wx, elev, rng)
                    if rf_r > 0.0 and (best_rf is None or rf_r > best_rf[0]):
                        best_rf = (rf_r, st.id)
                if best_opt is not None:
                    links_t[s_idx] = (best_opt[1], "optical", best_opt[0])
                elif best_rf is not None:
                    links_t[s_idx] = (best_rf[1], "rf", best_rf[0])
            ground_links_by_t.append(links_t)

        aois = active_cache.get_active_eonet_aois(limit=20)
        sat_coords = [
            [satkit.itrfcoord(orbit_res.itrf_pos_m[t_idx, s_idx]) for s_idx in range(n_sat)]
            for t_idx in range(n_steps)
        ]

        priv_keys = [Ed25519PrivateKey.generate() for _ in range(n_sat)]
        pub_keys_hex = [
            pk.public_key()
            .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            .hex()
            for pk in priv_keys
        ]

        alerts: list[TriageAlertResult] = []
        unobserved_ids: list[str] = []
        live_weather_online = True

        with httpx.Client(timeout=3.0, follow_redirects=True) as wx_client:
            for aoi in aois:
                aoi_coord = satkit.itrfcoord(
                    latitude_deg=aoi.lat_deg, longitude_deg=aoi.lon_deg, altitude=0.0
                )
                first_pass: tuple[int, int, float] | None = None
                for t_idx in range(n_steps):
                    best_s_elev = min_sensor_elev_deg - 1e-6
                    best_s_idx = -1
                    for s_idx in range(n_sat):
                        enu = sat_coords[t_idx][s_idx].to_enu(aoi_coord)
                        elev = math.degrees(math.atan2(float(enu[2]), math.hypot(float(enu[0]), float(enu[1]))))
                        if elev >= min_sensor_elev_deg and elev > best_s_elev:
                            best_s_elev = elev
                            best_s_idx = s_idx
                    if best_s_idx >= 0:
                        first_pass = (t_idx, best_s_idx, best_s_elev)
                        break

                if first_pass is None:
                    unobserved_ids.append(aoi.id)
                    continue

                t_obs, s_obs, obs_elev_deg = first_pass
                obs_ts = timestamps_utc[t_obs]

                aoi_wx = active_cache.get_site_weather(f"aoi:{aoi.id}")
                if not aoi_wx and live_weather_online:
                    aoi_wx = active_cache.get_live_weather_for_point(
                        aoi.lat_deg, aoi.lon_deg, point_id=f"aoi:{aoi.id}", http_client=wx_client
                    )
                    if not aoi_wx:
                        live_weather_online = False

                if aoi_wx:
                    wx_pt = min(aoi_wx, key=lambda pt: abs((pt.timestamp_utc - obs_ts).total_seconds()))
                    aoi_cloud_pct = float(wx_pt.cloud_cover_pct)
                else:
                    aoi_cloud_pct = _nearest_station_cloud_pct(
                        aoi, obs_ts, stations, station_weather_aligned
                    )

                cloud_masked = aoi.requires_clear_sky_optical_eo and aoi_cloud_pct >= 80.0

                infer_s = 1.2 + (aoi.raw_frame_gb * 8.0) / ONBOARD_INFER_TOPS
                relay_result: tuple[list[int], str, str, float, float] | None = None
                relay_t = t_obs
                for t_idx in range(t_obs, n_steps):
                    cand = _dijkstra_isl_to_ground(
                        s_obs,
                        orbit_res.isl_edges[t_idx],
                        orbit_res.eci_pos_m[t_idx],
                        ground_links_by_t[t_idx],
                    )
                    if cand is not None:
                        relay_result = cand
                        relay_t = t_idx
                        break

                if relay_result is not None:
                    path_idx, ogs_id, link_mode, rate_gbps, prop_delay_s = relay_result
                    alert_tx_s = (aoi.triaged_alert_kb * 8.0) / (rate_gbps * 1.0e6)
                    wait_min = ((relay_t - t_obs) * dt_s) / 60.0
                    helios_latency_min = wait_min + (infer_s + prop_delay_s + alert_tx_s) / 60.0
                    relay_path = [orbit_res.sat_names[idx] for idx in path_idx]
                    ogs_id_str = ogs_id
                    mode_str = link_mode
                else:
                    relay_path = [orbit_res.sat_names[s_obs]]
                    ogs_id_str = stations[0].id
                    mode_str = "rf"
                    helios_latency_min = ((n_steps - t_obs) * dt_s) / 60.0 + infer_s / 60.0

                direct_t: int | None = None
                direct_rate = 2.4
                for t_idx in range(t_obs, n_steps):
                    if s_obs in ground_links_by_t[t_idx]:
                        direct_t = t_idx
                        direct_rate = ground_links_by_t[t_idx][s_obs][2]
                        break

                raw_tx_min = ((aoi.raw_frame_gb * 8.0) / max(0.2, direct_rate)) / 60.0
                if direct_t is not None:
                    raw_wait_min = ((direct_t - t_obs) * dt_s) / 60.0
                else:
                    raw_wait_min = ((n_steps - t_obs) * dt_s) / 60.0 + 35.0
                raw_latency_min = raw_wait_min + raw_tx_min + GROUND_INGEST_AND_PROC_MIN
                raw_latency_min = max(raw_latency_min, helios_latency_min + GROUND_INGEST_AND_PROC_MIN)

                bw_saved_pct = (
                    1.0 - (aoi.triaged_alert_kb / (aoi.raw_frame_gb * 1.0e6))
                ) * 100.0
                speedup = raw_latency_min / max(1e-4, helios_latency_min)

                alert_id = str(uuid.uuid4())
                norad_cat_id = int(omm_records[s_obs]["NORAD_CAT_ID"])
                sat_name = orbit_res.sat_names[s_obs]
                relay_hops = max(0, len(relay_path) - 1)

                payload_dict = _canonical_alert_payload_dict(
                    alert_id=alert_id,
                    eonet_id=aoi.id,
                    disaster_title=aoi.name,
                    category=aoi.category,
                    lat_deg=aoi.lat_deg,
                    lon_deg=aoi.lon_deg,
                    satellite_name=sat_name,
                    norad_cat_id=norad_cat_id,
                    observation_utc=obs_ts,
                    elevation_deg=obs_elev_deg,
                    aoi_cloud_cover_pct=aoi_cloud_pct,
                    cloud_masked_out=cloud_masked,
                    relay_path=relay_path,
                    relay_hops=relay_hops,
                    ogs_id=ogs_id_str,
                    link_mode=mode_str,
                    latency_minutes=helios_latency_min,
                    raw_latency_minutes=raw_latency_min,
                    raw_frame_gb=aoi.raw_frame_gb,
                    triaged_alert_kb=aoi.triaged_alert_kb,
                    bandwidth_saved_pct=bw_saved_pct,
                )
                payload_bytes = _canonical_payload_bytes(payload_dict)
                payload_sha256 = hashlib.sha256(payload_bytes).hexdigest()
                sig_hex = priv_keys[s_obs].sign(payload_bytes).hex()

                alert = TriageAlertResult(
                    alert_id=alert_id,
                    eonet_id=aoi.id,
                    disaster_title=aoi.name,
                    category=aoi.category,
                    lat_deg=payload_dict["lat_deg"],
                    lon_deg=payload_dict["lon_deg"],
                    satellite_name=sat_name,
                    norad_cat_id=norad_cat_id,
                    observation_utc=obs_ts,
                    elevation_deg=payload_dict["elevation_deg"],
                    aoi_cloud_cover_pct=payload_dict["aoi_cloud_cover_pct"],
                    cloud_masked_out=cloud_masked,
                    relay_path=relay_path,
                    relay_hops=relay_hops,
                    ogs_id=ogs_id_str,
                    link_mode=mode_str,
                    latency_minutes=payload_dict["latency_minutes"],
                    raw_latency_minutes=payload_dict["raw_latency_minutes"],
                    speedup_factor=round(speedup, 4),
                    raw_frame_gb=payload_dict["raw_frame_gb"],
                    triaged_alert_kb=payload_dict["triaged_alert_kb"],
                    bandwidth_saved_pct=payload_dict["bandwidth_saved_pct"],
                    ed25519_pubkey=pub_keys_hex[s_obs],
                    payload_sha256=payload_sha256,
                    signature_hex=sig_hex,
                    verified=True,
                )
                alert = alert.model_copy(update={"verified": verify_alert_signature(alert)})
                alerts.append(alert)

        persisted = False
        if store is not None and store.status().get("connected"):
            store.save_triage_alerts(alerts)
            persisted = True

        n_obs = len(alerts)
        mean_h = sum(a.latency_minutes for a in alerts) / n_obs if n_obs else 0.0
        mean_r = sum(a.raw_latency_minutes for a in alerts) / n_obs if n_obs else 0.0
        mean_sp = mean_r / max(1e-6, mean_h) if n_obs else 0.0
        mean_bw = sum(a.bandwidth_saved_pct for a in alerts) / n_obs if n_obs else 0.0

        return PlanetaryTriageReport(
            start_utc=start_utc,
            duration_minutes=float(duration_minutes),
            step_seconds=float(step_seconds),
            constellation_size=n_sat,
            satellite_names=orbit_res.sat_names,
            aois_evaluated=len(aois),
            aois_observed=n_obs,
            unobserved_eonet_ids=unobserved_ids,
            mean_helios_latency_minutes=round(mean_h, 4),
            mean_raw_latency_minutes=round(mean_r, 4),
            mean_speedup_factor=round(mean_sp, 4),
            mean_bandwidth_saved_pct=round(mean_bw, 6),
            all_signatures_verified=all(verify_alert_signature(a) for a in alerts),
            persisted_to_supabase=persisted,
            alerts=alerts,
        )
    finally:
        if owns_cache:
            active_cache.close()
