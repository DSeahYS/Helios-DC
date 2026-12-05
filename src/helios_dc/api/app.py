from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from helios_dc import __version__
from helios_dc.cache import (
    CELESTRAK_GROUP_URLS,
    DEFAULT_OGS_STATIONS,
    HeliosDataCache,
    _parse_iso_utc,
)
from helios_dc.config import redact_secret_text
from helios_dc.entity_catalog import (
    CONSTELLATION_CATALOG,
    describe_ground_station,
    describe_satellite_omm,
)
from helios_dc.mdao.economics import (
    evaluate_orbital_vs_terrestrial,
    run_pareto_optimization,
    run_sobol_sensitivity,
)
from helios_dc.ops.daylight_migration import run_daylight_migration
from helios_dc.ops.planetary_triage import run_planetary_triage
from helios_dc.ops.storm_risk import run_storm_risk_analysis
from helios_dc.physics.coupled_runner import run_coupled_simulation
from helios_dc.physics.orbit import synthesize_walker_omm
from helios_dc.scenarios.presets import PRESETS, build_simulation_config
from helios_dc.supabase_store import SupabaseStore, sync_cache_to_supabase

WEB_DIST_DIR = Path(__file__).resolve().parents[3] / "web" / "dist"


class SimulateRequest(BaseModel):
    preset_id: str = "tanager-eonet-triage"
    launch_cost_usd_per_kg: float = Field(default=2500.0, gt=0.0)
    grid_delay_months: float = Field(default=61.0, ge=0.0)
    constellation_group: str | None = None


class TriageRequest(BaseModel):
    duration_minutes: float = Field(default=180.0, gt=0.0, le=1440.0)


class MigrationRequest(BaseModel):
    duration_minutes: float = Field(default=120.0, gt=0.0, le=1440.0)


class StormRequest(BaseModel):
    mode: Literal["may2024_g5", "live_current"] = "may2024_g5"
    n_mc: int = Field(default=300, ge=100, le=5000)


class MdaoRequest(BaseModel):
    n_samples: int = Field(default=64, ge=8, le=1024)
    pop_size: int = Field(default=24, ge=8, le=200)
    n_gen: int = Field(default=15, ge=5, le=200)


class CacheSyncRequest(BaseModel):
    force: bool = False


