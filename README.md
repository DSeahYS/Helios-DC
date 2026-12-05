# HELIOS-DC

Deterministic orbital compute physics engine, planetary emergency edge-triage solver, space-weather risk modeler, and multi-zoom CesiumJS 3D/2D flight-software workbench backed by live space, weather, and disaster APIs.

![HELIOS-DC 3D Hybrid Satellite Globe, Compact 3-Column Trace Dock, and Entity Inspector](docs/assets/01-globe-3d-hybrid-inspector.png)

## Why HELIOS-DC exists

HELIOS-DC replaces static textbook space-compute multipliers with a coupled, provenance-tracked simulation backend and ground-segment workbench grounded in three operational problems.

| Problem Domain | Physical Bottleneck | Measured HELIOS-DC Result (Live Feeds) |
| :--- | :--- | :--- |
| Disaster and climate latency | Satellites such as `TANAGER-1` (`NORAD 60507`) capture gigabytes over oceans and clouds while waiting for regional RF downlinks | `20/20` open NASA EONET events observed; mean alert latency drops from `103.9 min` to `21.43 min` (`4.8x` speedup) with `99.999958%` bandwidth saved and `20/20` Ed25519 signatures verified |
| Solar maximum LEO risk | Geomagnetic storms swell the thermosphere, trigger polar solar energetic particle (SEP) upsets, and black out optical stations while `<2%` of LEO spacecraft carry coverage | May 2024 G5 storm replay (`Kp = 9.00`, `SEP = 192.1 pfu`) yields `10.80x` drag spike (`10.85 m/s` storm `dv` at 350 km) and `295` SLA breaches vs. `0` breaches on live NOAA feed (`Kp = 1.33`, `F10.7 = 124.0 sfu`) |
| Grid-delayed terrestrial AI vs. orbital physics | Over 2,060 GW sits in US grid interconnection queues at a 61-month median wait (LBNL), yet orbital compute faces launch mass, $T_{\text{rad}}^4$ radiator, and cloud ceilings | `SALib` Sobol ranks `ogs_cloud_factor` (`ST = 0.529`) and `workload_gamma_log10` (`ST = 0.321`) as top LCOC variance drivers; `pymoo` NSGA-II maps 24 non-dominated designs (`$5.02/hr` at `710.6 km`, `39.6 kg/kW` min specific mass) |

## Product showcase

### 1. Real-life 3D satellite globe, resizable splitters, and entity inspector

The left viewport renders live `satkit` SGP4 states inside a CesiumJS WGS84 scene with ESRI World Imagery (`z=0..19`), ESRI Boundaries & Places, and CARTO Dark Vector layers, real solar terminator lighting, an interactive `Maximize` toggle, horizontal/vertical drag-resize sashes, and a collapsible 3-column oscilloscope tray (`LINK MARGIN [dB]`, `RADIATOR TEMP [K] / SOC [%]`, `NVME BUFFER [TB] / U_EFF`). Clicking any spacecraft, observatory, EONET disaster, optical ISL beam, or the South Atlantic Anomaly opens its hardware profile, orbital elements, and live step telemetry inside `Entity Inspector`.

### 2. Google-level observatory aerial zoom (`z=16`)

![Zoom Aerial z=16 onto ESO Paranal Atacama Optical Ground Station](docs/assets/02-observatory-aerial-zoom.png)

Selecting any ground terminal and clicking `Zoom Aerial z=16` flies the Cesium camera directly over the physical site (`1,800 m` altitude) while pairing Open-Meteo hourly cloud layers (`0%` total/low/mid/high at Paranal, `57.9 km` visibility) and geometric 550 km LEO footprint radii (`1,125 km` optical at `20 deg`, `1,665 km` RF at `10 deg`).

### 3. 2D ground-track map variant and live CelesTrak constellation switcher

![2D Ground-Track Map with Starlink Optical Mesh and Entity Inspector](docs/assets/03-map-2d-constellation-view.png)

Users switch instantaneously between `3D GLOBE`, `2D MAP`, and `2.5D`, toggle base imagery (`Hybrid Satellite`, `Raw Satellite`, `Dark Tactical`), and swap between real CelesTrak constellations (`tanager`, `stations`, `starlink`, `resource`, `weather`, `science`, and `all-active-mix`). Antimeridian-split orbital ground tracks (`|dlon| > 180 deg`) wrap cleanly across the International Date Line without horizontal screen artifacts.

