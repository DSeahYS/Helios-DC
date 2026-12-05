from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from helios_dc.cache import HeliosDataCache
from helios_dc.config import SupabaseSettings, redact_secret_text
from helios_dc.supabase_store import DEFAULT_MIGRATION_PATH, SupabaseStore, sync_cache_to_supabase


def test_settings_dsn_resolution_and_password_redaction(tmp_path: Path, monkeypatch) -> None:
    for var in (
        "SUPABASE_PROJECT_NAME",
        "SUPABASE_URL",
        "SUPABASE_PROJECT_REF",
        "SUPABASE_POOLER_HOST",
        "SUPABASE_DB_PASSWORD",
        "DATABASE_URL",
        "SUPABASE_PUBLISHABLE_KEY_NAME",
        "SUPABASE_PUBLISHABLE_KEY",
        "NASA_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    secret_pw = "Super$ecret@Pass#2026!"
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "SUPABASE_PROJECT_NAME=HeliosDC",
                "SUPABASE_URL=https://xyzprojectref.supabase.co",
                "SUPABASE_POOLER_HOST=aws-0-us-east-1.pooler.supabase.com",
                f"SUPABASE_DB_PASSWORD={secret_pw}",
                "SUPABASE_PUBLISHABLE_KEY_NAME=heliosdc",
                "SUPABASE_PUBLISHABLE_KEY=sb_publishable_secret_token",
            ]
        ),
        encoding="utf-8",
    )

    settings = SupabaseSettings.from_env(env_path=env_file)
    dsn = settings.resolve_database_url()
    assert dsn is not None
    assert dsn.startswith("postgresql://postgres.xyzprojectref:")
    assert "@aws-0-us-east-1.pooler.supabase.com:6543/postgres?sslmode=require" in dsn
    assert "Super%24ecret%40Pass%232026%21" in dsn

    # Verify secret password and key never appear in repr, model_dump, or redacted_status.
    assert secret_pw not in repr(settings)
    assert secret_pw not in str(settings.model_dump())
    status = settings.redacted_status()
    assert status["project_name"] == "HeliosDC"
    assert status["key_name"] == "heliosdc"
    assert status["has_url"] is True
    assert status["has_publishable_key"] is True
    assert status["has_database_url"] is True
    assert status["missing"] == []
    assert secret_pw not in str(status)
    assert "Super%24ecret" not in str(status)

    scrubbed = redact_secret_text(f"conn error for {dsn} using {secret_pw}", settings)
    assert secret_pw not in scrubbed
    assert "Super%24ecret" not in scrubbed

    direct_settings = SupabaseSettings(
        supabase_url="https://onlyref.supabase.co",
        db_password="abc",
    )
    assert (
        direct_settings.resolve_database_url()
        == "postgresql://postgres:abc@db.onlyref.supabase.co:5432/postgres?sslmode=require"
    )
    explicit_settings = SupabaseSettings(database_url="postgresql://u:p@localhost:5432/db")
    assert explicit_settings.resolve_database_url() == "postgresql://u:p@localhost:5432/db"


def test_sql_migration_ddl_structure() -> None:
    assert DEFAULT_MIGRATION_PATH.exists()
    sql = DEFAULT_MIGRATION_PATH.read_text(encoding="utf-8")
    expected_tables = (
        "public.omm_catalog_cache",
        "public.space_weather_observations",
        "public.site_weather_hourly",
        "public.eonet_disaster_events",
        "public.simulation_runs",
        "public.emergency_triage_alerts",
    )
    for tbl in expected_tables:
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql
    assert "USING GIN" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "TO anon, authenticated" in sql


def test_graceful_disconnected_supabase_store(tmp_path: Path) -> None:
    empty_settings = SupabaseSettings(
        supabase_url="",
        project_ref="",
        pooler_host="",
        db_password="",
        database_url="",
        publishable_key="",
    )
    assert empty_settings.resolve_database_url() is None
    store = SupabaseStore(settings=empty_settings)
    st = store.status()
    assert st["connected"] is False
    assert st["postgres_connected"] is False
    assert st["rest_connected"] is False
    assert st["has_database_url"] is False
    assert "SUPABASE_URL" in st["missing"]

    mig_res = store.apply_migrations()
    assert mig_res["applied"] is False
    assert store.list_simulation_runs() == []
    assert store.list_triage_alerts() == []
    assert store.upsert_omm_batch("tanager", [{"NORAD_CAT_ID": 60507}]) == 0

    with HeliosDataCache(db_path=tmp_path / "sync_test.duckdb") as cache:
        sync_res = sync_cache_to_supabase(cache, store)
    assert sync_res["synced"] is False
    assert sync_res["reason"] == "supabase_not_connected"
    assert datetime.now(timezone.utc).tzinfo is not None
