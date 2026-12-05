from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from helios_dc.api.app import app
from helios_dc.cli import app as cli_app


def _assert_no_secrets_leaked(payload_text: str) -> None:
    forbidden = ["synthetic-secret-pw-9999", "postgresql://", "postgres://"]
    env_pw = os.environ.get("SUPABASE_DB_PASSWORD", "").strip()
    if env_pw:
        forbidden.append(env_pw)
    for token in forbidden:
        assert token not in payload_text, "Secret credential leaked in output"


def test_api_health_presets_and_live_feeds() -> None:
    client = TestClient(app)

    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    _assert_no_secrets_leaked(health_resp.text)
    health_data = health_resp.json()
    assert health_data["status"] == "ok"
    assert "supabase" in health_data
    assert "api_lineage" in health_data
    assert "missing" in health_data["supabase"]

    presets_resp = client.get("/api/presets")
    assert presets_resp.status_code == 200
    presets = presets_resp.json()
    preset_ids = {p["preset_id"] for p in presets}
    assert preset_ids == {
        "tanager-eonet-triage",
        "starlink-daylight-migration",
        "may2024-g5-superstorm",
        "grid-delay-mdao-trade",
    }

    feeds_resp = client.get("/api/live-feeds")
    assert feeds_resp.status_code == 200
    _assert_no_secrets_leaked(feeds_resp.text)
    feeds = feeds_resp.json()
    assert len(feeds["eonet_disasters"]) > 0
    assert feeds["noaa_space_weather"]["latest"] is not None
    assert feeds["celestrak_omm"]["tanager"]["count"] >= 1
    assert feeds["celestrak_omm"]["starlink"]["count"] >= 1
    assert feeds["celestrak_omm"]["weather"]["count"] >= 1
    assert feeds["celestrak_omm"]["science"]["count"] >= 1
    assert len(feeds["ogs_stations"]) >= 8

    const_resp = client.get("/api/constellations")
    assert const_resp.status_code == 200
    constellations = const_resp.json()
    const_ids = {c["id"] for c in constellations}
    assert {
        "scenario-default",
        "tanager",
        "stations",
        "starlink",
        "resource",
        "weather",
        "science",
        "all-active-mix",
    }.issubset(const_ids)
    by_id = {c["id"]: c for c in constellations}
    assert by_id["weather"]["sat_count"] >= 10
    assert by_id["science"]["sat_count"] >= 10
    assert by_id["all-active-mix"]["sat_count"] >= 20


def test_api_simulate_and_ops_endpoints() -> None:
    client = TestClient(app)

    sim_resp = client.post(
        "/api/simulate",
        json={
            "preset_id": "tanager-eonet-triage",
            "launch_cost_usd_per_kg": 2500.0,
            "grid_delay_months": 61.0,
        },
    )
    assert sim_resp.status_code == 200
    _assert_no_secrets_leaked(sim_resp.text)
    sim = sim_resp.json()
    assert sim["summary"]["scenario_id"] == "tanager-eonet-triage"
    assert len(sim["telemetry"]) > 0
    assert len(sim["telemetry"][0]["itrf_pos_m"]) > 0
    assert len(sim["stations"]) >= 8
    assert len(sim["aois"]) > 0
    assert sim["economics"]["orbital_lcoc_usd_per_gpu_hr"] > 0.0
    assert "config_sha256" in sim["provenance"]
    assert sim["constellation_group"] == "scenario-default"
    assert len(sim["sat_metadata"]) == len(sim["telemetry"][0]["sat_names"])
    assert len(sim["station_metadata"]) == len(sim["stations"])

    weather_sim_resp = client.post(
        "/api/simulate",
        json={
            "preset_id": "tanager-eonet-triage",
            "constellation_group": "weather",
        },
    )
    assert weather_sim_resp.status_code == 200
    weather_sim = weather_sim_resp.json()
    assert weather_sim["constellation_group"] == "weather"
    assert len(weather_sim["sat_metadata"]) == len(weather_sim["telemetry"][0]["sat_names"])
    assert any(
        "NOAA" in m["name"] or "METOP" in m["name"] or "SUOMI" in m["name"]
        for m in weather_sim["sat_metadata"]
    )

    tanager_sim_resp = client.post(
        "/api/simulate",
        json={
            "preset_id": "tanager-eonet-triage",
            "constellation_group": "tanager",
        },
    )
    assert tanager_sim_resp.status_code == 200
    tanager_sim = tanager_sim_resp.json()
    assert tanager_sim["constellation_group"] == "tanager"
    assert len(tanager_sim["sat_metadata"]) == 2
    assert all("TANAGER" in m["name"] for m in tanager_sim["sat_metadata"])
    assert tanager_sim["sat_metadata"][0]["operator"] == "Planet Labs / Carbon Mapper"

    bad_sim = client.post("/api/simulate", json={"preset_id": "nonexistent-preset"})
    assert bad_sim.status_code == 404

    triage_resp = client.post("/api/ops/triage", json={"duration_minutes": 180.0})
    assert triage_resp.status_code == 200
    _assert_no_secrets_leaked(triage_resp.text)
    triage = triage_resp.json()
    assert triage["aois_observed"] > 0
    assert triage["all_signatures_verified"] is True
    assert triage["mean_speedup_factor"] > 1.0

    mig_resp = client.post("/api/ops/migration", json={"duration_minutes": 120.0})
    assert mig_resp.status_code == 200
    _assert_no_secrets_leaked(mig_resp.text)
    mig = mig_resp.json()
    assert mig["constellation_size"] == 24
    assert len(mig["sweep"]) >= 6
    assert mig["isl_reachability_pct"] > 50.0

    storm_resp = client.post(
        "/api/ops/storm",
        json={"mode": "may2024_g5", "n_mc": 200},
    )
    assert storm_resp.status_code == 200
    _assert_no_secrets_leaked(storm_resp.text)
    storm = storm_resp.json()
    assert storm["peak_kp"] >= 8.0
    assert storm["total_breaches"] > 0
    assert storm["tvar_99_usd"] >= storm["expected_annual_loss_usd"]

    mdao_resp = client.post(
        "/api/mdao/analyze",
        json={"n_samples": 16, "pop_size": 12, "n_gen": 6},
    )
    assert mdao_resp.status_code == 200
    _assert_no_secrets_leaked(mdao_resp.text)
    mdao = mdao_resp.json()
    assert mdao["sobol"]["top_parameter"] in mdao["sobol"]["parameter_names"]
    assert mdao["pareto"]["n_solutions"] >= 1


