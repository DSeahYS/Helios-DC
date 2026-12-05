from __future__ import annotations

import csv
from pathlib import Path
from typing import Literal

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from helios_dc.cache import CELESTRAK_GROUP_URLS, DEFAULT_OGS_STATIONS, HeliosDataCache
from helios_dc.config import redact_secret_text
from helios_dc.mdao.economics import (
    evaluate_orbital_vs_terrestrial,
    run_pareto_optimization,
    run_sobol_sensitivity,
)
from helios_dc.models import TimestepTelemetry
from helios_dc.ops.daylight_migration import run_daylight_migration
from helios_dc.ops.planetary_triage import run_planetary_triage
from helios_dc.ops.storm_risk import run_storm_risk_analysis
from helios_dc.physics.coupled_runner import run_coupled_simulation
from helios_dc.provenance import export_provenance_bundle
from helios_dc.scenarios.presets import PRESETS, build_simulation_config
from helios_dc.supabase_store import SupabaseStore, sync_cache_to_supabase

app = typer.Typer(
    name="helios",
    help="Helios-DC coupled orbital compute physics, emergency edge-triage, and MDAO CLI.",
    no_args_is_help=True,
)
db_app = typer.Typer(help="Supabase PostgreSQL / PostgREST status and migration commands.")
app.add_typer(db_app, name="db")

console = Console()


def _write_telemetry_csv(telemetry: list[TimestepTelemetry], csv_path: Path) -> Path:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "t_idx",
        "timestamp_utc",
        "sat_idx",
        "sat_name",
        "lat_deg",
        "lon_deg",
        "alt_km",
        "sun_fraction",
        "is_saa",
        "drag_accel_m_s2",
        "radiator_temp_k",
        "thermal_throttled",
        "it_power_actual_kw",
        "solar_power_kw",
        "battery_soc",
        "proton_flux_cm2_s",
        "electron_flux_cm2_s",
        "seu_rate_per_s",
        "goodput_u_eff",
        "best_ogs_id",
        "best_link_mode",
        "optical_margin_db",
        "rf_margin_db",
        "downlink_gbps",
        "nvme_buffer_tb",
        "nvme_dropped_gb",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for step in telemetry:
            ts_iso = step.timestamp_utc.isoformat()
            for s_idx, sat_name in enumerate(step.sat_names):
                writer.writerow(
                    {
                        "t_idx": step.t_idx,
                        "timestamp_utc": ts_iso,
                        "sat_idx": s_idx,
                        "sat_name": sat_name,
                        "lat_deg": step.lat_deg[s_idx],
                        "lon_deg": step.lon_deg[s_idx],
                        "alt_km": step.alt_km[s_idx],
                        "sun_fraction": step.sun_fraction[s_idx],
                        "is_saa": step.is_saa[s_idx],
                        "drag_accel_m_s2": step.drag_accel_m_s2[s_idx],
                        "radiator_temp_k": step.radiator_temp_k[s_idx],
                        "thermal_throttled": step.thermal_throttled[s_idx],
                        "it_power_actual_kw": step.it_power_actual_kw[s_idx],
                        "solar_power_kw": step.solar_power_kw[s_idx],
                        "battery_soc": step.battery_soc[s_idx],
                        "proton_flux_cm2_s": step.proton_flux_cm2_s[s_idx],
                        "electron_flux_cm2_s": step.electron_flux_cm2_s[s_idx],
                        "seu_rate_per_s": step.seu_rate_per_s[s_idx],
                        "goodput_u_eff": step.goodput_u_eff[s_idx],
                        "best_ogs_id": step.best_ogs_id[s_idx] or "",
                        "best_link_mode": step.best_link_mode[s_idx],
                        "optical_margin_db": step.optical_margin_db[s_idx],
                        "rf_margin_db": step.rf_margin_db[s_idx],
                        "downlink_gbps": step.downlink_gbps[s_idx],
                        "nvme_buffer_tb": step.nvme_buffer_tb[s_idx],
                        "nvme_dropped_gb": step.nvme_dropped_gb[s_idx],
                    }
                )
    return csv_path


