# HELIOS-DC

Coupled space-edge physics engine, planetary emergency triage solver, space-weather risk modeler, and 3D orbital workbench.

## Why this exists

HELIOS-DC addresses three operational bottlenecks in orbital computing and Earth observation:

1. **Disaster and climate latency.** Wildfire detectors (FireSat 5x5 m class) and hyperspectral methane trackers (Carbon Mapper Tanager 426-band class) capture far more raw imagery than X-band and Ka-band ground passes can downlink. Onboard AI triage paired with cryptographic Ed25519 signing and multi-hop 1550 nm optical inter-satellite link (ISL) relay cuts alert latency from hours to minutes.
2. **Solar maximum risk and the LEO insurance gap.** Geomagnetic storms increase thermospheric neutral density by 3x to 10x, amplify polar solar energetic particle (SEP) upset rates, and black out optical ground stations while fewer than 2% of LEO satellites carry traditional coverage.
3. **Grid-delayed terrestrial compute vs. orbital physics.** With over 2,060 GW queued for US grid interconnection at a 61-month median wait (LBNL), HELIOS-DC enforces Stefan-Boltzmann radiative heat rejection, eclipse battery fade, ITU-R optical link attenuation, and the communication-intensity ceiling ($\Gamma \le \Gamma_{\max}$) so teams can separate viable orbital edge workloads from bandwidth-starved cloud clusters.

## Architecture

- **Physics core (`src/helios_dc/physics/`):** `satkit` SGP4 propagation and NRLMSISE-00 drag, two-sided radiator thermal-power transient balance, `aep8` trapped radiation plus DONKI SEP checkpoint overhead, ITU-R S.1590/P.1622/P.1814 1550 nm optical link solver with Ka/X-band RF fallback, and stateful NVMe buffering.
- **Operational solvers (`src/helios_dc/ops/`, `src/helios_dc/mdao/`):** Planetary Emergency Triage with Ed25519 attestation, Terminator/SAA Daylight Live-Migration, May 2024 G5 Superstorm replay and parametric risk underwriting, plus `SALib` Sobol sensitivity and `pymoo` NSGA-II Pareto optimization.
- **Surfaces (`src/helios_dc/cli.py`, `src/helios_dc/api/app.py`, `web/`):** Typer/Rich CLI (`helios`), FastAPI REST server, and React + TypeScript + Three.js 3D Mission Control Workbench.

## Quick start

```powershell
uv sync --dev
uv run pytest -v
uv run helios presets
uv run helios serve --port 8000
```

See [idea.md](idea.md) for the full technical blueprint, governing equations, and verified API schemas.