### 4. Coupled economics, Sobol variance decomposition, and NSGA-II Pareto front

![Coupled Physics Economics, Sobol Sensitivity, and NSGA-II Pareto Front](docs/assets/04-telemetry-mdao-pareto.png)

Adjusting launch cost (`$/kg`) and terrestrial grid-queue delay (`months`) updates 5-year net present orbital vs. grid-delayed LCOC comparisons (`GAMMA PASS` vs. exceedance), paired with 6-parameter `SALib` Sobol total/first-order bars (`N = 512`) and `pymoo` NSGA-II Pareto trade fronts.

### 5. Planetary emergency edge triage (live NASA EONET + Ed25519 attestation)

![Planetary Emergency Edge Triage with Multi-Shell Combined Mesh and Ed25519 Verification](docs/assets/05-eonet-emergency-triage.png)

Evaluating 186 real CelesTrak EO satellites against 20 live open NASA EONET v3 disasters and live Open-Meteo cloud masks routes 5 KB alerts over multi-hop optical ISLs (such as `SMOS -> WORLDVIEW-1 -> ALSAT-1B -> SCD 1 [OPTICAL]` to `ogs-atacama`) and verifies every Ed25519 signature inline using WebCrypto.

### 6. Terminator and SAA daylight live-migration (24-sat Starlink slice)

![Starlink Daylight Live-Migration State Sweep](docs/assets/06-starlink-isl-migration.png)

Across 24 multi-plane CelesTrak Starlink spacecraft (`61.7%` ISL reachability, `120 s` terminator/SAA lookahead), workload checkpoints from `0.05 GB` (`0.17 s`) through `25.0 GB` (`80.01 s`) migrate over `2.5 Gbps` optical ISLs to sunlit peers, deleting `54.19 kg` of Li-ion battery mass and `17.54 m^2` of recharge solar area (`$258,259.05` launch CAPEX saved per node). Larger `100 GB` (`320.01 s`) and `250 GB` (`800.01 s`) checkpoints exceed the ISL contact window and flag `OVER`.

### 7. May 2024 G5 superstorm replay and parametric risk underwriter

![May 2024 G5 Superstorm Replay and Parametric Risk](docs/assets/07-g5-storm-parametric-risk.png)

Replaying archived NASA DONKI May 10-14, 2024 `GST` and `SEP` storms with Open-Meteo ERA5 archives across 350, 550, and 700 km shells logs `295` SLA breaches (`kp>=7`, `sep>=100pfu`, `drag_ratio>=5x`, `goodput<0.85`). The 300-trial Solar Cycle 25 Monte Carlo model outputs expected annual loss (`$562,420.87`), 95% VaR (`$1,225,459.28`), 99% TVaR (`$2,171,089.91`), and fair parametric annual premium (`$803,721.23`).

### 8. Dual-tier DuckDB + Supabase (`HeliosDC`) persistence and provenance ledger

![Supabase HeliosDC Status and SHA-256 Provenance Ledger](docs/assets/08-supabase-provenance-db.png)

Every simulation records deterministic `config_sha256`, `seed_manifest` hashes, package versions, and live API sync timestamps in DuckDB and mirrors rows to Supabase PostgreSQL + PostgREST (`omm_catalog_cache: 258`, `space_weather_observations: 76`, `site_weather_hourly: 1536`, `eonet_disaster_events: 20`, `simulation_runs: 32`, `emergency_triage_alerts: 280`).

## System architecture and repository map

```mermaid
flowchart TB
    APIs["Live APIs: CelesTrak (6 Groups), NASA EONET v3, Open-Meteo Forecast/Archive, NASA POWER, NOAA SWPC, NASA DONKI"]
    Cache["Dual Persistence: DuckDB Local Cache + Supabase HeliosDC (Supavisor PG + PostgREST)"]
    Core["5 Coupled Physics Engines: satkit SGP4/NRLMSISE-00, Stefan-Boltzmann Thermal, aep8 Radiation, 1550nm FSO/Ka-RF Link, MDAO"]
    Ops["Operational Solvers: EONET Edge Triage (Ed25519), Daylight ISL Migration, G5 Storm Risk MC, Sobol + NSGA-II"]
    UI["Surfaces: Typer/Rich CLI (helios), FastAPI (/api/* + /cesium/*), CesiumJS 3D/2D Flight-Software Workbench"]
    APIs --> Cache --> Core --> Ops --> UI
```