@app.command("presets")
def cmd_presets() -> None:
    """List available real-data benchmark simulation presets."""
    table = Table(title="Helios-DC Real-Data Presets")
    table.add_column("Preset ID", style="cyan", no_wrap=True)
    table.add_column("Title", style="bold")
    table.add_column("Duration (min)", justify="right")
    table.add_column("Step (s)", justify="right")
    table.add_column("Data Sources")

    for preset in PRESETS.values():
        table.add_row(
            preset.preset_id,
            preset.title,
            f"{preset.default_duration_minutes:.0f}",
            f"{preset.default_step_seconds:.0f}",
            ", ".join(preset.data_sources),
        )
    console.print(table)


@app.command("sync")
def cmd_sync(
    live: bool = typer.Option(False, "--live", help="Force refresh of live API feeds."),
) -> None:
    """Sync CelesTrak, NOAA SWPC, NASA EONET/DONKI/POWER, and Open-Meteo into DuckDB and Supabase."""
    store = SupabaseStore()
    with HeliosDataCache() as cache:
        sync_statuses = cache.sync_live_data(force=live)
        lineage = cache.get_api_lineage()
        omm_counts = {g: len(cache.get_omm_records(g)) for g in CELESTRAK_GROUP_URLS}
        eonet_count = len(cache.get_active_eonet_aois(limit=50))
        sw_count = len(cache.get_space_weather_series())
        storm_count = len(cache.get_may2024_storm_series())
        ogs_wx_count = sum(len(cache.get_site_weather(st.id)) for st in DEFAULT_OGS_STATIONS)
        sb_sync = (
            sync_cache_to_supabase(cache, store)
            if store.status().get("connected")
            else {"synced": False, "reason": "supabase_not_connected"}
        )

    feed_table = Table(title="Helios-DC Data Feed Sync & Lineage")
    feed_table.add_column("Feed / Cache Key", style="cyan")
    feed_table.add_column("Status", style="green")
    feed_table.add_column("Source")
    feed_table.add_column("HTTP", justify="right")
    feed_table.add_column("Last Live Sync (UTC)")

    for key, meta in sorted(lineage.items()):
        feed_table.add_row(
            key,
            str(meta.get("status", "")),
            str(meta.get("source", "")),
            str(meta.get("http_status") or "-"),
            str(meta.get("last_live_sync_utc") or meta.get("last_loaded_utc") or "-"),
        )
    console.print(feed_table)

    count_table = Table(title="DuckDB Cached Record Counts")
    count_table.add_column("Dataset", style="cyan")
    count_table.add_column("Count", justify="right")
    for grp, cnt in omm_counts.items():
        count_table.add_row(f"celestrak:{grp}", str(cnt))
    count_table.add_row("nasa:eonet_open", str(eonet_count))
    count_table.add_row("noaa:swpc_latest", str(sw_count))
    count_table.add_row("nasa:donki_may2024", str(storm_count))
    count_table.add_row("open_meteo:ogs_hourly", str(ogs_wx_count))
    count_table.add_row("sync_results", str(len(sync_statuses)))
    count_table.add_row("supabase_synced", str(sb_sync.get("synced", False)))
    console.print(count_table)


@db_app.command("status")
def cmd_db_status() -> None:
    """Display redacted Supabase PostgreSQL and PostgREST connectivity status."""
    store = SupabaseStore()
    status = store.status()

    table = Table(title=f"Supabase Status ({status['project_name']})")
    table.add_column("Field", style="cyan")
    table.add_column("Value")
    for key in (
        "project_name",
        "key_name",
        "connected",
        "postgres_connected",
        "rest_connected",
        "has_url",
        "has_publishable_key",
        "has_database_url",
        "missing",
        "table_counts",
        "error",
    ):
        table.add_row(key, redact_secret_text(str(status.get(key)), store.settings))
    console.print(table)


