import type {
  CacheSyncResponse,
  ConstellationSpec,
  DaylightMigrationReport,
  DbMigrateResponse,
  DefaultBundle,
  HealthResponse,
  LiveFeedsResponse,
  MdaoAnalyzeResponse,
  PlanetaryTriageReport,
  PresetSpec,
  SimulateResponse,
  StormRiskReport,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");

let fallbackPromise: Promise<DefaultBundle> | null = null;

async function loadFallbackBundle(): Promise<DefaultBundle> {
  if (fallbackPromise === null) {
    fallbackPromise = fetch("/default_bundle.json").then((res) => {
      if (!res.ok) {
        throw new Error(`Failed to load /default_bundle.json (${res.status})`);
      }
      return res.json() as Promise<DefaultBundle>;
    });
  }
  return fallbackPromise;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 30000);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      signal: controller.signal,
    });
    if (!res.ok) {
      throw new Error(`API ${path} failed (${res.status})`);
    }
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
  }
}

export interface ApiResult<T> {
  data: T;
  offlineFallback: boolean;
}

export async function fetchHealth(): Promise<ApiResult<HealthResponse | null>> {
  try {
    const data = await fetchJson<HealthResponse>("/api/health");
    return { data, offlineFallback: false };
  } catch {
    return { data: null, offlineFallback: true };
  }
}

export async function fetchPresets(): Promise<ApiResult<PresetSpec[]>> {
  try {
    const data = await fetchJson<PresetSpec[]>("/api/presets");
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.presets, offlineFallback: true };
  }
}

export async function fetchConstellations(): Promise<ApiResult<ConstellationSpec[]>> {
  try {
    const data = await fetchJson<ConstellationSpec[]>("/api/constellations");
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.constellations ?? [], offlineFallback: true };
  }
}

export async function fetchLiveFeeds(): Promise<ApiResult<LiveFeedsResponse>> {
  try {
    const data = await fetchJson<LiveFeedsResponse>("/api/live-feeds");
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.live_feeds, offlineFallback: true };
  }
}

export async function runSimulate(params: {
  preset_id: string;
  launch_cost_usd_per_kg: number;
  grid_delay_months: number;
  constellation_group?: string;
}): Promise<ApiResult<SimulateResponse>> {
  try {
    const data = await fetchJson<SimulateResponse>("/api/simulate", {
      method: "POST",
      body: JSON.stringify(params),
    });
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.simulate, offlineFallback: true };
  }
}

export async function runTriage(duration_minutes = 180): Promise<ApiResult<PlanetaryTriageReport>> {
  try {
    const data = await fetchJson<PlanetaryTriageReport>("/api/ops/triage", {
      method: "POST",
      body: JSON.stringify({ duration_minutes }),
    });
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.triage, offlineFallback: true };
  }
}

export async function runMigration(duration_minutes = 120): Promise<ApiResult<DaylightMigrationReport>> {
  try {
    const data = await fetchJson<DaylightMigrationReport>("/api/ops/migration", {
      method: "POST",
      body: JSON.stringify({ duration_minutes }),
    });
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.migration, offlineFallback: true };
  }
}

export async function runStorm(
  mode: "may2024_g5" | "live_current",
  n_mc = 300,
): Promise<ApiResult<StormRiskReport>> {
  try {
    const data = await fetchJson<StormRiskReport>("/api/ops/storm", {
      method: "POST",
      body: JSON.stringify({ mode, n_mc }),
    });
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return {
      data: mode === "may2024_g5" ? bundle.storm_may2024 : bundle.storm_live,
      offlineFallback: true,
    };
  }
}

export async function runMdao(params?: {
  n_samples?: number;
  pop_size?: number;
  n_gen?: number;
}): Promise<ApiResult<MdaoAnalyzeResponse>> {
  try {
    const data = await fetchJson<MdaoAnalyzeResponse>("/api/mdao/analyze", {
      method: "POST",
      body: JSON.stringify(params ?? { n_samples: 64, pop_size: 24, n_gen: 15 }),
    });
    return { data, offlineFallback: false };
  } catch {
    const bundle = await loadFallbackBundle();
    return { data: bundle.mdao, offlineFallback: true };
  }
}

export async function syncLiveCache(force = false): Promise<CacheSyncResponse | null> {
  try {
    return await fetchJson<CacheSyncResponse>("/api/cache/sync", {
      method: "POST",
      body: JSON.stringify({ force }),
    });
  } catch {
    return null;
  }
}

export async function runDbMigrate(): Promise<DbMigrateResponse | null> {
  try {
    return await fetchJson<DbMigrateResponse>("/api/db/migrate", {
      method: "POST",
      body: JSON.stringify({}),
    });
  } catch {
    return null;
  }
}