app = FastAPI(
    title="Helios-DC Orbital Workbench API",
    version=__version__,
    description="Coupled orbital compute physics, emergency edge-triage, space-weather risk, and MDAO API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def get_health() -> dict[str, Any]:
    """Return service health, redacted Supabase status, and DuckDB API lineage."""
    store = SupabaseStore()
    with HeliosDataCache() as cache:
        lineage = cache.get_api_lineage()
    return {
        "status": "ok",
        "version": __version__,
        "supabase": store.status(),
        "api_lineage": lineage,
    }


@app.get("/api/presets")
def get_presets() -> list[dict[str, Any]]:
    """Return available real-data benchmark simulation presets."""
    return [preset.model_dump(mode="json") for preset in PRESETS.values()]


@app.get("/api/constellations")
def get_constellations() -> list[dict[str, Any]]:
    """Return supported real OMM constellation groups with live cached satellite counts."""
    with HeliosDataCache() as cache:
        catalog: list[dict[str, Any]] = []
        for entry in CONSTELLATION_CATALOG:
            cid = str(entry["id"])
            if cid == "scenario-default":
                sat_count = 16
            elif cid == "all-active-mix":
                sat_count = len(cache.get_constellation_omms("all-active-mix", limit=28))
            else:
                sat_count = len(cache.get_omm_records(cid))
            catalog.append({**entry, "sat_count": sat_count})
    return catalog


@app.get("/api/live-feeds")
def get_live_feeds() -> dict[str, Any]:
    """Return real active EONET disasters, NOAA SWPC Kp/F10.7, CelesTrak OMMs, and OGS weather."""
    with HeliosDataCache() as cache:
        aois = [aoi.model_dump(mode="json") for aoi in cache.get_active_eonet_aois(limit=20)]
        sw_series = cache.get_space_weather_series()
        latest_sw = sw_series[-1].model_dump(mode="json") if sw_series else None

        celestrak_omm: dict[str, dict[str, Any]] = {}
        for group_key in CELESTRAK_GROUP_URLS:
            recs = cache.get_omm_records(group_key)
            epochs = [str(r["EPOCH"]) for r in recs if r.get("EPOCH")]
            celestrak_omm[group_key] = {
                "count": len(recs),
                "latest_epoch_utc": max(epochs) if epochs else None,
                "sample_names": [str(r.get("OBJECT_NAME", "UNKNOWN")) for r in recs[:5]],
            }

        ogs_stations: list[dict[str, Any]] = []
        for st in DEFAULT_OGS_STATIONS:
            wx_pts = cache.get_site_weather(st.id)
            latest_wx = wx_pts[-1].model_dump(mode="json") if wx_pts else None
            ogs_stations.append(
                {
                    **st.model_dump(mode="json"),
                    "latest_weather": latest_wx,
                }
            )

        lineage = cache.get_api_lineage()

    return {
        "eonet_disasters": aois,
        "noaa_space_weather": {
            "latest": latest_sw,
            "series": [pt.model_dump(mode="json") for pt in sw_series[-48:]],
        },
        "celestrak_omm": celestrak_omm,
        "ogs_stations": ogs_stations,
        "api_lineage": lineage,
    }


@app.post("/api/simulate")
def post_simulate(
    req: SimulateRequest = Body(default_factory=SimulateRequest),
) -> dict[str, Any]:
    """Run coupled physics simulation and techno-economic comparison for a preset."""
    if req.preset_id not in PRESETS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown preset_id '{req.preset_id}'. Available: {sorted(PRESETS)}",
        )

    valid_groups = {str(c["id"]) for c in CONSTELLATION_CATALOG}
    active_group = req.constellation_group or "scenario-default"
    if active_group not in valid_groups:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown constellation_group '{active_group}'. Available: {sorted(valid_groups)}",
        )

    store = SupabaseStore()
    with HeliosDataCache() as cache:
        config = build_simulation_config(req.preset_id, cache=cache)
        if active_group != "scenario-default":
            omms = cache.get_constellation_omms(active_group, limit=28)
            if not omms:
                raise HTTPException(
                    status_code=404,
                    detail=f"No OMM records available for constellation_group '{active_group}'",
                )
            start_utc = max(_parse_iso_utc(str(r["EPOCH"])) for r in omms)
            config = config.model_copy(
                update={
                    "omm_records": omms,
                    "start_utc": start_utc,
                }
            )
        telemetry, summary, provenance = run_coupled_simulation(config, cache=cache)

    effective_omms = (
        config.omm_records
        if config.omm_records
        else synthesize_walker_omm(config.shell, config.start_utc)
    )
    sat_metadata = [
        describe_satellite_omm(omm, active_group, config.satellite) for omm in effective_omms
    ]
    station_metadata = {st.id: describe_ground_station(st) for st in config.stations}

    econ = evaluate_orbital_vs_terrestrial(
        summary=summary,
        satellite=config.satellite,
        launch_cost_usd_per_kg=req.launch_cost_usd_per_kg,
        grid_delay_months=req.grid_delay_months,
        workload_gamma_bits_per_j=config.workload_gamma_bits_per_j,
    )

    summary_dict = summary.model_dump(mode="json")
    prov_dict = provenance.model_dump(mode="json")

    supabase_saved = False
    if store.status().get("connected"):
        store.save_simulation_run(prov_dict, summary_dict)
        supabase_saved = True

    return {
        "constellation_group": active_group,
        "summary": summary_dict,
        "provenance": prov_dict,
        "economics": econ.model_dump(mode="json"),
        "stations": [st.model_dump(mode="json") for st in config.stations],
        "station_metadata": station_metadata,
        "sat_metadata": sat_metadata,
        "aois": [aoi.model_dump(mode="json") for aoi in config.aois],
        "telemetry": [step.model_dump(mode="json") for step in telemetry],
        "supabase_saved": supabase_saved,
    }


@app.post("/api/ops/triage")
def post_ops_triage(
    req: TriageRequest = Body(default_factory=TriageRequest),
) -> dict[str, Any]:
    """Run real CelesTrak + NASA EONET planetary emergency edge-triage solver."""
    store = SupabaseStore()
    with HeliosDataCache() as cache:
        report = run_planetary_triage(
            cache=cache,
            store=store,
            duration_minutes=req.duration_minutes,
        )
    return report.model_dump(mode="json")