@db_app.command("migrate")
def cmd_db_migrate() -> None:
    """Apply Supabase SQL migrations and mirror cached DuckDB feeds."""
    store = SupabaseStore()
    status = store.status()
    if not status.get("has_url") or not status.get("has_database_url"):
        missing = status.get("missing") or ["SUPABASE_URL", "DATABASE_URL / SUPABASE_DB_PASSWORD"]
        console.print(
            Panel(
                "Supabase is not fully configured for PostgreSQL migrations.\n"
                f"Missing configuration: {', '.join(missing)}\n"
                "Set SUPABASE_URL and DATABASE_URL (or SUPABASE_DB_PASSWORD) in .env to run migrations.",
                title="Supabase Migration Skipped",
                border_style="yellow",
            )
        )
        return

    try:
        mig_res = store.apply_migrations()
    except Exception as exc:
        console.print(
            Panel(
                f"Migration failed: {redact_secret_text(str(exc), store.settings)}",
                title="Supabase Migration Error",
                border_style="red",
            )
        )
        raise typer.Exit(code=1) from exc

    with HeliosDataCache() as cache:
        sync_res = sync_cache_to_supabase(cache, store)

    table = Table(title="Supabase Migration & Sync Result")
    table.add_column("Item", style="cyan")
    table.add_column("Result")
    table.add_row("migration_applied", str(mig_res.get("applied")))
    table.add_row("migration_path", str(mig_res.get("migration_path")))
    table.add_row("cache_synced", str(sync_res.get("synced")))
    if sync_res.get("synced"):
        table.add_row("omm_counts", str(sync_res.get("omm_counts")))
        table.add_row("eonet_count", str(sync_res.get("eonet_count")))
    console.print(table)


@app.command("run")
def cmd_run(
    preset_id: str = typer.Argument(..., help="Preset ID from `helios presets`."),
    export_dir: Path = typer.Option(Path("outputs"), "--export-dir", help="Export directory."),
) -> None:
    """Run coupled physics simulation, evaluate economics, and export provenance & telemetry."""
    if preset_id not in PRESETS:
        console.print(f"[red]Unknown preset '{preset_id}'. Available: {', '.join(PRESETS)}[/red]")
        raise typer.Exit(code=2)

    store = SupabaseStore()
    with HeliosDataCache() as cache:
        config = build_simulation_config(preset_id, cache=cache)
        telemetry, summary, provenance = run_coupled_simulation(config, cache=cache)

    econ = evaluate_orbital_vs_terrestrial(
        summary=summary,
        satellite=config.satellite,
        workload_gamma_bits_per_j=config.workload_gamma_bits_per_j,
    )

    export_dir.mkdir(parents=True, exist_ok=True)
    prov_path = export_provenance_bundle(provenance, export_dir / f"{preset_id}_provenance.json")
    csv_path = _write_telemetry_csv(telemetry, export_dir / f"{preset_id}_telemetry.csv")

    sb_saved = False
    if store.status().get("connected"):
        store.save_simulation_run(
            provenance.model_dump(mode="json"),
            summary.model_dump(mode="json"),
        )
        sb_saved = True

    table = Table(title=f"Coupled Simulation Summary: {preset_id}")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")
    table.add_row("Duration (min)", f"{summary.duration_minutes:.1f}")
    table.add_row("Mean Sun Fraction", f"{summary.mean_sun_fraction:.4f}")
    table.add_row("Mean Goodput U_eff", f"{summary.mean_goodput_u_eff:.4f}")
    table.add_row("Mean Radiator Temp (K)", f"{summary.mean_radiator_temp_k:.2f}")
    table.add_row("Min Battery SoC", f"{summary.min_battery_soc:.4f}")
    table.add_row("Annualized Drag dV (m/s/yr)", f"{summary.annualized_drag_dv_m_s_yr:.4f}")
    table.add_row("Optical Availability (%)", f"{summary.optical_availability_pct:.2f}")
    table.add_row("RF Fallback (%)", f"{summary.rf_fallback_pct:.2f}")
    table.add_row("Blackout (%)", f"{summary.blackout_pct:.2f}")
    table.add_row("Total Downlinked (GB)", f"{summary.total_downlinked_gb:.2f}")
    table.add_row("Orbital LCOC ($/GPU-hr)", f"${econ.orbital_lcoc_usd_per_gpu_hr:.4f}")
    table.add_row("Terrestrial LCOC ($/GPU-hr)", f"${econ.terrestrial_lcoc_usd_per_gpu_hr:.4f}")
    table.add_row("Orbital Advantage (%)", f"{econ.orbital_advantage_pct:.2f}%")
    table.add_row("Provenance JSON", str(prov_path))
    table.add_row("Telemetry CSV", str(csv_path))
    table.add_row("Supabase Saved", str(sb_saved))
    console.print(table)


