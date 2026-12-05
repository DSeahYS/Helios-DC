from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import psycopg
from psycopg.types.json import Jsonb
from supabase import Client, create_client

from helios_dc.cache import (
    CELESTRAK_GROUP_URLS,
    DEFAULT_OGS_STATIONS,
    HeliosDataCache,
    _parse_iso_utc,
)
from helios_dc.config import SupabaseSettings, redact_secret_text
from helios_dc.models import CrisisAOISpec, SpaceWeatherPoint, WeatherPoint

DEFAULT_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "0001_helios_dc_schema.sql"
)

_SCHEMA_TABLES: tuple[str, ...] = (
    "omm_catalog_cache",
    "space_weather_observations",
    "site_weather_hourly",
    "eonet_disaster_events",
    "simulation_runs",
    "emergency_triage_alerts",
)


def _parse_optional_epoch(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return _parse_iso_utc(str(raw))
    except Exception:
        return None


def _alert_to_dict(alert: Any) -> dict[str, Any]:
    if hasattr(alert, "model_dump"):
        return dict(alert.model_dump(mode="json"))
    return dict(alert)


class SupabaseStore:
    """PostgreSQL + PostgREST persistence layer with graceful offline/unconfigured fallback."""

    def __init__(self, settings: SupabaseSettings | None = None) -> None:
        self.settings = settings if settings is not None else SupabaseSettings.from_env()
        self._rest_client: Client | None = None

    def _get_dsn(self) -> str | None:
        return self.settings.resolve_database_url()

    def _get_rest_client(self) -> Client | None:
        url = self.settings.supabase_url.strip()
        key = self.settings.publishable_key.strip()
        if not url or not key:
            return None
        if self._rest_client is None:
            self._rest_client = create_client(url, key)
        return self._rest_client

    def _pg_connect(self) -> psycopg.Connection[Any]:
        dsn = self._get_dsn()
        if not dsn:
            raise RuntimeError("PostgreSQL DSN is not configured")
        return psycopg.connect(dsn, connect_timeout=8, prepare_threshold=None)

    def status(self) -> dict[str, Any]:
        """Inspect PostgreSQL and PostgREST connectivity without exposing credentials."""
        base = self.settings.redacted_status()
        postgres_connected = False
        rest_connected = False
        table_counts: dict[str, int] = {}
        errors: list[str] = []

        dsn = self._get_dsn()
        if dsn:
            try:
                with self._pg_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT 1")
                        postgres_connected = True
                        for tbl in _SCHEMA_TABLES:
                            cur.execute(
                                "SELECT to_regclass(%s) IS NOT NULL",
                                (f"public.{tbl}",),
                            )
                            exists_row = cur.fetchone()
                            if exists_row and exists_row[0]:
                                cur.execute(f"SELECT COUNT(*) FROM public.{tbl}")
                                cnt_row = cur.fetchone()
                                table_counts[tbl] = int(cnt_row[0]) if cnt_row else 0
            except Exception as exc:
                errors.append(redact_secret_text(f"postgres: {exc}", self.settings))

        rest_client = self._get_rest_client()
        if rest_client is not None:
            try:
                rest_client.table("simulation_runs").select("run_id").limit(1).execute()
                rest_connected = True
            except Exception as exc:
                errors.append(redact_secret_text(f"rest: {exc}", self.settings))

        return {
            **base,
            "connected": postgres_connected or rest_connected,
            "postgres_connected": postgres_connected,
            "rest_connected": rest_connected,
            "table_counts": table_counts or None,
            "error": "; ".join(errors) if errors else None,
        }

    def apply_migrations(self, migration_path: Path | str | None = None) -> dict[str, Any]:
        """Execute idempotent SQL DDL migration against PostgreSQL."""
        path = Path(migration_path) if migration_path is not None else DEFAULT_MIGRATION_PATH
        if not path.exists():
            raise FileNotFoundError(f"Migration file not found: {path}")
        if not self._get_dsn():
            return {"applied": False, "reason": "database_url_missing", "migration_path": str(path)}

        sql = path.read_text(encoding="utf-8")
        with self._pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()
        return {"applied": True, "migration_path": str(path)}

    def upsert_omm_batch(
        self,
        group_key: str,
        records: list[dict[str, Any]],
        source_url: str | None = None,
    ) -> int:
        if not records:
            return 0
        now_utc = datetime.now(timezone.utc)
        dedup: dict[int, dict[str, Any]] = {}
        for rec in records:
            nid = int(rec.get("NORAD_CAT_ID", 0))
            dedup[nid] = rec
        items = list(dedup.items())

        if self._get_dsn():
            rows = [
                (
                    group_key,
                    nid,
                    str(rec.get("OBJECT_NAME", "UNKNOWN")),
                    _parse_optional_epoch(rec.get("EPOCH")),
                    Jsonb(rec),
                    source_url,
                    now_utc,
                )
                for nid, rec in items
            ]
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO public.omm_catalog_cache (
                            group_key, norad_cat_id, object_name, epoch_utc,
                            omm_json, source_url, fetched_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (group_key, norad_cat_id) DO UPDATE SET
                            object_name = EXCLUDED.object_name,
                            epoch_utc = EXCLUDED.epoch_utc,
                            omm_json = EXCLUDED.omm_json,
                            source_url = EXCLUDED.source_url,
                            fetched_at = EXCLUDED.fetched_at
                        """,
                        rows,
                    )
                conn.commit()
            return len(rows)

        rest = self._get_rest_client()
        if rest is not None:
            payload = [
                {
                    "group_key": group_key,
                    "norad_cat_id": nid,
                    "object_name": str(rec.get("OBJECT_NAME", "UNKNOWN")),
                    "epoch_utc": ep.isoformat() if (ep := _parse_optional_epoch(rec.get("EPOCH"))) else None,
                    "omm_json": rec,
                    "source_url": source_url,
                    "fetched_at": now_utc.isoformat(),
                }
                for nid, rec in items
            ]
            rest.table("omm_catalog_cache").upsert(
                payload, on_conflict="group_key,norad_cat_id"
            ).execute()
            return len(payload)
        return 0

    def upsert_space_weather(self, points: list[SpaceWeatherPoint], source: str) -> int:
        if not points:
            return 0
        now_utc = datetime.now(timezone.utc)
        dedup = {pt.timestamp_utc: pt for pt in points}
        sorted_pts = [dedup[ts] for ts in sorted(dedup)]

        if self._get_dsn():
            rows = [
                (
                    pt.timestamp_utc,
                    source,
                    pt.kp,
                    pt.f107,
                    pt.sep_pfu,
                    Jsonb(pt.model_dump(mode="json")),
                    now_utc,
                )
                for pt in sorted_pts
            ]
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO public.space_weather_observations (
                            obs_time_utc, source, kp, f107, sep_pfu, raw_json, fetched_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (source, obs_time_utc) DO UPDATE SET
                            kp = EXCLUDED.kp,
                            f107 = EXCLUDED.f107,
                            sep_pfu = EXCLUDED.sep_pfu,
                            raw_json = EXCLUDED.raw_json,
                            fetched_at = EXCLUDED.fetched_at
                        """,
                        rows,
                    )
                conn.commit()
            return len(rows)

        rest = self._get_rest_client()
        if rest is not None:
            payload = [
                {
                    "obs_time_utc": pt.timestamp_utc.isoformat(),
                    "source": source,
                    "kp": pt.kp,
                    "f107": pt.f107,
                    "sep_pfu": pt.sep_pfu,
                    "raw_json": pt.model_dump(mode="json"),
                    "fetched_at": now_utc.isoformat(),
                }
                for pt in sorted_pts
            ]
            rest.table("space_weather_observations").upsert(
                payload, on_conflict="source,obs_time_utc"
            ).execute()
            return len(payload)
        return 0

    def upsert_site_weather(
        self,
        site_id: str,
        points: list[WeatherPoint],
        source: str = "open_meteo",
    ) -> int:
        if not points:
            return 0
        now_utc = datetime.now(timezone.utc)
        dedup = {pt.timestamp_utc: pt for pt in points}
        sorted_pts = [dedup[ts] for ts in sorted(dedup)]

        if self._get_dsn():
            rows = [
                (
                    site_id,
                    pt.timestamp_utc,
                    source,
                    pt.cloud_cover_pct,
                    pt.cloud_low_pct,
                    pt.cloud_mid_pct,
                    pt.cloud_high_pct,
                    pt.precipitation_mm_h,
                    pt.visibility_m,
                    now_utc,
                )
                for pt in sorted_pts
            ]
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO public.site_weather_hourly (
                            site_id, obs_time_utc, source, cloud_cover_pct, cloud_low_pct,
                            cloud_mid_pct, cloud_high_pct, precipitation_mm_h, visibility_m, fetched_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (site_id, obs_time_utc, source) DO UPDATE SET
                            cloud_cover_pct = EXCLUDED.cloud_cover_pct,
                            cloud_low_pct = EXCLUDED.cloud_low_pct,
                            cloud_mid_pct = EXCLUDED.cloud_mid_pct,
                            cloud_high_pct = EXCLUDED.cloud_high_pct,
                            precipitation_mm_h = EXCLUDED.precipitation_mm_h,
                            visibility_m = EXCLUDED.visibility_m,
                            fetched_at = EXCLUDED.fetched_at
                        """,
                        rows,
                    )
                conn.commit()
            return len(rows)

        rest = self._get_rest_client()
        if rest is not None:
            payload = [
                {
                    "site_id": site_id,
                    "obs_time_utc": pt.timestamp_utc.isoformat(),
                    "source": source,
                    "cloud_cover_pct": pt.cloud_cover_pct,
                    "cloud_low_pct": pt.cloud_low_pct,
                    "cloud_mid_pct": pt.cloud_mid_pct,
                    "cloud_high_pct": pt.cloud_high_pct,
                    "precipitation_mm_h": pt.precipitation_mm_h,
                    "visibility_m": pt.visibility_m,
                    "fetched_at": now_utc.isoformat(),
                }
                for pt in sorted_pts
            ]
            rest.table("site_weather_hourly").upsert(
                payload, on_conflict="site_id,obs_time_utc,source"
            ).execute()
            return len(payload)
        return 0

    def upsert_eonet_events(self, aois: list[CrisisAOISpec]) -> int:
        if not aois:
            return 0
        now_utc = datetime.now(timezone.utc)
        dedup = {aoi.id: aoi for aoi in aois}
        items = list(dedup.values())

        if self._get_dsn():
            rows = [
                (
                    aoi.id,
                    aoi.name,
                    aoi.category,
                    aoi.lat_deg,
                    aoi.lon_deg,
                    aoi.event_date_utc,
                    Jsonb(aoi.model_dump(mode="json")),
                    now_utc,
                )
                for aoi in items
            ]
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO public.eonet_disaster_events (
                            eonet_id, title, category, lat_deg, lon_deg,
                            event_time_utc, raw_json, fetched_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (eonet_id) DO UPDATE SET
                            title = EXCLUDED.title,
                            category = EXCLUDED.category,
                            lat_deg = EXCLUDED.lat_deg,
                            lon_deg = EXCLUDED.lon_deg,
                            event_time_utc = EXCLUDED.event_time_utc,
                            raw_json = EXCLUDED.raw_json,
                            fetched_at = EXCLUDED.fetched_at
                        """,
                        rows,
                    )
                conn.commit()
            return len(rows)

        rest = self._get_rest_client()
        if rest is not None:
            payload = [
                {
                    "eonet_id": aoi.id,
                    "title": aoi.name,
                    "category": aoi.category,
                    "lat_deg": aoi.lat_deg,
                    "lon_deg": aoi.lon_deg,
                    "event_time_utc": aoi.event_date_utc.isoformat() if aoi.event_date_utc else None,
                    "raw_json": aoi.model_dump(mode="json"),
                    "fetched_at": now_utc.isoformat(),
                }
                for aoi in items
            ]
            rest.table("eonet_disaster_events").upsert(payload, on_conflict="eonet_id").execute()
            return len(payload)
        return 0

    def save_simulation_run(
        self,
        bundle_dict: dict[str, Any],
        summary_dict: dict[str, Any],
        run_id: str | None = None,
    ) -> str:
        rid = run_id or str(uuid.uuid4())
        scenario_id = str(summary_dict.get("scenario_id") or bundle_dict.get("summary", {}).get("scenario_id") or "unknown")
        config_sha256 = str(bundle_dict.get("config_sha256") or "")

        if self._get_dsn():
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.simulation_runs (
                            run_id, scenario_id, config_sha256, summary_json, provenance_json
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (run_id) DO UPDATE SET
                            scenario_id = EXCLUDED.scenario_id,
                            config_sha256 = EXCLUDED.config_sha256,
                            summary_json = EXCLUDED.summary_json,
                            provenance_json = EXCLUDED.provenance_json
                        """,
                        (rid, scenario_id, config_sha256, Jsonb(summary_dict), Jsonb(bundle_dict)),
                    )
                conn.commit()
            return rid

        rest = self._get_rest_client()
        if rest is not None:
            rest.table("simulation_runs").upsert(
                {
                    "run_id": rid,
                    "scenario_id": scenario_id,
                    "config_sha256": config_sha256,
                    "summary_json": summary_dict,
                    "provenance_json": bundle_dict,
                },
                on_conflict="run_id",
            ).execute()
            return rid
        return rid

    def list_simulation_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        if self._get_dsn():
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT run_id::text, scenario_id, config_sha256, summary_json,
                               provenance_json, created_at
                        FROM public.simulation_runs
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (limit,),
                    )
                    rows = cur.fetchall()
            return [
                {
                    "run_id": r[0],
                    "scenario_id": r[1],
                    "config_sha256": r[2],
                    "summary_json": r[3] if isinstance(r[3], dict) else json.loads(r[3]),
                    "provenance_json": r[4] if isinstance(r[4], dict) else json.loads(r[4]),
                    "created_at": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
                }
                for r in rows
            ]

        rest = self._get_rest_client()
        if rest is not None:
            resp = (
                rest.table("simulation_runs")
                .select("run_id,scenario_id,config_sha256,summary_json,provenance_json,created_at")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return list(resp.data or [])
        return []

    def save_triage_alerts(self, alerts: Sequence[Any]) -> int:
        if not alerts:
            return 0
        normalized = [_alert_to_dict(a) for a in alerts]
        dedup: dict[str, dict[str, Any]] = {}
        for item in normalized:
            aid = str(item.get("alert_id") or uuid.uuid4())
            item["alert_id"] = aid
            dedup[aid] = item
        items = list(dedup.values())

        if self._get_dsn():
            rows = [
                (
                    a["alert_id"],
                    str(a["eonet_id"]),
                    str(a["disaster_title"]),
                    str(a["satellite_name"]),
                    int(a["norad_cat_id"]),
                    float(a["latency_minutes"]),
                    float(a["raw_latency_minutes"]),
                    float(a["bandwidth_saved_pct"]),
                    str(a["ed25519_pubkey"]),
                    str(a["payload_sha256"]),
                    str(a["signature_hex"]),
                    bool(a["verified"]),
                )
                for a in items
            ]
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO public.emergency_triage_alerts (
                            alert_id, eonet_id, disaster_title, satellite_name, norad_cat_id,
                            latency_minutes, raw_latency_minutes, bandwidth_saved_pct,
                            ed25519_pubkey, payload_sha256, signature_hex, verified
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (alert_id) DO UPDATE SET
                            verified = EXCLUDED.verified,
                            latency_minutes = EXCLUDED.latency_minutes,
                            raw_latency_minutes = EXCLUDED.raw_latency_minutes
                        """,
                        rows,
                    )
                conn.commit()
            return len(rows)

        rest = self._get_rest_client()
        if rest is not None:
            payload = [
                {
                    "alert_id": a["alert_id"],
                    "eonet_id": str(a["eonet_id"]),
                    "disaster_title": str(a["disaster_title"]),
                    "satellite_name": str(a["satellite_name"]),
                    "norad_cat_id": int(a["norad_cat_id"]),
                    "latency_minutes": float(a["latency_minutes"]),
                    "raw_latency_minutes": float(a["raw_latency_minutes"]),
                    "bandwidth_saved_pct": float(a["bandwidth_saved_pct"]),
                    "ed25519_pubkey": str(a["ed25519_pubkey"]),
                    "payload_sha256": str(a["payload_sha256"]),
                    "signature_hex": str(a["signature_hex"]),
                    "verified": bool(a["verified"]),
                }
                for a in items
            ]
            rest.table("emergency_triage_alerts").upsert(payload, on_conflict="alert_id").execute()
            return len(payload)
        return 0

    def list_triage_alerts(self, limit: int = 50) -> list[dict[str, Any]]:
        if self._get_dsn():
            with self._pg_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT alert_id::text, eonet_id, disaster_title, satellite_name,
                               norad_cat_id, latency_minutes, raw_latency_minutes,
                               bandwidth_saved_pct, ed25519_pubkey, payload_sha256,
                               signature_hex, verified, created_at
                        FROM public.emergency_triage_alerts
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (limit,),
                    )
                    rows = cur.fetchall()
            return [
                {
                    "alert_id": r[0],
                    "eonet_id": r[1],
                    "disaster_title": r[2],
                    "satellite_name": r[3],
                    "norad_cat_id": int(r[4]),
                    "latency_minutes": float(r[5]),
                    "raw_latency_minutes": float(r[6]),
                    "bandwidth_saved_pct": float(r[7]),
                    "ed25519_pubkey": r[8],
                    "payload_sha256": r[9],
                    "signature_hex": r[10],
                    "verified": bool(r[11]),
                    "created_at": r[12].isoformat() if hasattr(r[12], "isoformat") else str(r[12]),
                }
                for r in rows
            ]

        rest = self._get_rest_client()
        if rest is not None:
            resp = (
                rest.table("emergency_triage_alerts")
                .select(
                    "alert_id,eonet_id,disaster_title,satellite_name,norad_cat_id,"
                    "latency_minutes,raw_latency_minutes,bandwidth_saved_pct,"
                    "ed25519_pubkey,payload_sha256,signature_hex,verified,created_at"
                )
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return list(resp.data or [])
        return []


def sync_cache_to_supabase(cache: HeliosDataCache, store: SupabaseStore) -> dict[str, Any]:
    """Mirror DuckDB cached feeds (OMM, space weather, site weather, EONET) to Supabase."""
    conn_status = store.status()
    if not conn_status.get("connected"):
        return {
            "synced": False,
            "reason": "supabase_not_connected",
            "status": conn_status,
        }

    omm_counts: dict[str, int] = {}
    for group_key, url in CELESTRAK_GROUP_URLS.items():
        records = cache.get_omm_records(group_key)
        omm_counts[group_key] = store.upsert_omm_batch(group_key, records, source_url=url)

    sw_counts = {
        "noaa_swpc_latest": store.upsert_space_weather(
            cache.get_space_weather_series(), source="noaa_swpc_latest"
        ),
        "donki_may2024": store.upsert_space_weather(
            cache.get_may2024_storm_series(), source="donki_may2024"
        ),
    }

    site_counts: dict[str, int] = {}
    for st in DEFAULT_OGS_STATIONS:
        site_counts[st.id] = store.upsert_site_weather(
            st.id, cache.get_site_weather(st.id), source="open_meteo"
        )

    eonet_count = store.upsert_eonet_events(cache.get_active_eonet_aois(limit=50))

    return {
        "synced": True,
        "omm_counts": omm_counts,
        "space_weather_counts": sw_counts,
        "site_weather_counts": site_counts,
        "eonet_count": eonet_count,
    }