@app.post("/api/ops/migration")
def post_ops_migration(
    req: MigrationRequest = Body(default_factory=MigrationRequest),
) -> dict[str, Any]:
    """Run daylight compute live-migration solver on real 24-sat Starlink slice."""
    with HeliosDataCache() as cache:
        report = run_daylight_migration(
            cache=cache,
            duration_minutes=req.duration_minutes,
        )
    return report.model_dump(mode="json")


@app.post("/api/ops/storm")
def post_ops_storm(
    req: StormRequest = Body(default_factory=StormRequest),
) -> dict[str, Any]:
    """Run May 2024 G5 superstorm replay or live space-weather risk model."""
    with HeliosDataCache() as cache:
        report = run_storm_risk_analysis(
            cache=cache,
            mode=req.mode,
            n_mc=req.n_mc,
        )
    return report.model_dump(mode="json")


@app.post("/api/mdao/analyze")
def post_mdao_analyze(
    req: MdaoRequest = Body(default_factory=MdaoRequest),
) -> dict[str, Any]:
    """Run SALib Sobol variance decomposition and pymoo NSGA-II Pareto optimization."""
    sobol = run_sobol_sensitivity(n_samples=req.n_samples)
    pareto = run_pareto_optimization(pop_size=req.pop_size, n_gen=req.n_gen)
    return {
        "sobol": sobol.model_dump(mode="json"),
        "pareto": pareto.model_dump(mode="json"),
    }


@app.post("/api/cache/sync")
def post_cache_sync(
    req: CacheSyncRequest = Body(default_factory=CacheSyncRequest),
) -> dict[str, Any]:
    """Refresh live API feeds into DuckDB and sync to Supabase if connected."""
    store = SupabaseStore()
    with HeliosDataCache() as cache:
        feed_statuses = cache.sync_live_data(force=req.force)
        lineage = cache.get_api_lineage()
        sb_sync = sync_cache_to_supabase(cache, store)
    sanitized_feeds = {
        k: redact_secret_text(str(v), store.settings) for k, v in feed_statuses.items()
    }
    return {
        "feed_statuses": sanitized_feeds,
        "supabase_sync": sb_sync,
        "api_lineage": lineage,
    }


@app.post("/api/db/migrate")
def post_db_migrate() -> dict[str, Any]:
    """Apply Supabase SQL migrations and mirror cached DuckDB feeds."""
    store = SupabaseStore()
    status = store.status()
    if not status.get("has_url") or not status.get("has_database_url"):
        return {
            "applied": False,
            "reason": "supabase_unconfigured",
            "supabase": status,
        }
    try:
        mig_res = store.apply_migrations()
    except Exception as exc:
        return {
            "applied": False,
            "reason": redact_secret_text(str(exc), store.settings),
            "supabase": store.status(),
        }
    with HeliosDataCache() as cache:
        sync_res = sync_cache_to_supabase(cache, store)
    return {
        "applied": bool(mig_res.get("applied")),
        "migration": mig_res,
        "supabase_sync": sync_res,
        "supabase": store.status(),
    }


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
        '<rect width="16" height="16" fill="#0B0D10"/>'
        '<circle cx="8" cy="8" r="5" fill="none" stroke="#3B82F6" stroke-width="1.5"/>'
        '<circle cx="8" cy="8" r="1.5" fill="#22C55E"/>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


if WEB_DIST_DIR.exists():
    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    cesium_dir = WEB_DIST_DIR / "cesium"
    if cesium_dir.exists():
        app.mount("/cesium", StaticFiles(directory=str(cesium_dir)), name="cesium-assets")

    @app.get("/default_bundle.json", include_in_schema=False)
    def serve_default_bundle() -> FileResponse:
        bundle_path = WEB_DIST_DIR / "default_bundle.json"
        if not bundle_path.exists():
            raise HTTPException(status_code=404, detail="default_bundle.json not found")
        return FileResponse(str(bundle_path))

    @app.get("/", include_in_schema=False)
    def serve_spa_root() -> FileResponse:
        return FileResponse(str(WEB_DIST_DIR / "index.html"))