@app.command("triage")
def cmd_triage(
    duration: float = typer.Option(180.0, "--duration", help="Propagation duration in minutes."),
) -> None:
    """Run real CelesTrak + NASA EONET planetary emergency edge-triage solver."""
    store = SupabaseStore()
    with HeliosDataCache() as cache:
        report = run_planetary_triage(cache=cache, store=store, duration_minutes=duration)

    table = Table(
        title=(
            f"Planetary Emergency Edge Triage ({report.aois_observed}/{report.aois_evaluated} "
            f"EONET Events Observed, Speedup {report.mean_speedup_factor:.1f}x)"
        )
    )
    table.add_column("EONET ID", style="cyan")
    table.add_column("Disaster Title")
    table.add_column("Satellite (NORAD)")
    table.add_column("HELIOS (min)", justify="right")
    table.add_column("Raw (min)", justify="right")
    table.add_column("BW Saved (%)", justify="right")
    table.add_column("Ed25519", justify="center")

    for alert in report.alerts:
        table.add_row(
            alert.eonet_id,
            alert.disaster_title[:38],
            f"{alert.satellite_name} ({alert.norad_cat_id})",
            f"{alert.latency_minutes:.2f}",
            f"{alert.raw_latency_minutes:.2f}",
            f"{alert.bandwidth_saved_pct:.5f}%",
            "VERIFIED" if alert.verified else "FAILED",
        )
    console.print(table)


@app.command("migrate")
def cmd_migrate(
    duration: float = typer.Option(120.0, "--duration", help="Propagation duration in minutes."),
) -> None:
    """Run daylight compute live-migration sweep on real 24-sat Starlink OMM slice."""
    with HeliosDataCache() as cache:
        report = run_daylight_migration(cache=cache, duration_minutes=duration)

    table = Table(
        title=(
            f"Daylight Compute Live-Migration ({report.constellation_size} Starlink Sats, "
            f"ISL Reach {report.isl_reachability_pct:.1f}%, Max Viable {report.max_viable_state_gb:.1f} GB)"
        )
    )
    table.add_column("State Size (GB)", justify="right", style="cyan")
    table.add_column("Transfer (s)", justify="right")
    table.add_column("Battery Deleted (kg)", justify="right")
    table.add_column("Solar Saved (m^2)", justify="right")
    table.add_column("CAPEX Saved ($)", justify="right")
    table.add_column("LCOC Delta ($/hr)", justify="right")
    table.add_column("Viable", justify="center")

    for pt in report.sweep:
        table.add_row(
            f"{pt.state_size_gb:.2f}",
            f"{pt.transfer_duration_s:.2f}",
            f"{pt.battery_mass_deleted_kg:.2f}",
            f"{pt.solar_area_saved_m2:.2f}",
            f"${pt.launch_capex_saved_usd:,.2f}",
            f"{pt.lcoc_delta_usd_per_gpu_hr:+.4f}",
            "YES" if pt.viable else "NO",
        )
    console.print(table)