def test_api_never_leaks_injected_password(monkeypatch) -> None:
    fake_pw = "synthetic-secret-pw-9999"
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_DB_PASSWORD", fake_pw)
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test_token")

    client = TestClient(app)
    health = client.get("/api/health")
    assert health.status_code == 200
    _assert_no_secrets_leaked(health.text)
    assert "sb_publishable_test_token" not in health.text


def test_cli_commands_end_to_end(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()

    res_presets = runner.invoke(cli_app, ["presets"])
    assert res_presets.exit_code == 0, res_presets.output
    assert "tanager-eonet-triage" in res_presets.output
    assert "may2024-g5-superstorm" in res_presets.output

    res_db = runner.invoke(cli_app, ["db", "status"])
    assert res_db.exit_code == 0, res_db.output
    _assert_no_secrets_leaked(res_db.output)
    assert "HeliosDC" in res_db.output

    for var in (
        "SUPABASE_URL",
        "SUPABASE_PROJECT_REF",
        "SUPABASE_POOLER_HOST",
        "SUPABASE_DB_PASSWORD",
        "DATABASE_URL",
        "SUPABASE_PUBLISHABLE_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("helios_dc.config.load_dotenv", lambda *args, **kwargs: False)
    res_mig_unconf = runner.invoke(cli_app, ["db", "migrate"])
    assert res_mig_unconf.exit_code == 0, res_mig_unconf.output
    assert "SUPABASE_URL" in res_mig_unconf.output

    client = TestClient(app)
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "HELIOS-DC" in root_resp.text
    fav_resp = client.get("/favicon.ico")
    assert fav_resp.status_code == 200
    cesium_worker_resp = client.get("/cesium/Workers/combineGeometry.js")
    assert cesium_worker_resp.status_code == 200
    cesium_asset_resp = client.get("/cesium/Assets/approximateTerrainHeights.json")
    assert cesium_asset_resp.status_code == 200
    bundle_resp = client.get("/default_bundle.json")
    assert bundle_resp.status_code == 200
    _assert_no_secrets_leaked(bundle_resp.text)

    export_dir = tmp_path / "cli_out"
    res_run = runner.invoke(
        cli_app,
        ["run", "tanager-eonet-triage", "--export-dir", str(export_dir)],
    )
    assert res_run.exit_code == 0, res_run.output
    _assert_no_secrets_leaked(res_run.output)
    assert (export_dir / "tanager-eonet-triage_provenance.json").exists()
    assert (export_dir / "tanager-eonet-triage_telemetry.csv").exists()

    res_triage = runner.invoke(cli_app, ["triage", "--duration", "180"])
    assert res_triage.exit_code == 0, res_triage.output
    assert "VERIFIED" in res_triage.output

    res_migrate = runner.invoke(cli_app, ["migrate", "--duration", "120"])
    assert res_migrate.exit_code == 0, res_migrate.output
    assert "24 Starlink" in res_migrate.output

    res_storm = runner.invoke(cli_app, ["storm", "--mode", "may2024_g5"])
    assert res_storm.exit_code == 0, res_storm.output
    assert "may2024_g5" in res_storm.output