```text
Helios-DC/
├── src/helios_dc/
│   ├── models.py                  # Pydantic v2 schemas and Pint boundary unit validators
│   ├── config.py                  # SupabaseSettings (.env loader) and secret redaction
│   ├── cache.py                   # DuckDB cache, live API clients, and 7,200s CelesTrak TTL
│   ├── supabase_store.py          # Supavisor PostgreSQL + PostgREST dual-tier persistence
│   ├── entity_catalog.py          # Orbital elements, footprint geometry, and spacecraft metadata
│   ├── provenance.py              # SHA-256 provenance bundle and CSV/JSON exporters
│   ├── cli.py                     # Typer + Rich CLI (`helios`)
│   ├── api/app.py                 # FastAPI REST endpoints + static SPA and /cesium mount
│   ├── physics/
│   │   ├── orbit.py               # Engine 1: satkit SGP4, GCRF/ITRF/ENU, shadow, ISL LOS, NRLMSISE-00
│   │   ├── thermal_power.py       # Engine 2: Two-sided radiator balance, RC transient, battery DoD
│   │   ├── radiation.py           # Engine 3: Vectorized aep8, Al shielding, polar SEP, Young-Daly goodput
│   │   ├── link_budget.py         # Engine 4: ITU-R 1550nm FSO + Ka-band RF fallback + NVMe queue
│   │   └── coupled_runner.py      # Lockstep 4-engine time-stepping orchestrator
│   ├── ops/
│   │   ├── planetary_triage.py    # Live EONET + CelesTrak edge triage and Ed25519 signing
│   │   ├── daylight_migration.py  # 24-sat Starlink terminator/SAA ISL checkpoint sweep
│   │   └── storm_risk.py          # May 2024 G5 replay, live risk, and Monte Carlo VaR/TVaR
│   ├── mdao/economics.py          # LCOC, Hall-thruster dv OPEX, LBNL grid delay, Sobol, NSGA-II
│   └── scenarios/presets.py       # Four calibrated real-data presets
├── supabase/
│   ├── config.toml                # Supabase project link metadata (project_id tktjvhhksghdwubgzvkw)
│   └── migrations/0001_helios_dc_schema.sql
├── data/seeds/                    # Verbatim real-API fallback snapshots (16 JSON files)
├── web/                           # React 19 + TypeScript + Vite + CesiumJS workbench
└── tests/                         # 33 automated tests across 9 modules (including UI anti-slop)
```

## Governing physical equations

1. **Two-sided radiative thermal equilibrium (Engine 2).** Deployed radiator temperature $T_{\text{rad}}$ balances internal IT/bus waste heat plus solar, Earth albedo ($\rho_{\text{alb}} = 0.30$), and Earth planetary IR ($237\text{ W/m}^2$) loads across view factor $F_E = (R_E / (R_E + h))^2$:

$$P_{\text{IT}} + P_{\text{bus}} + \dot{Q}_{\text{sol}} + \dot{Q}_{\text{alb}} + \dot{Q}_{\text{plan}} = 2 \varepsilon_{\text{rad}} \sigma A_{\text{rad}} \left(T_{\text{rad}}^4 - T_{\text{space}}^4\right)$$

2. **Optical downlink link margin at $\lambda = 1550\text{ nm}$ (Engine 4).** Slant-path optical power combines ITU-R S.1590 free-space path loss, ITU-R P.1622-1 cubic-polynomial Mie aerosol extinction, layered tropospheric cloud optical depth ($\tau_H, \tau_M, \tau_L$), Carbonneau rain fade, and conditional Kim-Kruse visibility loss, falling back automatically to 26.5 GHz Ka-band RF under cloud cover:

