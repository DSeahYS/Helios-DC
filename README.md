# HELIOS-DC

Deterministic orbital compute physics engine, planetary emergency edge-triage solver, space-weather risk modeler, and multi-zoom CesiumJS 3D/2D flight-software workbench backed by live space, weather, and disaster APIs.

![HELIOS-DC 3D Hybrid Satellite Globe and Entity Inspector](docs/assets/01-globe-3d-hybrid-inspector.png)

## Why HELIOS-DC exists

1. **Disaster and climate alert latency.** Wildfire detectors and hyperspectral satellites such as Carbon Mapper's `TANAGER-1` (`NORAD 60507`) and `TANAGER-2` (`NORAD 100886`) capture gigabytes of imagery over oceans and cloud decks while waiting for regional ground passes. Onboard AI triage, Ed25519 in-orbit attestation, and multi-hop 1550 nm optical inter-satellite link (ISL) relay cut alert delivery latency from hours to minutes.
2. **Solar maximum drag and parametric LEO risk.** During the May 10-14, 2024 G5 superstorm (`Kp = 9.00`, `SEP = 192.1 pfu`), NRLMSISE-00 thermospheric drag jumped by `10.80x` (`10.85 m/s` storm `dv` at 350 km), triggering 295 parametric breaches across 350, 550, and 700 km shells while fewer than 2% of LEO spacecraft carry traditional indemnity coverage.
3. **Grid-delayed terrestrial AI compute vs. orbital physics.** With over 2,060 GW waiting in US grid interconnection queues at a 61-month median wait (LBNL), HELIOS-DC enforces Stefan-Boltzmann two-sided radiator limits, Li-ion eclipse fade, NASA `aep8` radiation upsets, ITU-R optical attenuation, and the communication-intensity ceiling ($\Gamma \le \Gamma_{\max}$) instead of static textbook multipliers.

## Product showcase

### 1. Real-life 3D globe, `z=16` aerial zoom, and entity inspector

The CesiumJS viewport pairs multi-zoom ESRI World Imagery (`z=0..19`), ESRI Boundaries & Places, and CARTO Dark Vector base maps with real solar terminator lighting, an interactive `Entity Inspector`, and synchronized oscilloscope trace lanes (`LINK MARGIN [dB]`, `RADIATOR TEMP [K] / SOC [%]`, `NVME BUFFER [TB] / U_EFF`). Clicking any spacecraft, ground terminal, NASA EONET hazard, optical ISL laser beam, or the South Atlantic Anomaly displays its operator, sensors, orbital elements, physical role, and 1-click camera zoom controls.

![Zoom Aerial z=16 onto ESO Paranal Atacama Optical Ground Station](docs/assets/02-observatory-aerial-zoom.png)

### 2. 2D ground-track map variant and live CelesTrak constellation selector

Switch instantaneously between **3D GLOBE**, **2D MAP**, and **2.5D**, toggle imagery (`Hybrid Satellite`, `Raw Satellite`, `Dark Tactical`), and swap across live CelesTrak constellations (`Tanager Hyperspectral`, `Crewed Space Stations`, `Starlink Optical Mesh`, `EO Resource Fleet`, `NOAA/MetOp Weather`, `Space Science LEO`, and `Multi-Shell Combined`) with antimeridian-safe ground tracks and `20 deg` optical / `10 deg` RF station footprint rings.

![2D Ground-Track Map with Starlink Optical Mesh and Entity Inspector](docs/assets/03-map-2d-constellation-view.png)

### 3. Planetary emergency edge triage (live NASA EONET + CelesTrak)

![Planetary Emergency Edge Triage with Multi-Shell Combined Mesh and Ed25519 Verification](docs/assets/04-eonet-emergency-triage.png)

Evaluating real CelesTrak EO satellites against 20 live open NASA EONET v3 events and Open-Meteo cloud masks compresses mean alert delivery from `103.9 min` (raw downlink) to `21.43 min` (`4.8x` speedup) with `99.999958%` bandwidth saved. Every alert carries an Ed25519 payload signature verified inline in the browser via WebCrypto.

### 4. May 2024 G5 superstorm replay and parametric risk underwriter

![May 2024 G5 Superstorm Replay and Parametric Risk](docs/assets/05-g5-storm-parametric-risk.png)

Replaying archived NASA DONKI May 2024 `GST` and `SEP` alerts alongside Open-Meteo ERA5 weather across 8 global optical ground stations surfaces `295` SLA breaches (`kp>=7`, `sep>=100pfu`, `drag_ratio>=5x`, `goodput<0.85`), compared with `0` breaches on the live Dec 2026 NOAA SWPC feed (`Kp = 2.23`, `F10.7 = 124.0 sfu`). The Solar Cycle 25 Monte Carlo tail model quantifies expected annual loss, 95%/99% VaR, 99% TVaR, and fair parametric annual premium.

### 5. Live API provenance and Supabase (`HeliosDC`) persistence

![Supabase HeliosDC Status and SHA-256 Provenance Ledger](docs/assets/06-supabase-provenance-db.png)

Every run records config SHA-256 hashes, seed manifest hashes, and live API sync timestamps in DuckDB and syncs dual-tier to Supabase PostgreSQL + PostgREST (`omm_catalog_cache`, `space_weather_observations`, `site_weather_hourly`, `eonet_disaster_events`, `simulation_runs`, and `emergency_triage_alerts`).

## System architecture

```mermaid
flowchart LR
    APIs["Live APIs: CelesTrak OMM (6 Groups), NASA EONET v3, Open-Meteo, NASA POWER, NOAA SWPC, NASA DONKI"] --> Cache["DuckDB Local Cache + Supabase HeliosDC (PG + PostgREST)"]
    Cache --> Engines["Coupled Physics Core: Orbit/Drag (satkit), Thermal/Battery, Radiation/Goodput (aep8), 1550nm FSO/RF Link"]
    Engines --> Ops["Operational Solvers: EONET Edge Triage (Ed25519), Daylight ISL Migration, Storm Risk MC, Sobol + NSGA-II MDAO"]
    Ops --> Surfaces["CLI (helios) + FastAPI (/api/*) + CesiumJS 3D/2D Workbench (web/)"]
```

## Live data sources and rates

| Source | Dataset | Operational Role | Rate Policy |
| :--- | :--- | :--- | :--- |
| CelesTrak GP JSON | `tanager`, `stations`, `resource`, `starlink`, `weather`, `science` | SGP4 ephemeris, ISL geometry, entity metadata | Strict `>= 7200 s` DuckDB TTL |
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
