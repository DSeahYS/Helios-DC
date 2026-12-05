from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from helios_dc.cache import (
    DEFAULT_CRISIS_AOIS,
    DEFAULT_OGS_STATIONS,
    HeliosDataCache,
    parse_noaa_swpc_feeds,
)
from helios_dc.models import OrbitShellSpec, SatelliteNodeSpec, SimulationConfig, validate_quantity
from helios_dc.physics.coupled_runner import run_coupled_simulation
from helios_dc.provenance import export_provenance_bundle


def test_pint_and_strict_pydantic_models() -> None:
    assert validate_quantity(550_000.0, "meter", "kilometer") == pytest.approx(550.0)
    assert validate_quantity(10.0, "kilowatt", "watt") == pytest.approx(10_000.0)
    with pytest.raises(Exception):
        validate_quantity(10.0, "meter", "kilogram")

    with pytest.raises(ValidationError):
        OrbitShellSpec(
            name="BAD",
            altitude_km=550.0,
            inclination_deg=53.0,
            raan_deg=0.0,
            num_planes=1,
            sats_per_plane=1,
            unexpected_field=123,  # type: ignore[call-arg]
        )


def test_noaa_three_key_variants_parser() -> None:
    kp_rows = [{"time_tag": "2026-12-01T00:00:00", "Kp": 4.33}]
    f107_flux = [{"time_tag": "2026-12-01T00:00:00", "flux": 145.0}]
    f107_cycle = [{"time-tag": "2026-12", "f10.7": 162.5}]

    p1 = parse_noaa_swpc_feeds(kp_rows, f107_flux)
    p2 = parse_noaa_swpc_feeds(kp_rows, f107_cycle)
    assert p1[0].kp == pytest.approx(4.33)
    assert p1[0].f107 == pytest.approx(145.0)
    assert p2[0].f107 == pytest.approx(162.5)


def test_duckdb_real_seeds_and_celestrak_ttl(tmp_path: Path) -> None:
    with HeliosDataCache(db_path=tmp_path / "helios.duckdb") as cache:
        tanager = cache.get_omm_records("tanager")
        starlink = cache.get_omm_records("starlink")
        resource = cache.get_omm_records("resource")
        stations = cache.get_omm_records("stations")
        eonet_aois = cache.get_active_eonet_aois()
        may_storm = cache.get_may2024_storm_series()
        atacama_wx = cache.get_site_weather("ogs-atacama")
        power_rows = cache.get_nasa_power_verification("ogs-atacama")

        assert any("TANAGER" in str(r.get("OBJECT_NAME", "")) for r in tanager)
        assert len(starlink) == 24
        assert len(resource) >= 10
        assert len(stations) >= 5
        assert len(eonet_aois) >= 5
        assert max(pt.kp for pt in may_storm) >= 9.0
        assert any(pt.visibility_m is None for pt in atacama_wx)
        assert len(power_rows) == 5

        seeds_dir = cache.seeds_dir
        celestrak_hits = 0

        def _handler(request: httpx.Request) -> httpx.Response:
            nonlocal celestrak_hits
            url = str(request.url)
            if "celestrak.org" in url:
                celestrak_hits += 1
                if "TANAGER" in url:
                    return httpx.Response(200, json=json.loads((seeds_dir / "omm_tanager.json").read_text()))
                if "resource" in url:
                    return httpx.Response(200, json=json.loads((seeds_dir / "omm_resource.json").read_text()))
                if "starlink" in url:
                    return httpx.Response(200, json=json.loads((seeds_dir / "omm_starlink.json").read_text()))
                if "weather" in url:
                    return httpx.Response(200, json=json.loads((seeds_dir / "omm_weather.json").read_text()))
                if "science" in url:
                    return httpx.Response(200, json=json.loads((seeds_dir / "omm_science.json").read_text()))
                return httpx.Response(200, json=json.loads((seeds_dir / "omm_stations.json").read_text()))
            if "noaa-planetary-k-index" in url:
                return httpx.Response(200, json=json.loads((seeds_dir / "noaa_kp_latest.json").read_text()))
            if "f107_cm_flux" in url:
                return httpx.Response(200, json=json.loads((seeds_dir / "noaa_f107_latest.json").read_text()))
            if "DONKI/GST" in url:
                return httpx.Response(200, json=json.loads((seeds_dir / "donki_may2024_gst.json").read_text()))
            if "DONKI/SEP" in url:
                return httpx.Response(200, json=json.loads((seeds_dir / "donki_may2024_sep.json").read_text()))
            if "eonet.gsfc.nasa.gov" in url:
                return httpx.Response(200, json=json.loads((seeds_dir / "eonet_open.json").read_text()))
            if "power.larc.nasa.gov" in url:
                pwr = json.loads((seeds_dir / "nasa_power_ogs_may2024.json").read_text())
                return httpx.Response(200, json=next(iter(pwr.values())))
            if "archive-api.open-meteo.com" in url:
                arch = json.loads((seeds_dir / "open_meteo_ogs_may2024.json").read_text())
                return httpx.Response(200, json=next(iter(arch.values())))
            if "api.open-meteo.com" in url:
                fc = json.loads((seeds_dir / "open_meteo_ogs_forecast.json").read_text())
                return httpx.Response(200, json=next(iter(fc.values())))
            return httpx.Response(404)

        mock_client = httpx.Client(transport=httpx.MockTransport(_handler))
        first = cache.sync_live_data(force=False, http_client=mock_client)
        assert first["celestrak_stations"] == "synced"
        assert first["celestrak_weather"] == "synced"
        assert first["celestrak_science"] == "synced"
        assert celestrak_hits == 6

        # Second sync even with force=True must enforce CelesTrak >= 7200s rate protection.
        second = cache.sync_live_data(force=True, http_client=mock_client)
        assert second["celestrak_stations"] == "skipped_rate_limit"
        assert second["celestrak_tanager"] == "skipped_rate_limit"
        assert celestrak_hits == 6
        assert second["noaa_swpc"] == "synced"


def test_coupled_simulation_and_provenance_export(tmp_path: Path) -> None:
    with HeliosDataCache(db_path=tmp_path / "sim_cache.duckdb") as cache:
        tanager_omms = cache.get_omm_records("tanager")
        epoch_str = str(tanager_omms[0]["EPOCH"]).rstrip("Z")
        start_utc = datetime.fromisoformat(epoch_str).replace(tzinfo=timezone.utc)

        cfg = SimulationConfig(
            scenario_id="tanager-real-test",
            start_utc=start_utc,
            duration_minutes=10.0,
            step_seconds=60.0,
            shell=OrbitShellSpec(
                name="TANAGER-SSO",
                altitude_km=520.0,
                inclination_deg=97.3,
                raan_deg=70.0,
                num_planes=1,
                sats_per_plane=2,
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
            aois=DEFAULT_CRISIS_AOIS,
            omm_records=tanager_omms,
        )
        telemetry, summary, provenance = run_coupled_simulation(cfg, cache=cache)

    assert len(telemetry) == 10
    assert summary.scenario_id == "tanager-real-test"
    assert 0.0 <= summary.mean_sun_fraction <= 1.0
    assert 0.0 < summary.mean_goodput_u_eff <= 1.0
    assert summary.total_drag_dv_m_s > 0.0
    assert len(provenance.seed_manifest) >= 9
    assert "omm:tanager" in provenance.api_sources

    out_path = export_provenance_bundle(provenance, tmp_path / "provenance.json")
    assert out_path.exists()
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded["config_sha256"] == provenance.config_sha256