$$P_{\text{rx}} = P_{\text{tx}} + G_{\text{tx}} + G_{\text{rx}} - L_p - 20\log_{10}\left(\frac{4\pi d_{\text{GS}}}{\lambda}\right) - L_{\text{mie}}(\theta_E) - L_{\text{cloud}}(\theta_E) - L_{\text{rain}}(\theta_E)$$

3. **Dynamic SEU checkpointing goodput (Engine 3).** Vectorized `aep8` proton/electron fluxes plus latitude-gated SEP protons determine SEU arrival rate $\lambda_{\text{SEU}}(t)$ and effective compute goodput $U_{\text{eff}}(t)$ via Young-Daly checkpoint overhead $\tau_{\text{ckpt}}$:

$$U_{\text{eff}}(t) = \text{clip}\left(1 - \sqrt{2 \lambda_{\text{SEU}}(t)\tau_{\text{ckpt}}} - \lambda_{\text{SEU}}(t)\tau_{\text{ckpt}},\; 0.05,\; 1.0\right)$$

4. **Communication-intensity feasibility ceiling (Engine 5).** A workload with downlink transfer per compute Joule $\Gamma = D_{\text{sg}} / E_{\text{IT}}$ closes operationally only when it stays below the weather- and pass-constrained constellation ceiling $\Gamma_{\max}(\Sigma)$:

$$\Gamma \le \Gamma_{\max}(\Sigma)$$

## Empirical API and astrodynamics pitfalls solved

| Issue Discovered | Root Cause | Fix Enforced in HELIOS-DC |
| :--- | :--- | :--- |
| `satkit` 8-hour propagation error | `satkit` treats naive `datetime` objects as local OS timezone (`UTC+8`) | `physics/orbit.py` rejects naive `datetime` objects and enforces `timezone.utc` |
| Open-Meteo ERA5 `visibility` crashes | `archive-api.open-meteo.com/v1/archive` returns `None` for hourly `visibility` | `link_budget.py` computes attenuation from `cloud_cover_low/mid/high` + rain and checks `visibility_m is not None` |
| NOAA SWPC schema mismatch | `noaa-planetary-k-index.json` uses `'time_tag'`/`'Kp'`, `f107_cm_flux.json` uses `'flux'`, `observed-solar-cycle-indices.json` uses `'time-tag'`/`'f10.7'` | `cache.py` normalizes all three JSON key formats |
| SGP4 `BSTAR` multi-year decay | Propagating Dec 2026 OMMs backward 2.5 years to May 2024 triggers false re-entry | Historical May 2024 storm runs align epoch to May 2024 shells while live runs align to OMM epochs |
| Supavisor `:6543` prepared statements | Transaction-mode pooling raises `DuplicatePreparedStatement` on `executemany` | `supabase_store.py` opens `psycopg.connect(..., prepare_threshold=None)` |
| CelesTrak IP bans | Rapid polling violates CelesTrak GP update policy | DuckDB enforces `>= 7200 s` TTL per group with verbatim `data/seeds/` fallback |

## Live APIs and Supabase (`HeliosDC`) database

### External live feeds

| Source | Endpoint / Groups | Refresh Policy |
| :--- | :--- | :--- |
| CelesTrak GP JSON | `tanager` (2), `stations` (18), `resource` (166), `starlink` (24 LEO slice), `weather` (24 LEO slice), `science` (24 LEO slice) | `7200 s` DuckDB TTL |
| NASA EONET v3 | `https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=20` | `900 s` TTL / `--live` |
| Open-Meteo Forecast & Archive | `api.open-meteo.com/v1/forecast` (`visibility` + layered clouds) & `archive-api.open-meteo.com/v1/archive` | Per-OGS & per-AOI caching |
| NASA POWER | `power.larc.nasa.gov/api/temporal/daily/point` (`ALLSKY_SFC_SW_DWN`, `CLOUD_AMT`) | Per-OGS daily verification |
| NOAA SWPC & NASA DONKI | `noaa-planetary-k-index.json`, `f107_cm_flux.json`, `DONKI/GST`, `DONKI/SEP` | `900 s` TTL + May 2024 seed |

### Supabase PostgreSQL schema (`0001_helios_dc_schema.sql`)

