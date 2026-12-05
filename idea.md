# HELIOS-DC: Coupled Space-Edge Physics, Planetary Emergency Triage & Orbital Compute Workbench

HELIOS-DC is an open-source, deterministic, live-API-coupled physics engine, operational solver suite, CLI/API, and 3D Mission Control Workbench built to evaluate and schedule orbital edge compute under real physical constraints.

## 1. Global Needs Grounding (2025-2026)

1. **Humanitarian and climate disaster latency (hours to minutes).** Initiatives such as the Earth Fire Alliance (FireSat 5x5 m spot fires), Carbon Mapper (Tanager 426-band hyperspectral methane plumes), and UN-SPIDER / International Charter rapid flood mapping face severe downlink bottlenecks. Satellites overfly open oceans or cloud decks for most of every orbit while raw cubes exceed X-band and Ka-band pass capacity, creating 4 to 48 hour response delays. Running onboard AI triage on space-edge nodes (demonstrated by ESA Phi-sat-2 and Aethero) compresses gigabytes of raw frames into 5 KB Ed25519-signed alerts routed over 1550 nm optical inter-satellite links (ISLs) to the first clear-sky optical ground station (OGS).
2. **Solar maximum satellite survival and the LEO insurance crisis.** Solar Cycle 25 peak storms, exemplified by the May 10-13, 2024 G5 superstorm, heat the thermosphere, multiply LEO drag by 3x to 10x, amplify single-event upsets (SEUs) across the South Atlantic Anomaly (SAA) and polar caps, and disrupt RF/optical links simultaneously. Under 2% of active LEO spacecraft carry traditional indemnity insurance because correlated fleet storms defeat standard underwriting.
3. **Terrestrial grid-delay arbitrage vs. honest orbital unit economics.** Lawrence Berkeley National Laboratory's *Queued Up* (2026 edition) documents over 2,060 GW of generation and storage waiting in US interconnection queues with a 61-month median timeline, while the IEA projects global data center electricity demand climbing from 485 TWh in 2025 toward 950 TWh by 2030. Hardware demonstrators (Starcloud-1 with an Nvidia H100, Axiom AxDCU-1/kepler ODC nodes, Zhejiang Lab's Three-Body Computing Constellation, and Google Project Suncatcher) prove orbital silicon runs in space, yet launch mass ($100 to $7,000 USD/kg), $T_{\text{rad}}^4$ radiator area, and optical cloud blackouts bound where orbital compute beats Earth.

## 2. Three-Layer Architecture

HELIOS-DC unifies five coupled physics engines, three operational solvers, and a live 3D workbench under one deterministic data model.

### Layer 1: Five Coupled Physics Engines (`src/helios_dc/physics/`)

| Engine | Primary Library & Live APIs | Coupled Physical Outputs |
| :--- | :--- | :--- |
| 1. Orbit, Eclipse & Drag | `satkit` (SGP4 + NRLMSISE-00 + ITRF/ENU) + CelesTrak OMM + NOAA SWPC | ECI/ITRF states, WGS-84 coordinates, umbra/penumbra shadow fraction $\nu \in [0, 1]$, pairwise ISL line-of-sight ($r_{\min} \ge R_E + 80\text{ km}$), topocentric passes, storm-scaled drag $\Delta v$. |
| 2. Thermal, Power & Battery | Two-sided Stefan-Boltzmann radiator + RC transient + Li-ion cycle model | Solar BOL/EOL generation, radiator temperature $T_{\text{rad}}$, automatic GPU thermal throttling, eclipse battery DoD, cycle fade, mass breakdown. |
| 3. Radiation & Goodput | `aep8` (NASA AE-8/AP-8 + IGRF) + NASA DONKI SEP/GST | Trapped $>10\text{ MeV}$ proton & $>1\text{ MeV}$ electron flux along ground track, polar SEP injection, Young-Daly checkpoint interval $\tau_{\text{opt}}$, net goodput $U_{\text{eff}}(t)$. |
| 4. Optical + RF Link & Buffer | Custom 1550 nm FSO solver + ITU-R P.838 Ka/X RF fallback + Open-Meteo ERA5/Forecast | ITU-R S.1590 FSPL, ITU-R P.1622 Mie polynomial extinction, layered cloud attenuation, rain fade, adaptive data rate, greedy multi-site OGS assignment, NVMe queue $B(t)$, empirical ceiling $\Gamma_{\max}$. |
| 5. MDAO & Economics | `SALib` (Sobol) + `pymoo` (NSGA-II) | Levelized Cost of Compute ($\text{LCOC}$ in USD/GPU-hr), specific mass $m_{\text{kW}}$ (kg/kW), $\Gamma \le \Gamma_{\max}$ feasibility gate, terrestrial grid-delay breakeven, Pareto front. |

### Layer 2: Operational World-Impact Solvers (`src/helios_dc/ops/`)

