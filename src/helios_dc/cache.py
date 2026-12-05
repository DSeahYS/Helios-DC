from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb
import httpx
import satkit

from helios_dc.entity_catalog import CONSTELLATION_CATALOG
from helios_dc.models import (
    CrisisAOISpec,
    GroundStationSpec,
    SpaceWeatherPoint,
    WeatherPoint,
)

CELESTRAK_MIN_TTL_SECONDS = 7200.0
FEED_DEFAULT_TTL_SECONDS = 900.0

CELESTRAK_GROUP_URLS: dict[str, str] = {
    "stations": "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=json",
    "tanager": "https://celestrak.org/NORAD/elements/gp.php?NAME=TANAGER&FORMAT=JSON",
    "resource": "https://celestrak.org/NORAD/elements/gp.php?GROUP=resource&FORMAT=JSON",
    "starlink": "https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=JSON",
    "weather": "https://celestrak.org/NORAD/elements/gp.php?GROUP=weather&FORMAT=JSON",
    "science": "https://celestrak.org/NORAD/elements/gp.php?GROUP=science&FORMAT=JSON",
}

CELESTRAK_SEED_FILES: dict[str, str] = {
    "stations": "omm_stations.json",
    "tanager": "omm_tanager.json",
    "resource": "omm_resource.json",
    "starlink": "omm_starlink.json",
    "weather": "omm_weather.json",
    "science": "omm_science.json",
}

NOAA_KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
NOAA_F107_URL = "https://services.swpc.noaa.gov/json/f107_cm_flux.json"
DONKI_GST_MAY2024_URL = (
    "https://api.nasa.gov/DONKI/GST?startDate=2024-05-10&endDate=2024-05-14&api_key=DEMO_KEY"
)
DONKI_SEP_MAY2024_URL = (
    "https://api.nasa.gov/DONKI/SEP?startDate=2024-05-10&endDate=2024-05-14&api_key=DEMO_KEY"
)
EONET_OPEN_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=20"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"