@app.command("storm")
def cmd_storm(
    mode: Literal["may2024_g5", "live_current"] = typer.Option(
        "may2024_g5", "--mode", help="Storm replay mode: may2024_g5 or live_current."
    ),
) -> None:
    """Run space-weather storm replay, parametric SLA breach check, and Monte Carlo VaR."""
    with HeliosDataCache() as cache:
        report = run_storm_risk_analysis(cache=cache, mode=mode)

    summary_table = Table(title=f"Space-Weather Risk Summary ({report.mode})")
    summary_table.add_column("Metric", style="cyan")
    summary_table.add_column("Value", justify="right")
    summary_table.add_row("Peak Kp", f"{report.peak_kp:.2f}")
    summary_table.add_row("Peak F10.7 (sfu)", f"{report.peak_f107:.1f}")
    summary_table.add_row("Peak SEP (pfu)", f"{report.peak_sep_pfu:.1f}")
    summary_table.add_row("Total Breaches", str(report.total_breaches))
    summary_table.add_row("Triggered Rules", ", ".join(report.triggered_rules) or "none")
    summary_table.add_row("Expected Annual Loss", f"${report.expected_annual_loss_usd:,.2f}")
    summary_table.add_row("95% VaR", f"${report.var_95_usd:,.2f}")
    summary_table.add_row("99% TVaR", f"${report.tvar_99_usd:,.2f}")
    summary_table.add_row("Fair Parametric Premium", f"${report.fair_parametric_premium_usd:,.2f}")
    console.print(summary_table)

    shell_table = Table(title="Orbital Shell Storm Drag & Goodput")
    shell_table.add_column("Altitude (km)", justify="right", style="cyan")
    shell_table.add_column("Mean Drag Ratio", justify="right")
    shell_table.add_column("Peak Drag Ratio", justify="right")
    shell_table.add_column("Storm dV (m/s)", justify="right")
    shell_table.add_column("Min Goodput", justify="right")
    shell_table.add_column("Breaches", justify="right")
    for sm in report.shell_metrics:
        shell_table.add_row(
            f"{sm.altitude_km:.0f}",
            f"{sm.mean_drag_ratio:.2f}x",
            f"{sm.peak_drag_ratio:.2f}x",
            f"{sm.storm_drag_dv_m_s:.4f}",
            f"{sm.min_goodput_u_eff:.4f}",
            str(sm.breach_count),
        )
    console.print(shell_table)


@app.command("mdao")
def cmd_mdao(
    sobol_samples: int = typer.Option(64, "--sobol-samples", help="Saltelli base sample count."),
    pareto_gen: int = typer.Option(15, "--pareto-gen", help="NSGA-II generations."),
) -> None:
    """Run SALib Sobol sensitivity and pymoo NSGA-II multi-objective trade study."""
    sobol = run_sobol_sensitivity(n_samples=sobol_samples)
    pareto = run_pareto_optimization(pop_size=24, n_gen=pareto_gen)

    sobol_table = Table(title=f"Sobol Sensitivity (N={sobol.n_samples}, Top={sobol.top_parameter})")
    sobol_table.add_column("Parameter", style="cyan")
    sobol_table.add_column("S1", justify="right")
    sobol_table.add_column("ST", justify="right")
    for name in sorted(sobol.parameter_names, key=lambda k: sobol.st[k], reverse=True):
        sobol_table.add_row(name, f"{sobol.s1[name]:.4f}", f"{sobol.st[name]:.4f}")
    console.print(sobol_table)

    pareto_table = Table(
        title=f"NSGA-II Pareto Front ({pareto.n_solutions} Non-Dominated Designs)"
    )
    pareto_table.add_column("Corner", style="cyan")
    pareto_table.add_column("Alt (km)", justify="right")
    pareto_table.add_column("Rad (m^2)", justify="right")
    pareto_table.add_column("IT (kW)", justify="right")
    pareto_table.add_column("Mass (kg)", justify="right")
    pareto_table.add_column("LCOC ($/hr)", justify="right")
    pareto_table.add_column("kg/kW", justify="right")

    for label, pt in (
        ("Min LCOC", pareto.best_lcoc_point),
        ("Min Specific Mass", pareto.best_specific_mass_point),
    ):
        pareto_table.add_row(
            label,
            f"{pt.altitude_km:.1f}",
            f"{pt.radiator_area_m2:.1f}",
            f"{pt.it_power_kw:.1f}",
            f"{pt.total_mass_kg:.1f}",
            f"${pt.lcoc_usd_per_gpu_hr:.4f}",
            f"{pt.specific_mass_kg_per_kw:.2f}",
        )
    console.print(pareto_table)


@app.command("serve")
def cmd_serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host address."),
    port: int = typer.Option(8000, "--port", help="Bind TCP port."),
) -> None:
    """Start FastAPI + React 3D Orbital Workbench server."""
    uvicorn.run("helios_dc.api.app:app", host=host, port=port)


if __name__ == "__main__":
    app()
