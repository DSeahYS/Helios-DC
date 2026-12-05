-- Helios-DC PostgreSQL / Supabase schema (idempotent)

CREATE TABLE IF NOT EXISTS public.omm_catalog_cache (
    group_key TEXT NOT NULL,
    norad_cat_id BIGINT NOT NULL,
    object_name TEXT,
    epoch_utc TIMESTAMPTZ,
    omm_json JSONB NOT NULL,
    source_url TEXT,
    fetched_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (group_key, norad_cat_id)
);

CREATE TABLE IF NOT EXISTS public.space_weather_observations (
    obs_time_utc TIMESTAMPTZ NOT NULL,
    source TEXT NOT NULL,
    kp DOUBLE PRECISION,
    f107 DOUBLE PRECISION,
    sep_pfu DOUBLE PRECISION DEFAULT 0.0,
    raw_json JSONB,
    fetched_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (source, obs_time_utc)
);

CREATE TABLE IF NOT EXISTS public.site_weather_hourly (
    site_id TEXT NOT NULL,
    obs_time_utc TIMESTAMPTZ NOT NULL,
    source TEXT NOT NULL,
    cloud_cover_pct DOUBLE PRECISION,
    cloud_low_pct DOUBLE PRECISION,
    cloud_mid_pct DOUBLE PRECISION,
    cloud_high_pct DOUBLE PRECISION,
    precipitation_mm_h DOUBLE PRECISION,
    visibility_m DOUBLE PRECISION,
    fetched_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (site_id, obs_time_utc, source)
);

CREATE TABLE IF NOT EXISTS public.eonet_disaster_events (
    eonet_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    lat_deg DOUBLE PRECISION NOT NULL,
    lon_deg DOUBLE PRECISION NOT NULL,
    event_time_utc TIMESTAMPTZ,
    raw_json JSONB,
    fetched_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.simulation_runs (
    run_id UUID PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    config_sha256 TEXT NOT NULL,
    summary_json JSONB NOT NULL,
    provenance_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.emergency_triage_alerts (
    alert_id UUID PRIMARY KEY,
    eonet_id TEXT NOT NULL,
    disaster_title TEXT NOT NULL,
    satellite_name TEXT NOT NULL,
    norad_cat_id BIGINT NOT NULL,
    latency_minutes DOUBLE PRECISION NOT NULL,
    raw_latency_minutes DOUBLE PRECISION NOT NULL,
    bandwidth_saved_pct DOUBLE PRECISION NOT NULL,
    ed25519_pubkey TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    signature_hex TEXT NOT NULL,
    verified BOOLEAN NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_omm_catalog_omm_json_gin
    ON public.omm_catalog_cache USING GIN (omm_json);
CREATE INDEX IF NOT EXISTS idx_omm_catalog_epoch_utc
    ON public.omm_catalog_cache (epoch_utc DESC);

CREATE INDEX IF NOT EXISTS idx_space_weather_raw_json_gin
    ON public.space_weather_observations USING GIN (raw_json);
CREATE INDEX IF NOT EXISTS idx_space_weather_obs_time
    ON public.space_weather_observations (obs_time_utc DESC);

CREATE INDEX IF NOT EXISTS idx_site_weather_site_time
    ON public.site_weather_hourly (site_id, obs_time_utc DESC);

CREATE INDEX IF NOT EXISTS idx_eonet_raw_json_gin
    ON public.eonet_disaster_events USING GIN (raw_json);
CREATE INDEX IF NOT EXISTS idx_eonet_event_time
    ON public.eonet_disaster_events (event_time_utc DESC);

CREATE INDEX IF NOT EXISTS idx_simulation_runs_summary_gin
    ON public.simulation_runs USING GIN (summary_json);
CREATE INDEX IF NOT EXISTS idx_simulation_runs_provenance_gin
    ON public.simulation_runs USING GIN (provenance_json);
CREATE INDEX IF NOT EXISTS idx_simulation_runs_scenario_created
    ON public.simulation_runs (scenario_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_triage_alerts_eonet_created
    ON public.emergency_triage_alerts (eonet_id, created_at DESC);

ALTER TABLE public.omm_catalog_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.space_weather_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.site_weather_hourly ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.eonet_disaster_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.simulation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.emergency_triage_alerts ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO anon, authenticated;

DO $$
DECLARE
    tbl TEXT;
    tables TEXT[] := ARRAY[
        'omm_catalog_cache',
        'space_weather_observations',
        'site_weather_hourly',
        'eonet_disaster_events',
        'simulation_runs',
        'emergency_triage_alerts'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        EXECUTE format('DROP POLICY IF EXISTS heliosdc_anon_select ON public.%I', tbl);
        EXECUTE format(
            'CREATE POLICY heliosdc_anon_select ON public.%I FOR SELECT TO anon, authenticated USING (true)',
            tbl
        );
        EXECUTE format('DROP POLICY IF EXISTS heliosdc_anon_insert ON public.%I', tbl);
        EXECUTE format(
            'CREATE POLICY heliosdc_anon_insert ON public.%I FOR INSERT TO anon, authenticated WITH CHECK (true)',
            tbl
        );
        EXECUTE format('DROP POLICY IF EXISTS heliosdc_anon_update ON public.%I', tbl);
        EXECUTE format(
            'CREATE POLICY heliosdc_anon_update ON public.%I FOR UPDATE TO anon, authenticated USING (true) WITH CHECK (true)',
            tbl
        );
    END LOOP;
END
$$;

NOTIFY pgrst, 'reload schema';