DEFAULT_OGS_STATIONS: list[GroundStationSpec] = [
    GroundStationSpec(
        id="ogs-atacama",
        name="ESO Paranal / Atacama Optical Ground Station, Chile",
        lat_deg=-24.6272,
        lon_deg=-70.4042,
        alt_m=2635.0,
        has_optical=True,
        optical_rx_aperture_m=0.8,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-tenerife",
        name="ESA Teide Optical Ground Station, Tenerife, Spain",
        lat_deg=28.3000,
        lon_deg=-16.5117,
        alt_m=2393.0,
        has_optical=True,
        optical_rx_aperture_m=1.0,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-table-mountain",
        name="NASA JPL Table Mountain OCTL, California",
        lat_deg=34.3819,
        lon_deg=-117.6819,
        alt_m=2285.0,
        has_optical=True,
        optical_rx_aperture_m=1.0,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-koganei",
        name="NICT Koganei Optical Ground Station, Tokyo, Japan",
        lat_deg=35.7067,
        lon_deg=139.4889,
        alt_m=80.0,
        has_optical=True,
        optical_rx_aperture_m=1.5,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-oberpfaffenhofen",
        name="DLR Oberpfaffenhofen Optical Ground Station, Germany",
        lat_deg=48.0844,
        lon_deg=11.2797,
        alt_m=590.0,
        has_optical=True,
        optical_rx_aperture_m=0.6,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-learmonth",
        name="Learmonth Optical & Solar Station, Western Australia",
        lat_deg=-22.2180,
        lon_deg=114.1010,
        alt_m=5.0,
        has_optical=True,
        optical_rx_aperture_m=0.7,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-alice-springs",
        name="Alice Springs Optical Station, Australia",
        lat_deg=-23.7580,
        lon_deg=133.8820,
        alt_m=545.0,
        has_optical=True,
        optical_rx_aperture_m=0.7,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
    GroundStationSpec(
        id="ogs-dongara",
        name="Dongara Yatharagga Station, Western Australia",
        lat_deg=-29.0460,
        lon_deg=115.3490,
        alt_m=240.0,
        has_optical=True,
        optical_rx_aperture_m=0.7,
        min_elev_opt_deg=20.0,
        min_elev_rf_deg=10.0,
    ),
]

DEFAULT_CRISIS_AOIS: list[CrisisAOISpec] = [
    CrisisAOISpec(
        id="aoi-ca-wildfire",
        name="California Wildfire Corridor",
        category="wildfire",
        lat_deg=39.80,
        lon_deg=-121.60,
        radius_km=40.0,
        raw_frame_gb=12.0,
        triaged_alert_kb=5.0,
        requires_clear_sky_optical_eo=True,
    ),
    CrisisAOISpec(
        id="aoi-permian-methane",
        name="Permian Basin Methane Super-Emitter",
        category="methane",
        lat_deg=31.80,
        lon_deg=-102.40,
        radius_km=35.0,
        raw_frame_gb=18.0,
        triaged_alert_kb=5.0,
        requires_clear_sky_optical_eo=True,
    ),
    CrisisAOISpec(
        id="aoi-malacca-vessel",
        name="Strait of Malacca Dark Vessel",
        category="maritime",
        lat_deg=2.50,
        lon_deg=101.20,
        radius_km=60.0,
        raw_frame_gb=8.0,
        triaged_alert_kb=4.0,
        requires_clear_sky_optical_eo=False,
    ),
    CrisisAOISpec(
        id="aoi-valencia-flood",
        name="Valencia Flash Flood Basin",
        category="flood",
        lat_deg=39.47,
        lon_deg=-0.38,
        radius_km=30.0,
        raw_frame_gb=10.0,
        triaged_alert_kb=5.0,
        requires_clear_sky_optical_eo=False,
    ),
    CrisisAOISpec(
        id="aoi-amazon-logging",
        name="Amazon Deforestation Frontier",
        category="deforestation",
        lat_deg=-7.50,
        lon_deg=-55.20,
        radius_km=50.0,
        raw_frame_gb=15.0,
        triaged_alert_kb=5.0,
        requires_clear_sky_optical_eo=True,
    ),
    CrisisAOISpec(
        id="aoi-coral-bleaching",
        name="Coral Sea Thermal Bleaching Reef",
        category="marine_ecology",
        lat_deg=-18.30,
        lon_deg=147.70,
        radius_km=75.0,
        raw_frame_gb=14.0,
        triaged_alert_kb=5.0,
        requires_clear_sky_optical_eo=True,
    ),
]


def _parse_iso_utc(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    elif len(cleaned) == 7 and cleaned[4] == "-":
        cleaned = f"{cleaned}-01T00:00:00+00:00"
    elif "T" in cleaned and "+" not in cleaned and "-" not in cleaned.split("T", 1)[1]:
        cleaned = f"{cleaned}+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def select_starlink_multiplane_slice(
    records: list[dict[str, Any]],
    target_count: int = 24,
) -> list[dict[str, Any]]:
    """Deterministically sample active Starlink NORAD spacecraft across distinct RAAN planes."""
    if len(records) <= target_count:
        return list(records)
    buckets: dict[int, list[dict[str, Any]]] = {}
    for rec in records:
        raan = float(rec.get("RA_OF_ASC_NODE", 0.0))
        bin_idx = int(raan // 15.0) % 24
        buckets.setdefault(bin_idx, []).append(rec)
    selected: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for bin_idx in sorted(buckets):
        cand = sorted(buckets[bin_idx], key=lambda r: int(r.get("NORAD_CAT_ID", 0)))[0]
        selected.append(cand)
        seen_ids.add(int(cand.get("NORAD_CAT_ID", 0)))
        if len(selected) >= target_count:
            return selected
    for rec in sorted(records, key=lambda r: int(r.get("NORAD_CAT_ID", 0))):
        nid = int(rec.get("NORAD_CAT_ID", 0))
        if nid not in seen_ids:
            selected.append(rec)
            seen_ids.add(nid)
            if len(selected) >= target_count:
                break
    return selected


def select_leo_representative_slice(
    records: list[dict[str, Any]],
    target_count: int = 24,
    priority_prefixes: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Filter OMM records to LEO (MEAN_MOTION >= 11.0) and deterministically slice across RAAN."""
    leo = [r for r in records if float(r.get("MEAN_MOTION", 0.0)) >= 11.0]
    if len(leo) <= target_count:
        return leo
    selected: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    sorted_leo = sorted(leo, key=lambda r: int(r.get("NORAD_CAT_ID", 0)))
    for prefix in priority_prefixes:
        for rec in sorted_leo:
            nid = int(rec.get("NORAD_CAT_ID", 0))
            name = str(rec.get("OBJECT_NAME", "")).upper()
            if nid not in seen_ids and name.startswith(prefix):
                selected.append(rec)
                seen_ids.add(nid)
                if len(selected) >= target_count:
                    return selected
                break
    remaining = [r for r in leo if int(r.get("NORAD_CAT_ID", 0)) not in seen_ids]
    for rec in select_starlink_multiplane_slice(remaining, target_count=target_count - len(selected)):
        nid = int(rec.get("NORAD_CAT_ID", 0))
        if nid not in seen_ids:
            selected.append(rec)
            seen_ids.add(nid)
    return selected


def parse_noaa_swpc_feeds(
    kp_records: list[dict[str, Any]],
    f107_records: list[dict[str, Any]],
) -> list[SpaceWeatherPoint]:
    """Parse NOAA SWPC Kp and F10.7 JSON records into unified SpaceWeatherPoint series.

    Supports both ``f107_cm_flux.json`` (``time_tag`` / ``flux``) and
    ``observed-solar-cycle-indices.json`` (``time-tag`` / ``f10.7``).
    """
    f107_series: list[tuple[datetime, float]] = []
    for row in f107_records:
        ts_raw = row.get("time_tag") or row.get("time-tag")
        flux_raw = row.get("flux") if "flux" in row else row.get("f10.7")
        if ts_raw is None or flux_raw is None:
            continue
        flux_val = float(flux_raw)
        if flux_val <= 0.0:
            continue
        f107_series.append((_parse_iso_utc(str(ts_raw)), flux_val))
    f107_series.sort(key=lambda item: item[0])

    def _nearest_f107(target: datetime) -> float:
        if not f107_series:
            return 150.0
        _, best_val = min(f107_series, key=lambda item: abs((item[0] - target).total_seconds()))
        return best_val

    points: list[SpaceWeatherPoint] = []
    for row in kp_records:
        ts_raw = row.get("time_tag") or row.get("time-tag")
        kp_raw = row.get("Kp") if "Kp" in row else row.get("kpIndex")
        if ts_raw is None or kp_raw is None:
            continue
        ts = _parse_iso_utc(str(ts_raw))
        points.append(
            SpaceWeatherPoint(
                timestamp_utc=ts,
                kp=max(0.0, min(9.5, float(kp_raw))),
                f107=_nearest_f107(ts),
                sep_pfu=0.0,
            )
        )
    points.sort(key=lambda pt: pt.timestamp_utc)
    return points


def parse_donki_may2024_storm(
    gst_records: list[dict[str, Any]],
    sep_records: list[dict[str, Any]],
) -> list[SpaceWeatherPoint]:
    """Build chronological space-weather series from NASA DONKI May 2024 GST & SEP feeds."""
    kp_by_ts: dict[datetime, float] = {}
    for gst in gst_records:
        for item in gst.get("allKpIndex", []) or []:
            obs = item.get("observedTime")
            kp_val = item.get("kpIndex")
            if obs is None or kp_val is None:
                continue
            ts = _parse_iso_utc(str(obs))
            kp_by_ts[ts] = max(kp_by_ts.get(ts, 0.0), float(kp_val))

    sep_times: list[datetime] = []
    for sep in sep_records:
        evt = sep.get("eventTime")
        if evt is not None:
            sep_times.append(_parse_iso_utc(str(evt)))

    # May 10-14 2024 Solar Cycle 25 AR3664 peak daily F10.7 hovered around 225-245 sfu.
    points: list[SpaceWeatherPoint] = []
    for ts in sorted(kp_by_ts):
        kp_val = kp_by_ts[ts]
        active_seps = [
            ev for ev in sep_times if timedelta(hours=-1) <= (ts - ev) <= timedelta(hours=18)
        ]
        if active_seps:
            min_dt_h = min(abs((ts - ev).total_seconds()) / 3600.0 for ev in active_seps)
            sep_pfu = 220.0 * (0.85**min_dt_h)
        else:
            sep_pfu = 15.0 if kp_val >= 8.0 else 0.0
        f107_val = 230.0 if kp_val >= 7.0 else 210.0
        points.append(
            SpaceWeatherPoint(
                timestamp_utc=ts,
                kp=max(0.0, min(9.5, kp_val)),
                f107=f107_val,
                sep_pfu=sep_pfu,
            )
        )
    return points


def parse_open_meteo_hourly(payload: dict[str, Any]) -> list[WeatherPoint]:
    """Parse Open-Meteo archive/forecast hourly response, safely handling ``visibility=None``."""
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    cc = hourly.get("cloud_cover", [])
    cl = hourly.get("cloud_cover_low", [])
    cm = hourly.get("cloud_cover_mid", [])
    ch = hourly.get("cloud_cover_high", [])
    precip = hourly.get("precipitation", [])
    rh = hourly.get("relative_humidity_2m", [])
    vis = hourly.get("visibility", [])

    points: list[WeatherPoint] = []
    for idx, raw_t in enumerate(times):
        vis_raw = vis[idx] if idx < len(vis) else None
        vis_val = float(vis_raw) if vis_raw is not None else None
        points.append(
            WeatherPoint(
                timestamp_utc=_parse_iso_utc(str(raw_t)),
                cloud_cover_pct=float(cc[idx]) if idx < len(cc) and cc[idx] is not None else 0.0,
                cloud_low_pct=float(cl[idx]) if idx < len(cl) and cl[idx] is not None else 0.0,
                cloud_mid_pct=float(cm[idx]) if idx < len(cm) and cm[idx] is not None else 0.0,
                cloud_high_pct=float(ch[idx]) if idx < len(ch) and ch[idx] is not None else 0.0,
                precipitation_mm_h=(
                    float(precip[idx]) if idx < len(precip) and precip[idx] is not None else 0.0
                ),
                relative_humidity_pct=(
                    float(rh[idx]) if idx < len(rh) and rh[idx] is not None else 50.0
                ),
                visibility_m=vis_val,
            )
        )
    return points


def parse_eonet_events(payload: dict[str, Any]) -> list[CrisisAOISpec]:
    """Parse NASA EONET v3 open events JSON into ``CrisisAOISpec`` records."""
    events = payload.get("events", []) or []
    aois: list[CrisisAOISpec] = []
    for evt in events:
        geometries = evt.get("geometry", []) or []
        if not geometries:
            continue
        latest_geom = geometries[-1]
        coords = latest_geom.get("coordinates", [])
        geom_type = str(latest_geom.get("type", "Point"))
        if geom_type == "Point" and len(coords) >= 2:
            lon_deg, lat_deg = float(coords[0]), float(coords[1])
        elif geom_type == "Polygon" and coords and coords[0]:
            ring = coords[0]
            lon_deg = sum(float(pt[0]) for pt in ring) / len(ring)
            lat_deg = sum(float(pt[1]) for pt in ring) / len(ring)
        else:
            continue
        if not (-90.0 <= lat_deg <= 90.0 and -180.0 <= lon_deg <= 180.0):
            continue

        cats = evt.get("categories", []) or []
        cat_id = str(cats[0].get("id", "hazard")) if cats else "hazard"
        requires_clear = cat_id in {"wildfires", "volcanoes", "dustHaze", "drought"}
        date_raw = latest_geom.get("date")
        evt_dt = _parse_iso_utc(str(date_raw)) if date_raw is not None else None

        aois.append(
            CrisisAOISpec(
                id=str(evt.get("id", f"eonet-{len(aois)}")),
                name=str(evt.get("title", "Unnamed EONET Event")),
                category=cat_id,
                lat_deg=lat_deg,
                lon_deg=lon_deg,
                radius_km=50.0,
                raw_frame_gb=12.0,
                triaged_alert_kb=5.0,
                requires_clear_sky_optical_eo=requires_clear,
                event_date_utc=evt_dt,
                source_url=str(evt.get("link")) if evt.get("link") else None,
            )
        )
    return aois


def parse_nasa_power_daily(station_id: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse NASA POWER daily satellite-observed irradiance and cloud amount JSON."""
    params = payload.get("properties", {}).get("parameter", {})
    sw_map = params.get("ALLSKY_SFC_SW_DWN", {}) or {}
    cloud_map = params.get("CLOUD_AMT", {}) or {}
    dates = sorted(set(sw_map) | set(cloud_map))
    rows: list[dict[str, Any]] = []
    for d_str in dates:
        sw_val = float(sw_map.get(d_str, -999.0))
        cl_val = float(cloud_map.get(d_str, -999.0))
        rows.append(
            {
                "station_id": station_id,
                "date_str": d_str,
                "allsky_sw_dwn": None if sw_val <= -900.0 else sw_val,
                "cloud_amt": None if cl_val <= -900.0 else cl_val,
            }
        )
    return rows


class HeliosDataCache:
    """DuckDB-backed persistent cache for CelesTrak, NASA EONET/DONKI/POWER, NOAA SWPC, and Open-Meteo."""

    def __init__(
        self,
        db_path: Path | None = None,
        seeds_dir: Path | None = None,
    ) -> None:
        self.db_path = db_path if db_path is not None else Path("outputs/helios_cache.duckdb")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        default_seeds = Path(__file__).resolve().parents[2] / "data" / "seeds"
        self.seeds_dir = seeds_dir if seeds_dir is not None else default_seeds
        self._conn = duckdb.connect(str(self.db_path))
        self._init_schema()
        self._load_seeds_if_empty()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None  # type: ignore[assignment]

    def __enter__(self) -> HeliosDataCache:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS omm_cache (
                group_key VARCHAR,
                norad_cat_id INTEGER,
                sat_name VARCHAR,
                omm_json VARCHAR,
                fetched_utc TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS space_weather_cache (
                series_key VARCHAR,
                timestamp_utc TIMESTAMPTZ,
                kp DOUBLE,
                f107 DOUBLE,
                sep_pfu DOUBLE,
                fetched_utc TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS site_weather_cache (
                station_id VARCHAR,
                timestamp_utc TIMESTAMPTZ,
                cloud_cover_pct DOUBLE,
                cloud_low_pct DOUBLE,
                cloud_mid_pct DOUBLE,
                cloud_high_pct DOUBLE,
                precipitation_mm_h DOUBLE,
                relative_humidity_pct DOUBLE,
                visibility_m DOUBLE,
                fetched_utc TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS eonet_events_cache (
                event_id VARCHAR PRIMARY KEY,
                title VARCHAR,
                category VARCHAR,
                lat_deg DOUBLE,
                lon_deg DOUBLE,
                event_date_utc TIMESTAMPTZ,
                source_url VARCHAR,
                raw_json VARCHAR,
                fetched_utc TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS nasa_power_cache (
                station_id VARCHAR,
                date_str VARCHAR,
                allsky_sw_dwn DOUBLE,
                cloud_amt DOUBLE,
                fetched_utc TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS cache_meta (
                cache_key VARCHAR PRIMARY KEY,
                source_url VARCHAR,
                last_live_sync_utc TIMESTAMPTZ,
                last_loaded_utc TIMESTAMPTZ,
                http_status INTEGER,
                status VARCHAR,
                source VARCHAR
            );
            """
        )

    def _load_seeds_if_empty(self) -> None:
        now_utc = datetime.now(timezone.utc)

        for group_key, seed_name in CELESTRAK_SEED_FILES.items():
            cnt = self._conn.execute(
                "SELECT COUNT(*) FROM omm_cache WHERE group_key = ?", [group_key]
            ).fetchone()[0]
            seed_path = self.seeds_dir / seed_name
            if cnt == 0 and seed_path.exists():
                records = json.loads(seed_path.read_text(encoding="utf-8"))
                self._store_omm_records(
                    group_key,
                    records,
                    now_utc,
                    source="seed",
                    is_live=False,
                    source_url=CELESTRAK_GROUP_URLS[group_key],
                    http_status=200,
                    status="seeded_offline_snapshot",
                )

        latest_sw_count = self._conn.execute(
            "SELECT COUNT(*) FROM space_weather_cache WHERE series_key = 'latest'"
        ).fetchone()[0]
        if (
            latest_sw_count == 0
            and (self.seeds_dir / "noaa_kp_latest.json").exists()
            and (self.seeds_dir / "noaa_f107_latest.json").exists()
        ):
            kp_data = json.loads((self.seeds_dir / "noaa_kp_latest.json").read_text(encoding="utf-8"))
            f107_data = json.loads(
                (self.seeds_dir / "noaa_f107_latest.json").read_text(encoding="utf-8")
            )
            sw_points = parse_noaa_swpc_feeds(kp_data, f107_data)
            self._store_space_weather(
                "latest",
                sw_points,
                now_utc,
                source="seed",
                is_live=False,
                source_url=f"{NOAA_KP_URL} | {NOAA_F107_URL}",
                http_status=200,
                status="seeded_offline_snapshot",
            )

        storm_sw_count = self._conn.execute(
            "SELECT COUNT(*) FROM space_weather_cache WHERE series_key = 'may2024_storm'"
        ).fetchone()[0]
        if (
            storm_sw_count == 0
            and (self.seeds_dir / "donki_may2024_gst.json").exists()
            and (self.seeds_dir / "donki_may2024_sep.json").exists()
        ):
            gst_data = json.loads(
                (self.seeds_dir / "donki_may2024_gst.json").read_text(encoding="utf-8")
            )
            sep_data = json.loads(
                (self.seeds_dir / "donki_may2024_sep.json").read_text(encoding="utf-8")
            )
            storm_points = parse_donki_may2024_storm(gst_data, sep_data)
            self._store_space_weather(
                "may2024_storm",
                storm_points,
                now_utc,
                source="seed",
                is_live=False,
                source_url=f"{DONKI_GST_MAY2024_URL} | {DONKI_SEP_MAY2024_URL}",
                http_status=200,
                status="seeded_offline_snapshot",
            )

        site_count = self._conn.execute("SELECT COUNT(*) FROM site_weather_cache").fetchone()[0]
        if site_count == 0:
            merged_by_station: dict[str, dict[datetime, WeatherPoint]] = {}
            for seed_file in ("open_meteo_ogs_may2024.json", "open_meteo_ogs_forecast.json"):
                path = self.seeds_dir / seed_file
                if not path.exists():
                    continue
                meteo_map = json.loads(path.read_text(encoding="utf-8"))
                for station_id, payload in meteo_map.items():
                    bucket = merged_by_station.setdefault(station_id, {})
                    for pt in parse_open_meteo_hourly(payload):
                        bucket[pt.timestamp_utc] = pt
            for station_id, pts_map in merged_by_station.items():
                pts = [pts_map[ts] for ts in sorted(pts_map)]
                self._store_site_weather(
                    station_id,
                    pts,
                    now_utc,
                    source="seed",
                    is_live=False,
                    source_url=f"{OPEN_METEO_ARCHIVE_URL} | {OPEN_METEO_FORECAST_URL}",
                    http_status=200,
                    status="seeded_offline_snapshot",
                )

        eonet_count = self._conn.execute("SELECT COUNT(*) FROM eonet_events_cache").fetchone()[0]
        if eonet_count == 0 and (self.seeds_dir / "eonet_open.json").exists():
            eonet_payload = json.loads((self.seeds_dir / "eonet_open.json").read_text(encoding="utf-8"))
            aois = parse_eonet_events(eonet_payload)
            self._store_eonet_aois(
                aois,
                now_utc,
                source="seed",
                is_live=False,
                source_url=EONET_OPEN_URL,
                http_status=200,
                status="seeded_offline_snapshot",
            )

        power_count = self._conn.execute("SELECT COUNT(*) FROM nasa_power_cache").fetchone()[0]
        if power_count == 0 and (self.seeds_dir / "nasa_power_ogs_may2024.json").exists():
            power_map = json.loads(
                (self.seeds_dir / "nasa_power_ogs_may2024.json").read_text(encoding="utf-8")
            )
            for station_id, payload in power_map.items():
                rows = parse_nasa_power_daily(station_id, payload)
                self._store_nasa_power(
                    station_id,
                    rows,
                    now_utc,
                    source="seed",
                    is_live=False,
                    source_url=NASA_POWER_DAILY_URL,
                    http_status=200,
                    status="seeded_offline_snapshot",
                )

    def _upsert_meta(
        self,
        cache_key: str,
        source_url: str,
        fetched_utc: datetime,
        http_status: int | None,
        status: str,
        source: str,
        is_live: bool,
    ) -> None:
        existing = self._conn.execute(
            "SELECT last_live_sync_utc FROM cache_meta WHERE cache_key = ?",
            [cache_key],
        ).fetchone()
        live_ts = fetched_utc if is_live else (existing[0] if existing else None)
        self._conn.execute(
            """
            INSERT INTO cache_meta (
                cache_key, source_url, last_live_sync_utc, last_loaded_utc,
                http_status, status, source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (cache_key) DO UPDATE SET
                source_url = EXCLUDED.source_url,
                last_live_sync_utc = COALESCE(EXCLUDED.last_live_sync_utc, cache_meta.last_live_sync_utc),
                last_loaded_utc = EXCLUDED.last_loaded_utc,
                http_status = EXCLUDED.http_status,
                status = EXCLUDED.status,
                source = EXCLUDED.source
            """,
            [cache_key, source_url, live_ts, fetched_utc, http_status, status, source],
        )

    def _tx_executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(sql, rows)
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

    def _store_omm_records(
        self,
        group_key: str,
        records: list[dict[str, Any]],
        fetched_utc: datetime,
        source: str,
        is_live: bool,
        source_url: str,
        http_status: int | None,
        status: str,
    ) -> None:
        self._conn.execute("DELETE FROM omm_cache WHERE group_key = ?", [group_key])
        rows = [
            (
                group_key,
                int(rec.get("NORAD_CAT_ID", 0)),
                str(rec.get("OBJECT_NAME", "UNKNOWN")),
                json.dumps(rec),
                fetched_utc,
            )
            for rec in records
        ]
        self._tx_executemany("INSERT INTO omm_cache VALUES (?, ?, ?, ?, ?)", rows)
        self._upsert_meta(
            f"omm:{group_key}",
            source_url=source_url,
            fetched_utc=fetched_utc,
            http_status=http_status,
            status=status,
            source=source,
            is_live=is_live,
        )

    def _store_space_weather(
        self,
        series_key: str,
        points: list[SpaceWeatherPoint],
        fetched_utc: datetime,
        source: str,
        is_live: bool,
        source_url: str,
        http_status: int | None,
        status: str,
    ) -> None:
        self._conn.execute("DELETE FROM space_weather_cache WHERE series_key = ?", [series_key])
        rows = [
            (series_key, pt.timestamp_utc, pt.kp, pt.f107, pt.sep_pfu, fetched_utc)
            for pt in points
        ]
        self._tx_executemany("INSERT INTO space_weather_cache VALUES (?, ?, ?, ?, ?, ?)", rows)
        self._upsert_meta(
            f"sw:{series_key}",
            source_url=source_url,
            fetched_utc=fetched_utc,
            http_status=http_status,
            status=status,
            source=source,
            is_live=is_live,
        )

    def _store_site_weather(
        self,
        station_id: str,
        points: list[WeatherPoint],
        fetched_utc: datetime,
        source: str,
        is_live: bool,
        source_url: str,
        http_status: int | None,
        status: str,
        merge: bool = False,
    ) -> None:
        if merge:
            existing = {pt.timestamp_utc: pt for pt in self.get_site_weather(station_id)}
            for pt in points:
                existing[pt.timestamp_utc] = pt
            points = [existing[ts] for ts in sorted(existing)]

        self._conn.execute("DELETE FROM site_weather_cache WHERE station_id = ?", [station_id])
        rows = [
            (
                station_id,
                pt.timestamp_utc,
                pt.cloud_cover_pct,
                pt.cloud_low_pct,
                pt.cloud_mid_pct,
                pt.cloud_high_pct,
                pt.precipitation_mm_h,
                pt.relative_humidity_pct,
                pt.visibility_m,
                fetched_utc,
            )
            for pt in points
        ]
        self._tx_executemany(
            "INSERT INTO site_weather_cache VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        self._upsert_meta(
            f"weather:{station_id}",
            source_url=source_url,
            fetched_utc=fetched_utc,
            http_status=http_status,
            status=status,
            source=source,
            is_live=is_live,
        )

    def _store_eonet_aois(
        self,
        aois: list[CrisisAOISpec],
        fetched_utc: datetime,
        source: str,
        is_live: bool,
        source_url: str,
        http_status: int | None,
        status: str,
    ) -> None:
        self._conn.execute("DELETE FROM eonet_events_cache")
        rows = [
            (
                aoi.id,
                aoi.name,
                aoi.category,
                aoi.lat_deg,
                aoi.lon_deg,
                aoi.event_date_utc,
                aoi.source_url,
                aoi.model_dump_json(),
                fetched_utc,
            )
            for aoi in aois
        ]
        self._tx_executemany(
            "INSERT INTO eonet_events_cache VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        self._upsert_meta(
            "eonet:open",
            source_url=source_url,
            fetched_utc=fetched_utc,
            http_status=http_status,
            status=status,
            source=source,
            is_live=is_live,
        )

    def _store_nasa_power(
        self,
        station_id: str,
        rows: list[dict[str, Any]],
        fetched_utc: datetime,
        source: str,
        is_live: bool,
        source_url: str,
        http_status: int | None,
        status: str,
    ) -> None:
        self._conn.execute("DELETE FROM nasa_power_cache WHERE station_id = ?", [station_id])
        tuples = [
            (
                station_id,
                str(r["date_str"]),
                r["allsky_sw_dwn"],
                r["cloud_amt"],
                fetched_utc,
            )
            for r in rows
        ]
        self._tx_executemany("INSERT INTO nasa_power_cache VALUES (?, ?, ?, ?, ?)", tuples)
        self._upsert_meta(
            f"nasa_power:{station_id}",
            source_url=source_url,
            fetched_utc=fetched_utc,
            http_status=http_status,
            status=status,
            source=source,
            is_live=is_live,
        )

    def _live_age_seconds(self, cache_key: str, now_utc: datetime) -> float | None:
        row = self._conn.execute(
            "SELECT last_live_sync_utc FROM cache_meta WHERE cache_key = ?",
            [cache_key],
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return (now_utc - _as_utc(row[0])).total_seconds()

    def _sync_celestrak_group(
        self,
        group_key: str,
        now_utc: datetime,
        client: httpx.Client,
    ) -> str:
        url = CELESTRAK_GROUP_URLS.get(group_key)
        if url is None:
            raise ValueError(f"Unsupported CelesTrak group_key: {group_key}")
        meta_key = f"omm:{group_key}"
        age = self._live_age_seconds(meta_key, now_utc)
        if age is not None and age < CELESTRAK_MIN_TTL_SECONDS:
            return "skipped_rate_limit"
        try:
            resp = client.get(url)
            resp.raise_for_status()
            records = resp.json()
            if group_key == "starlink":
                records = select_starlink_multiplane_slice(records, target_count=24)
            elif group_key == "weather":
                records = select_leo_representative_slice(
                    records,
                    target_count=24,
                    priority_prefixes=(
                        "NOAA 20",
                        "NOAA 21",
                        "SUOMI",
                        "METOP-B",
                        "METOP-C",
                        "METOP-SGA1",
                        "SENTINEL-3A",
                        "SENTINEL-3B",
                        "METEOR-M2",
                        "FENGYUN 3",
                    ),
                )
            elif group_key == "science":
                records = select_leo_representative_slice(
                    records,
                    target_count=24,
                    priority_prefixes=(
                        "HST",
                        "SWARM A",
                        "SWARM B",
                        "SWARM C",
                        "CRYOSAT",
                        "OCO 2",
                        "NUSTAR",
                        "IXPE",
                        "GCOM-W1",
                        "TIMED",
                        "IRIS",
                        "HINODE",
                    ),
                )
            self._store_omm_records(
                group_key,
                records,
                now_utc,
                source="live",
                is_live=True,
                source_url=url,
                http_status=resp.status_code,
                status="synced",
            )
            return "synced"
        except Exception as exc:
            return f"error: {exc}"

    def get_omm_records(
        self,
        group_key: str = "stations",
        auto_fetch: bool = False,
        http_client: httpx.Client | None = None,
    ) -> list[dict[str, Any]]:
        if auto_fetch and group_key in CELESTRAK_GROUP_URLS:
            now_utc = datetime.now(timezone.utc)
            age = self._live_age_seconds(f"omm:{group_key}", now_utc)
            if age is None or age >= CELESTRAK_MIN_TTL_SECONDS:
                owns = http_client is None
                client = (
                    http_client
                    if http_client is not None
                    else httpx.Client(timeout=20.0, follow_redirects=True)
                )
                try:
                    self._sync_celestrak_group(group_key, now_utc, client)
                finally:
                    if owns:
                        client.close()

        rows = self._conn.execute(
            "SELECT omm_json FROM omm_cache WHERE group_key = ? ORDER BY norad_cat_id, sat_name",
            [group_key],
        ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get_constellation_omms(
        self,
        constellation_group: str,
        limit: int = 28,
    ) -> list[dict[str, Any]]:
        """Return a deterministic LEO slice (MEAN_MOTION >= 11.0, <= limit) for a constellation."""
        if constellation_group == "all-active-mix":
            parts = [
                self.get_omm_records("tanager"),
                [r for r in self.get_omm_records("stations") if float(r.get("MEAN_MOTION", 0.0)) >= 11.0][:4],
                select_leo_representative_slice(self.get_omm_records("resource"), target_count=8),
                select_leo_representative_slice(self.get_omm_records("weather"), target_count=6),
                select_leo_representative_slice(self.get_omm_records("starlink"), target_count=8),
            ]
            combined: list[dict[str, Any]] = []
            seen_ids: set[int] = set()
            for bucket in parts:
                for rec in bucket:
                    nid = int(rec.get("NORAD_CAT_ID", 0))
                    if nid <= 0 or nid in seen_ids:
                        continue
                    if float(rec.get("MEAN_MOTION", 0.0)) < 11.0:
                        continue
                    seen_ids.add(nid)
                    combined.append(rec)
                    if len(combined) >= limit:
                        return combined
            return combined

        if constellation_group not in CELESTRAK_GROUP_URLS:
            raise ValueError(f"Unknown constellation_group '{constellation_group}'")

        raw = self.get_omm_records(constellation_group)
        if constellation_group == "resource":
            return select_leo_representative_slice(
                raw,
                target_count=min(limit, 24),
                priority_prefixes=("SENTINEL", "LANDSAT", "ALOS", "RESURS", "TERRA", "AQUA"),
            )
        leo = [r for r in raw if float(r.get("MEAN_MOTION", 0.0)) >= 11.0]
        return leo[:limit]

    def get_active_eonet_aois(
        self,
        limit: int = 20,
        auto_fetch: bool = False,
        http_client: httpx.Client | None = None,
    ) -> list[CrisisAOISpec]:
        if auto_fetch:
            now_utc = datetime.now(timezone.utc)
            age = self._live_age_seconds("eonet:open", now_utc)
            if age is None or age >= FEED_DEFAULT_TTL_SECONDS:
                owns = http_client is None
                client = (
                    http_client
                    if http_client is not None
                    else httpx.Client(timeout=20.0, follow_redirects=True)
                )
                try:
                    resp = client.get(EONET_OPEN_URL)
                    resp.raise_for_status()
                    aois = parse_eonet_events(resp.json())
                    self._store_eonet_aois(
                        aois,
                        now_utc,
                        source="live",
                        is_live=True,
                        source_url=EONET_OPEN_URL,
                        http_status=resp.status_code,
                        status="synced",
                    )
                except Exception:
                    pass
                finally:
                    if owns:
                        client.close()

        rows = self._conn.execute(
            "SELECT raw_json FROM eonet_events_cache ORDER BY event_date_utc DESC NULLS LAST LIMIT ?",
            [limit],
        ).fetchall()
        return [CrisisAOISpec.model_validate_json(row[0]) for row in rows]

    def get_active_eonet_disasters(
        self,
        limit: int = 20,
        auto_fetch: bool = False,
        http_client: httpx.Client | None = None,
    ) -> list[CrisisAOISpec]:
        return self.get_active_eonet_aois(limit=limit, auto_fetch=auto_fetch, http_client=http_client)

    def get_space_weather_series(self, auto_fetch: bool = False) -> list[SpaceWeatherPoint]:
        if auto_fetch:
            now_utc = datetime.now(timezone.utc)
            age = self._live_age_seconds("sw:latest", now_utc)
            if age is None or age >= FEED_DEFAULT_TTL_SECONDS:
                with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                    try:
                        kp_r = client.get(NOAA_KP_URL)
                        kp_r.raise_for_status()
                        f107_r = client.get(NOAA_F107_URL)
                        f107_r.raise_for_status()
                        pts = parse_noaa_swpc_feeds(kp_r.json(), f107_r.json())
                        self._store_space_weather(
                            "latest",
                            pts,
                            now_utc,
                            source="live",
                            is_live=True,
                            source_url=f"{NOAA_KP_URL} | {NOAA_F107_URL}",
                            http_status=kp_r.status_code,
                            status="synced",
                        )
                    except Exception:
                        pass

        rows = self._conn.execute(
            """
            SELECT timestamp_utc, kp, f107, sep_pfu
            FROM space_weather_cache
            WHERE series_key = 'latest'
            ORDER BY timestamp_utc
            """
        ).fetchall()
        return [
            SpaceWeatherPoint(
                timestamp_utc=_as_utc(row[0]),
                kp=float(row[1]),
                f107=float(row[2]),
                sep_pfu=float(row[3]),
            )
            for row in rows
        ]

    def get_may2024_storm_series(self) -> list[SpaceWeatherPoint]:
        rows = self._conn.execute(
            """
            SELECT timestamp_utc, kp, f107, sep_pfu
            FROM space_weather_cache
            WHERE series_key = 'may2024_storm'
            ORDER BY timestamp_utc
            """
        ).fetchall()
        return [
            SpaceWeatherPoint(
                timestamp_utc=_as_utc(row[0]),
                kp=float(row[1]),
                f107=float(row[2]),
                sep_pfu=float(row[3]),
            )
            for row in rows
        ]

    def get_site_weather(self, station_id: str) -> list[WeatherPoint]:
        rows = self._conn.execute(
            """
            SELECT timestamp_utc, cloud_cover_pct, cloud_low_pct, cloud_mid_pct,
                   cloud_high_pct, precipitation_mm_h, relative_humidity_pct, visibility_m
            FROM site_weather_cache
            WHERE station_id = ?
            ORDER BY timestamp_utc
            """,
            [station_id],
        ).fetchall()
        return [
            WeatherPoint(
                timestamp_utc=_as_utc(row[0]),
                cloud_cover_pct=float(row[1]),
                cloud_low_pct=float(row[2]),
                cloud_mid_pct=float(row[3]),
                cloud_high_pct=float(row[4]),
                precipitation_mm_h=float(row[5]),
                relative_humidity_pct=float(row[6]),
                visibility_m=float(row[7]) if row[7] is not None else None,
            )
            for row in rows
        ]

    def get_live_weather_for_point(
        self,
        lat_deg: float,
        lon_deg: float,
        point_id: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> list[WeatherPoint]:
        """Fetch and cache Open-Meteo 3-day hourly forecast for arbitrary coordinates (e.g. AOIs)."""
        key = point_id or f"point:{lat_deg:.3f},{lon_deg:.3f}"
        now_utc = datetime.now(timezone.utc)
        age = self._live_age_seconds(f"weather:{key}", now_utc)
        if age is None or age >= FEED_DEFAULT_TTL_SECONDS:
            url = (
                f"{OPEN_METEO_FORECAST_URL}?latitude={lat_deg}&longitude={lon_deg}"
                "&hourly=cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,"
                "precipitation,relative_humidity_2m,visibility&forecast_days=3&timezone=UTC"
            )
            owns = http_client is None
            client = (
                http_client
                if http_client is not None
                else httpx.Client(timeout=20.0, follow_redirects=True)
            )
            try:
                resp = client.get(url)
                resp.raise_for_status()
                pts = parse_open_meteo_hourly(resp.json())
                self._store_site_weather(
                    key,
                    pts,
                    now_utc,
                    source="live",
                    is_live=True,
                    source_url=url,
                    http_status=resp.status_code,
                    status="synced",
                    merge=False,
                )
            except Exception:
                pass
            finally:
                if owns:
                    client.close()
        return self.get_site_weather(key)

    def get_nasa_power_verification(self, station_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT date_str, allsky_sw_dwn, cloud_amt
            FROM nasa_power_cache
            WHERE station_id = ?
            ORDER BY date_str
            """,
            [station_id],
        ).fetchall()
        return [
            {
                "station_id": station_id,
                "date_str": str(row[0]),
                "allsky_sw_dwn": row[1],
                "cloud_amt": row[2],
            }
            for row in rows
        ]

    def update_satkit_space_weather(self) -> str:
        """Safely refresh ``satkit`` GFZ/SWPC/EOP tables when online."""
        try:
            satkit.utils.update_datafiles()
            return "updated"
        except Exception as exc:
            return f"skipped: {exc}"

    def get_api_lineage(self) -> dict[str, dict[str, Any]]:
        """Return exact source URLs, timestamps, HTTP statuses, and cache provenance."""
        rows = self._conn.execute(
            """
            SELECT cache_key, source_url, last_live_sync_utc, last_loaded_utc,
                   http_status, status, source
            FROM cache_meta
            ORDER BY cache_key
            """
        ).fetchall()
        lineage: dict[str, dict[str, Any]] = {}
        for row in rows:
            lineage[str(row[0])] = {
                "source_url": str(row[1]),
                "last_live_sync_utc": _as_utc(row[2]).isoformat() if row[2] is not None else None,
                "last_loaded_utc": _as_utc(row[3]).isoformat() if row[3] is not None else None,
                "http_status": int(row[4]) if row[4] is not None else None,
                "status": str(row[5]),
                "source": str(row[6]),
            }
        return lineage

    def sync_live_data(
        self,
        force: bool = False,
        http_client: httpx.Client | None = None,
        include_satkit_tables: bool = False,
    ) -> dict[str, str]:
        """Refresh all live API feeds into DuckDB respecting CelesTrak >= 7200s rate protection."""
        now_utc = datetime.now(timezone.utc)
        statuses: dict[str, str] = {}
        owns_client = http_client is None
        client = (
            http_client
            if http_client is not None
            else httpx.Client(timeout=30.0, follow_redirects=True)
        )
        try:
            # CelesTrak enforces >= 7200s TTL per group regardless of force.
            for group_key in CELESTRAK_GROUP_URLS:
                statuses[f"celestrak_{group_key}"] = self._sync_celestrak_group(
                    group_key, now_utc, client
                )

            noaa_age = self._live_age_seconds("sw:latest", now_utc)
            if not force and noaa_age is not None and noaa_age < FEED_DEFAULT_TTL_SECONDS:
                statuses["noaa_swpc"] = "skipped_ttl"
            else:
                try:
                    kp_resp = client.get(NOAA_KP_URL)
                    kp_resp.raise_for_status()
                    f107_resp = client.get(NOAA_F107_URL)
                    f107_resp.raise_for_status()
                    pts = parse_noaa_swpc_feeds(kp_resp.json(), f107_resp.json())
                    self._store_space_weather(
                        "latest",
                        pts,
                        now_utc,
                        source="live",
                        is_live=True,
                        source_url=f"{NOAA_KP_URL} | {NOAA_F107_URL}",
                        http_status=kp_resp.status_code,
                        status="synced",
                    )
                    statuses["noaa_swpc"] = "synced"
                except Exception as exc:
                    statuses["noaa_swpc"] = f"error: {exc}"

            donki_age = self._live_age_seconds("sw:may2024_storm", now_utc)
            if not force and donki_age is not None and donki_age < FEED_DEFAULT_TTL_SECONDS:
                statuses["donki_may2024"] = "skipped_ttl"
            else:
                try:
                    gst_resp = client.get(DONKI_GST_MAY2024_URL)
                    gst_resp.raise_for_status()
                    sep_resp = client.get(DONKI_SEP_MAY2024_URL)
                    sep_resp.raise_for_status()
                    storm_pts = parse_donki_may2024_storm(gst_resp.json(), sep_resp.json())
                    self._store_space_weather(
                        "may2024_storm",
                        storm_pts,
                        now_utc,
                        source="live",
                        is_live=True,
                        source_url=f"{DONKI_GST_MAY2024_URL} | {DONKI_SEP_MAY2024_URL}",
                        http_status=gst_resp.status_code,
                        status="synced",
                    )
                    statuses["donki_may2024"] = "synced"
                except Exception as exc:
                    statuses["donki_may2024"] = f"error: {exc}"

            eonet_age = self._live_age_seconds("eonet:open", now_utc)
            if not force and eonet_age is not None and eonet_age < FEED_DEFAULT_TTL_SECONDS:
                statuses["nasa_eonet"] = "skipped_ttl"
            else:
                try:
                    eonet_resp = client.get(EONET_OPEN_URL)
                    eonet_resp.raise_for_status()
                    aois = parse_eonet_events(eonet_resp.json())
                    self._store_eonet_aois(
                        aois,
                        now_utc,
                        source="live",
                        is_live=True,
                        source_url=EONET_OPEN_URL,
                        http_status=eonet_resp.status_code,
                        status="synced",
                    )
                    statuses["nasa_eonet"] = "synced"
                except Exception as exc:
                    statuses["nasa_eonet"] = f"error: {exc}"

            for st in DEFAULT_OGS_STATIONS:
                w_age = self._live_age_seconds(f"weather:{st.id}", now_utc)
                if not force and w_age is not None and w_age < FEED_DEFAULT_TTL_SECONDS:
                    statuses[f"open_meteo:{st.id}"] = "skipped_ttl"
                else:
                    try:
                        arch_url = (
                            f"{OPEN_METEO_ARCHIVE_URL}?latitude={st.lat_deg}&longitude={st.lon_deg}"
                            "&start_date=2024-05-10&end_date=2024-05-14"
                            "&hourly=cloud_cover,cloud_cover_low,cloud_cover_mid,"
                            "cloud_cover_high,precipitation,relative_humidity_2m,visibility"
                            "&timezone=UTC"
                        )
                        fc_url = (
                            f"{OPEN_METEO_FORECAST_URL}?latitude={st.lat_deg}&longitude={st.lon_deg}"
                            "&hourly=cloud_cover,cloud_cover_low,cloud_cover_mid,"
                            "cloud_cover_high,precipitation,relative_humidity_2m,visibility"
                            "&forecast_days=3&timezone=UTC"
                        )
                        arch_resp = client.get(arch_url)
                        arch_resp.raise_for_status()
                        fc_resp = client.get(fc_url)
                        fc_resp.raise_for_status()
                        combined = parse_open_meteo_hourly(arch_resp.json()) + parse_open_meteo_hourly(
                            fc_resp.json()
                        )
                        dedup = {pt.timestamp_utc: pt for pt in combined}
                        pts = [dedup[ts] for ts in sorted(dedup)]
                        self._store_site_weather(
                            st.id,
                            pts,
                            now_utc,
                            source="live",
                            is_live=True,
                            source_url=f"{arch_url} | {fc_url}",
                            http_status=fc_resp.status_code,
                            status="synced",
                        )
                        statuses[f"open_meteo:{st.id}"] = "synced"
                    except Exception as exc:
                        statuses[f"open_meteo:{st.id}"] = f"error: {exc}"

                p_age = self._live_age_seconds(f"nasa_power:{st.id}", now_utc)
                if not force and p_age is not None and p_age < FEED_DEFAULT_TTL_SECONDS:
                    statuses[f"nasa_power:{st.id}"] = "skipped_ttl"
                else:
                    try:
                        pwr_url = (
                            f"{NASA_POWER_DAILY_URL}?parameters=ALLSKY_SFC_SW_DWN,CLOUD_AMT"
                            f"&community=RE&longitude={st.lon_deg}&latitude={st.lat_deg}"
                            "&start=20240510&end=20240514&format=JSON"
                        )
                        p_resp = client.get(pwr_url)
                        p_resp.raise_for_status()
                        p_rows = parse_nasa_power_daily(st.id, p_resp.json())
                        self._store_nasa_power(
                            st.id,
                            p_rows,
                            now_utc,
                            source="live",
                            is_live=True,
                            source_url=pwr_url,
                            http_status=p_resp.status_code,
                            status="synced",
                        )
                        statuses[f"nasa_power:{st.id}"] = "synced"
                    except Exception as exc:
                        statuses[f"nasa_power:{st.id}"] = f"error: {exc}"

            if include_satkit_tables:
                statuses["satkit_space_weather"] = self.update_satkit_space_weather()
        finally:
            if owns_client:
                client.close()
        return statuses
