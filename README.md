# HELIOS-DC

Deterministic orbital compute physics engine, planetary emergency edge-triage solver, space-weather risk modeler, and Three.js flight-software workbench backed by live space, weather, and disaster APIs.

![HELIOS-DC 3D Orbital Workbench, Synchronized Trace Deck, and MDAO Inspector](docs/assets/01-workbench-telemetry-mdao.png)

## Why HELIOS-DC exists

1. **Disaster and climate alert latency.** Wildfire detectors and hyperspectral satellites such as Carbon Mapper's `TANAGER-1` (`NORAD 60507`) and `TANAGER-2` (`NORAD 100886`) capture gigabytes of imagery over oceans and cloud decks while waiting for regional ground passes. Onboard AI triage, Ed25519 in-orbit attestation, and multi-hop 1550 nm optical inter-satellite link (ISL) relay cut alert delivery latency from hours to minutes.
2. **Solar maximum drag and parametric LEO risk.** During the May 10-14, 2024 G5 superstorm (`Kp = 9.00`, `SEP = 192.1 pfu`), NRLMSISE-00 thermospheric drag jumped by `10.80x` (`10.85 m/s` storm `dv` at 350 km), triggering 295 parametric breaches across 350, 550, and 700 km shells while fewer than 2% of LEO spacecraft carry traditional indemnity coverage.
3. **Grid-delayed terrestrial AI compute vs. orbital physics.** With over 2,060 GW waiting in US grid interconnection queues at a 61-month median wait (LBNL), HELIOS-DC enforces Stefan-Boltzmann two-sided radiator limits, Li-ion eclipse fade, NASA `aep8` radiation upsets, ITU-R optical attenuation, and the communication-intensity ceiling ($\Gamma \le \Gamma_{\max}$) instead of static textbook multipliers.

## Product showcase

### 1. Coupled 3D digital twin and MDAO inspector

The desktop workbench pairs a Three.js ITRF/SGP4 viewport (propagated NORAD orbits, solar terminator shading, South Atlantic Anomaly wireframe, optical ISL vectors, and NASA EONET beacons) with a synchronized oscilloscope trace deck (`LINK MARGIN [dB]`, `RADIATOR TEMP [K] / SOC [%]`, `NVME BUFFER [TB] / U_EFF`), 6-parameter `SALib` Sobol sensitivity bars (`ogs_cloud_factor` `ST = 0.529`, `workload_gamma_log10` `ST = 0.321`), and a 24-point `pymoo` NSGA-II Pareto frontier (`$5.02/hr` min LCOC at `710.6 km`, `39.6 kg/kW` min specific mass).

### 2. Planetary emergency edge triage (live NASA EONET + CelesTrak)

![Planetary Emergency Edge Triage with Ed25519 Attestation](docs/assets/02-eonet-emergency-triage.png)

Evaluating 186 real CelesTrak EO satellites against 20 live open NASA EONET v3 events and Open-Meteo cloud masks compresses mean alert delivery from `103.9 min` (raw downlink) to `21.43 min` (`4.8x` speedup) with `99.999958%` bandwidth saved. Every alert carries an Ed25519 payload signature verified inline in the browser via WebCrypto.

### 3. Terminator and SAA daylight live-migration (24-sat Starlink slice)

![Starlink Daylight Live-Migration State Sweep](docs/assets/03-starlink-isl-migration.png)

Across 24 multi-plane CelesTrak Starlink spacecraft (`61.7%` ISL reachability, `120 s` terminator/SAA lookahead), workload checkpoints up to `25.0 GB` complete within `80.01 s` over `2.5 Gbps` optical ISLs, deleting `54.19 kg` of Li-ion battery mass and `17.54 m^2` of recharge solar area (`$258,259.05` launch CAPEX saved per node). Checkpoints of `100 GB` (`320.01 s`) and `250 GB` (`800.01 s`) exceed the optical contact window and flag `OVER`.

### 4. May 2024 G5 superstorm replay and parametric risk underwriter

![May 2024 G5 Superstorm Replay and Parametric Risk](docs/assets/04-g5-storm-parametric-risk.png)