| Table | Primary Key | Stored Data |
| :--- | :--- | :--- |
| `public.omm_catalog_cache` | `(group_key, norad_cat_id)` | CelesTrak OMM JSONB elements, epochs, and source URLs |
| `public.space_weather_observations` | `(source, obs_time_utc)` | NOAA SWPC `Kp` / `F10.7` and DONKI storm records |
| `public.site_weather_hourly` | `(site_id, obs_time_utc, source)` | Hourly layered clouds, precipitation, and visibility per OGS |
| `public.eonet_disaster_events` | `eonet_id` | Active NASA EONET natural disaster coordinates and categories |
| `public.simulation_runs` | `run_id` (`UUID`) | Coupled simulation `summary_json` and `provenance_json` |
| `public.emergency_triage_alerts` | `alert_id` (`UUID`) | Signed Ed25519 triage payloads, latency savings, and verification state |

## Setup, CLI, API, and tests

### Quick start

```powershell
uv sync --dev
Copy-Item .env.example .env
uv run pytest -v
uv run helios sync --live
uv run helios db migrate
uv run helios serve --port 8000
```

Open `http://127.0.0.1:8000` in a browser after starting `helios serve`. Never commit `.env` to Git.

### CLI reference (`uv run helios ...`)

| Command | Action |
| :--- | :--- |
| `helios presets` | List the 4 calibrated real-data presets |
| `helios sync [--live]` | Refresh CelesTrak, EONET, Open-Meteo, NASA POWER, NOAA, and DONKI feeds into DuckDB and Supabase |
| `helios db status` | Inspect redacted PostgreSQL and PostgREST connectivity and live row counts |
| `helios db migrate` | Apply `0001_helios_dc_schema.sql` and mirror cached DuckDB datasets to Supabase |
| `helios run <preset> [--export-dir outputs]` | Run full coupled 5-engine simulation, export SHA-256 JSON + CSV, and persist to Supabase |
| `helios triage [--duration 180]` | Match real EO satellites over active EONET events and sign alerts with Ed25519 |
| `helios migrate [--duration 120]` | Sweep Starlink checkpoint sizes (0.05 to 250 GB) for eclipse/SAA battery deletion |
| `helios storm [--mode may2024_g5\|live_current]` | Replay May 2024 G5 storm or live NOAA conditions with Monte Carlo VaR/TVaR pricing |
| `helios mdao [--sobol-samples 64] [--pareto-gen 15]` | Compute `SALib` Sobol indices and `pymoo` NSGA-II Pareto frontier |
| `helios serve [--host 127.0.0.1] [--port 8000]` | Serve FastAPI backend and built CesiumJS workbench |

### FastAPI endpoints

- `GET /api/health` returns service health, redacted Supabase status, and DuckDB feed lineage.
- `GET /api/presets` and `GET /api/constellations` return benchmark presets and live cached CelesTrak constellation metadata.
- `GET /api/live-feeds` returns active NASA EONET disasters, latest NOAA space weather, OMM group summaries, and OGS Open-Meteo conditions.
- `POST /api/simulate` runs a coupled simulation for any `preset_id` and optional `constellation_group` override, returning telemetry, `sat_metadata`, `station_metadata`, economics, and provenance.
- `POST /api/ops/triage`, `POST /api/ops/migration`, `POST /api/ops/storm`, and `POST /api/mdao/analyze` expose the operational and optimization solvers.
- `POST /api/cache/sync` and `POST /api/db/migrate` trigger live API refreshes and Supabase schema syncs.

### Frontend build and verification

```powershell
cd web
npm install
npm run build
```

Running `uv run pytest -v` executes 33 automated tests across 9 files covering SGP4/NRLMSISE-00 physics, Stefan-Boltzmann thermal conservation, `aep8` SAA radiation, ITU-R optical/RF attenuation, DuckDB caching, Supabase configuration/redaction, operational solvers, FastAPI/CLI integration, and [test_ui_anti_slop.py](tests/test_ui_anti_slop.py) UI invariants. Before public internet deployment, restrict `anon` RLS policies in [supabase/migrations/0001_helios_dc_schema.sql](supabase/migrations/0001_helios_dc_schema.sql) to `SELECT`-only and add authentication in front of mutating API endpoints.

See [idea.md](idea.md) for extended background and equation derivations.