- **Planetary Emergency & Climate Edge-Triage (`planetary_triage.py`):** Evaluates passes over active Crisis AOIs (California Wildfire, Permian Methane Super-Emitter, Strait of Malacca Dark Vessel, Valencia Flash Flood, Amazon Logging, Coral Sea Bleaching). Contrasts raw hyperspectral downlink wait times against onboard cloud masking, 157-TOPS AI triage, in-orbit Ed25519 signature attestation (`cryptography`), and multi-hop optical ISL relay to clear-sky OGS terminals.
- **Terminator & SAA Daylight Live-Migration (`daylight_migration.py`):** Predicts umbra and SAA entry ahead of time, solves shortest-path optical ISL handoffs to sunlit peers with thermal/power headroom, sweeps checkpoint state sizes ($10\text{ MB}$ to $500\text{ GB}$), and computes exact battery mass deleted (kg), solar area saved ($\text{m}^2$), launch CAPEX saved, and the crossover state size $S_{\max}$.
- **Space-Weather Survival & Parametric Risk Underwriter (`storm_risk.py`):** Replays the May 10-13, 2024 G5 storm and Monte Carlo Solar Cycle 25 ensembles over 350, 550, and 700 km shells. Evaluates parametric SLA breach triggers (`Kp >= 7.0`, `SEP >= 100 pfu`, `fleet_goodput < 0.65`) and generates expected annual loss, 99% VaR/TVaR loss-exceedance curves, and safe-mode advisories.

### Layer 3: CLI, FastAPI & 3D Workbench (`src/helios_dc/cli.py`, `api/`, `web/`)

- **Typer + Rich CLI (`helios`):** Commands `presets`, `sync`, `run`, `triage`, `migrate`, `storm`, `mdao`, and `serve`.
- **FastAPI Server:** Exposes JSON simulation, triage, migration, storm, MDAO, and cache sync endpoints and serves the compiled static web workbench from `/`.
- **React + TypeScript + Three.js 3D Twin:** Renders propagated orbits, Earth terminator shading, SAA radiation zone, ISL laser beams, color-coded optical/RF/blocked ground stations, Crisis AOI beacons, synchronized telemetry plots, Sobol sensitivity bars, and NSGA-II Pareto charts.

## 3. Governing Physical Equations

**Radiative Thermal Equilibrium (Engine 2).** Every kilowatt of orbital IT and bus power rejects internal dissipation plus solar, Earth albedo, and planetary infrared loads via two-sided thermal radiation:

$$P_{\text{IT}} + P_{\text{bus}} + \dot{Q}_{\text{sol}} + \dotQ_{\text{alb}} + \dot{Q}_{\text{plan}} = \varepsilon \sigma A_{\text{rad}} \left(T_{\text{rad}}^4 - T_{\text{space}}^4\right)$$

**Optical Downlink Margin at $\lambda = 1550\text{ nm}$ (Engine 4).** Received optical power across elevation angle $\theta_E$ combines ITU-R S.1590 free-space path loss, ITU-R P.1622 cubic-polynomial Mie extinction $\tau'_{\text{Mie}}(h_{\text{GS}}, \lambda)$, layered tropospheric cloud optical depth ($\tau_H, \tau_M, \tau_L$), and Carbonneau rain attenuation:

$$P_{\text{rx}} = P_{\text{tx}} + \eta_{\text{tx}} + \eta_{\text{rx}} + G_{\text{tx}} + G_{\text{rx}} - L_{p} - 20\log_{10}\left(\frac{4\pi d_{\text{GS}}}{\lambda}\right) - L_{\text{mie}}(\theta_E) - L_{\text{cloud}}(\theta_E) - L_{\text{rain}}(\theta_E)$$

**Communication-Intensity Ceiling (Engine 5).** A workload with downlink bytes per Joule $\Gamma = D_{\text{sg}} / E_{\text{IT}}$ closes operationally only when:

$$\Gamma \le \Gamma_{\max}(\Sigma)$$

## 4. Verified API & Library Discoveries (Ground Truth)

Probing the live APIs and Python wheels on Windows Python 3.13 surfaced four critical engineering constraints built directly into HELIOS-DC:

1. **`satkit` naive datetime offset:** `satkit` treats naive `datetime` instances as local host time (`UTC+08:00` here). All orbit boundary functions reject naive `datetime` objects and enforce `timezone.utc`.
2. **Open-Meteo ERA5 `visibility=None`:** `archive-api.open-meteo.com/v1/archive` returns `None` for hourly `visibility` while providing valid `cloud_cover`, `cloud_cover_low`, `cloud_cover_mid`, `cloud_cover_high`, `precipitation`, and `relative_humidity_2m`. Engine 4 computes attenuation from layered clouds and rain first and applies Kim-Kruse visibility scattering only when `visibility` is present.
3. **NOAA SWPC heterogeneous JSON keys:** `noaa-planetary-k-index.json` uses `'time_tag'` and `'Kp'`; `f107_cm_flux.json` uses `'time_tag'` and `'flux'`; `observed-solar-cycle-indices.json` uses `'time-tag'` and `'f10.7'`.
4. **CelesTrak rate-limit and offline determinism:** DuckDB enforces a 7,200-second cooldown on CelesTrak GP queries, while `data/seeds/` stores committed real-world snapshots so tests and offline runs reproduce identically.

## 5. Calibrated Benchmark Scenarios

1. `tanager-firesat-triage`: 426-band hyperspectral and 5x5 m wildfire edge triage across active Crisis AOIs.
2. `sso-1mw-daylight-cluster`: 1 MW dawn-dusk SSO vs. 550 km inclined shell with and without Daylight ISL live migration.
3. `may2024-g5-superstorm`: Historical May 10-13, 2024 G5 storm replay quantifying drag $\Delta v$, SEP/SAA goodput drop, and parametric SLA breaches.
4. `grid-delay-mdao-trade`: Orbital vs. 61-month grid-delayed terrestrial AI data center Sobol sensitivity and NSGA-II Pareto front.