Replaying archived NASA DONKI May 2024 `GST` and `SEP` alerts alongside Open-Meteo ERA5 weather across 8 global optical ground stations surfaces `295` SLA breaches (`kp>=7`, `sep>=100pfu`, `drag_ratio>=5x`, `goodput<0.85`), compared with `0` breaches on the live Dec 2026 NOAA SWPC feed (`Kp = 2.23`, `F10.7 = 124.0 sfu`). The 300-trial Solar Cycle 25 Monte Carlo tail model quantifies expected annual loss (`$562,420.87`), 95% VaR (`$1,225,459.28`), 99% TVaR (`$2,171,089.91`), and fair parametric annual premium (`$803,721.23`).

### 5. Live API provenance and Supabase (`HeliosDC`) persistence

![Supabase HeliosDC Status and SHA-256 Provenance Ledger](docs/assets/05-supabase-provenance-db.png)

Every run logs exact config SHA-256 hashes, seed manifest hashes, and live API sync timestamps into DuckDB and syncs dual-tier to Supabase PostgreSQL + PostgREST (`omm_catalog_cache`, `space_weather_observations`, `site_weather_hourly`, `eonet_disaster_events`, `simulation_runs`, and `emergency_triage_alerts`).

## System architecture

```mermaid
flowchart LR
    APIs["Live APIs: CelesTrak OMM, NASA EONET v3, Open-Meteo, NASA POWER, NOAA SWPC, NASA DONKI"] --> Cache["DuckDB Local Cache + Supabase HeliosDC (PG + PostgREST)"]
    Cache --> Engines["Coupled Physics Core: Orbit/Drag (satkit), Thermal/Battery, Radiation/Goodput (aep8), 1550nm FSO/RF Link"]
    Engines --> Ops["Operational Solvers: EONET Edge Triage (Ed25519), Daylight ISL Migration, Storm Risk MC, Sobol + NSGA-II MDAO"]
    Ops --> Surfaces["CLI (helios) + FastAPI (/api/*) + Three.js Workbench (web/)"]
```

## Live data sources and rates

| Source | Dataset | Operational Role | Rate Policy |
| :--- | :--- | :--- | :--- |
| CelesTrak GP JSON | `TANAGER-1/2`, `stations`, `resource` (166), `starlink` (24) | SGP4 ephemeris and ISL geometry | Strict `>= 7200 s` DuckDB TTL |
| NASA EONET v3 | Open global disaster events (20 active) | Live emergency triage AOIs | Cached + `helios sync --live` |
| Open-Meteo Forecast & ERA5 | Hourly layered clouds, rain, humidity, visibility | Optical vs. Ka-band link budgets and AOI cloud masks | `visibility=None` safe handling |
| NASA POWER | Daily irradiance and `CLOUD_AMT` | Multi-site OGS verification | Cached per OGS coordinate |
| NOAA SWPC & NASA DONKI | 3-hourly `Kp`, daily `F10.7`, `GST`/`SEP` storm logs | NRLMSISE-00 drag and polar SEP goodput | `Kp` / `F10.7` key normalization |

## Quick start

```powershell
uv sync --dev
uv run pytest -v
uv run helios sync --live
uv run helios db status
uv run helios serve --port 8000
```

Open `http://127.0.0.1:8000` in a browser after starting `helios serve`.

### CLI commands

```powershell
uv run helios presets
uv run helios run tanager-eonet-triage --export-dir outputs
uv run helios triage
uv run helios migrate
uv run helios storm --mode may2024_g5
uv run helios mdao --sobol-samples 64 --pareto-gen 15
```

### Supabase (`HeliosDC`) `.env` setup

Copy `.env.example` to `.env` (never commit `.env`), populate `SUPABASE_URL`, `SUPABASE_PROJECT_REF`, `SUPABASE_POOLER_HOST`, `SUPABASE_DB_PASSWORD`, and `SUPABASE_PUBLISHABLE_KEY`, then apply [supabase/migrations/0001_helios_dc_schema.sql](supabase/migrations/0001_helios_dc_schema.sql):

```powershell
uv run helios db migrate
```

### Frontend development (`web/`)

```powershell
cd web
npm install
npm run build
```

See [idea.md](idea.md) for governing equations, verified API edge cases, and calibrated scenario details.
