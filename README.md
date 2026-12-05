# HELIOS-DC

Coupled space-edge physics engine, planetary emergency triage solver, space-weather risk modeler, and flight-software 3D orbital workbench backed by live space, weather, and disaster APIs.

## Real-world problems addressed

1. **Disaster and climate alert latency.** Earth-observation spacecraft such as Carbon Mapper's Tanager (`NORAD 60507`, `100886`) and wildfire detectors capture gigabytes of imagery over oceans and cloud decks while waiting on regional ground passes. HELIOS-DC models onboard AI cloud-masking and triage, in-orbit Ed25519 signature attestation, and multi-hop 1550 nm optical inter-satellite link (ISL) relay to the first clear-sky optical ground station (OGS). Across 20 live open NASA EONET disasters, measured mean alert latency drops from 103.89 min to 21.43 min (4.8x faster) with 99.999958% downlink bandwidth saved.
2. **Solar maximum drag and parametric LEO risk.** During the May 10-14, 2024 G5 storm (`Kp = 9.0`, `F10.7 = 230.0 sfu`, `SEP = 192.1 pfu`), NRLMSISE-00 thermospheric drag jumps by a peak ratio of 10.80x (`10.85 m/s` storm `dv` at 350 km) and triggers 295 parametric breaches across 350/550/700 km shells, compared with 0 breaches under quiet Dec 2026 NOAA SWPC conditions (`Kp = 2.23`, `F10.7 = 124.0 sfu`).
3. **Orbital compute physics vs. grid-delayed Earth DCs.** With over 2,060 GW queued for US grid interconnection at a 61-month median wait (LBNL), HELIOS-DC couples two-sided Stefan-Boltzmann radiator limits, Li-ion eclipse depth-of-discharge, `aep8` trapped proton/electron radiation, ITU-R S.1590/P.1622/P.1814 1550 nm optical links with Ka-band RF fallback, `SALib` Sobol sensitivity, and `pymoo` NSGA-II trade studies.

## Live APIs and database persistence

HELIOS-DC fetches and caches live data in local DuckDB (with verbatim real-API captures in `data/seeds/` for offline reproducibility and a 7,200 s cooldown on CelesTrak GP feeds) and supports dual-tier sync to Supabase (`HeliosDC`):

- **CelesTrak GP OMM JSON:** `TANAGER-1/2`, `ISS (ZARYA)` and active stations, `resource` EO spacecraft (166 satellites), and a 24-satellite multi-plane `starlink` slice.
- **NASA EONET v3:** 20 live open global disasters (cyclones, wildfires, severe storms).
- **Open-Meteo Forecast and ERA5 Archive:** Hourly cloud layers (`cloud_cover_low/mid/high`), precipitation, humidity, and forecast visibility across 8 global OGS sites and active EONET coordinates.
- **NASA POWER:** Satellite-observed daily surface irradiance and cloud fraction across the 8 OGS sites.
- **NOAA SWPC and NASA DONKI:** Real-time 3-hourly `Kp`, daily `F10.7` flux, and May 2024 G5 `GST`/`SEP` logs.

### Supabase (`HeliosDC`) `.env` setup

Copy `.env.example` to `.env` (never commit `.env`) and fill `SUPABASE_URL` (`https://<project-ref>.supabase.co`), `SUPABASE_POOLER_HOST` (optional), `SUPABASE_DB_PASSWORD`, and `SUPABASE_PUBLISHABLE_KEY`, then apply [supabase/migrations/0001_helios_dc_schema.sql](supabase/migrations/0001_helios_dc_schema.sql):

```powershell
uv run helios db status
uv run helios db migrate
```

## Measured benchmark results

| Solver / Benchmark | Measured Result (Real API Feeds) |
| :--- | :--- |
| Planetary Emergency Triage (`helios triage`) | 20/20 EONET events observed, 21.43 min vs 103.89 min raw (4.8x speedup), 20/20 Ed25519 signatures verified |
| Daylight Live-Migration (`helios migrate`) | 24 Starlink sats, 61.7% ISL reachability, viable up to 25.0 GB saving 54.19 kg battery and $258,259 launch CAPEX |
| May 2024 G5 Storm Replay (`helios storm --mode may2024_g5`) | Peak Kp 9.00, 10.80x drag spike, 295 breaches, $544,222.92 EAL, $2,029,658.14 99% TVaR |
| Grid-Delay MDAO (`helios mdao`) | Top Sobol drivers `ogs_cloud_factor` (`ST=0.5289`) and `workload_gamma_log10` (`ST=0.3213`); 24 Pareto designs ($5.02/hr at 53.76 kg/kW) |

## Quick start

```powershell
uv sync --dev
uv run pytest -v
uv run helios sync --live
uv run helios presets
uv run helios run tanager-eonet-triage --export-dir outputs
uv run helios serve --port 8000
```

Frontend development (`web/`):

```powershell
cd web
npm install
npm run build
```

See [idea.md](idea.md) for governing equations, verified API schema quirks, and architectural details.
