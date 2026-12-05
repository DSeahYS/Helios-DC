from __future__ import annotations

from pathlib import Path

from helios_dc.cache import HeliosDataCache
from helios_dc.mdao import (
    evaluate_orbital_vs_terrestrial,
    run_pareto_optimization,
    run_sobol_sensitivity,
)
from helios_dc.ops import (
    run_daylight_migration,
    run_planetary_triage,
    run_storm_risk_analysis,
    verify_alert_signature,
)
from helios_dc.physics.coupled_runner import run_coupled_simulation
from helios_dc.scenarios import PRESETS, build_simulation_config


def test_planetary_triage_ed25519_and_real_speedup(tmp_path: Path) -> None:
    with HeliosDataCache(db_path=tmp_path / "triage.duckdb") as cache:
        report = run_planetary_triage(cache=cache, duration_minutes=180.0, step_seconds=30.0)

    assert report.aois_evaluated >= 10
    assert report.aois_observed >= 10
    assert report.mean_speedup_factor > 3.0
    assert report.mean_bandwidth_saved_pct > 95.0
    assert report.all_signatures_verified is True
    assert len(report.alerts) == report.aois_observed

    sample = report.alerts[0]
    assert verify_alert_signature(sample) is True

    tampered_title = sample.model_copy(update={"disaster_title": "Tampered Wildfire Event"})
    assert verify_alert_signature(tampered_title) is False

    tampered_latency = sample.model_copy(update={"latency_minutes": 0.001})
    assert verify_alert_signature(tampered_latency) is False

    tampered_sig = sample.model_copy(update={"signature_hex": "00" * 64})
    assert verify_alert_signature(tampered_sig) is False


def test_starlink_daylight_migration_savings_and_crossover(tmp_path: Path) -> None:
    with HeliosDataCache(db_path=tmp_path / "migration.duckdb") as cache:
        report = run_daylight_migration(cache=cache, duration_minutes=120.0, step_seconds=30.0)

    assert report.constellation_size == 24
    assert 0.20 < report.eclipse_fraction < 0.50
    assert report.min_sunlit_sats >= 5
    assert report.isl_reachability_pct > 25.0
    assert 0.0 < report.max_viable_state_gb < 100.0

    by_size = {pt.state_size_gb: pt for pt in report.sweep}
    assert by_size[0.05].viable is True
    assert by_size[0.5].viable is True
    assert by_size[5.0].viable is True
    assert by_size[25.0].viable is True
    assert by_size[0.5].battery_mass_deleted_kg > 20.0
    assert by_size[0.5].solar_area_saved_m2 > 0.5
    assert by_size[0.5].launch_capex_saved_usd > 50_000.0

    assert by_size[100.0].viable is False
    assert by_size[250.0].viable is False
    assert by_size[100.0].fits_in_lookahead is False


def test_storm_risk_may2024_g5_and_live_mode(tmp_path: Path) -> None:
    with HeliosDataCache(db_path=tmp_path / "storm.duckdb") as cache:
        g5 = run_storm_risk_analysis(cache=cache, mode="may2024_g5", n_mc=500)
        live = run_storm_risk_analysis(cache=cache, mode="live_current", n_mc=500)

    assert g5.peak_kp >= 9.0
    assert g5.peak_sep_pfu >= 100.0
    assert g5.total_breaches > 0
    assert {"kp>=7", "sep>=100pfu", "drag_ratio>=5x", "goodput<0.85"}.issubset(
        set(g5.triggered_rules)
    )
    shell_map = {sm.altitude_km: sm for sm in g5.shell_metrics}
    assert shell_map[350.0].peak_drag_ratio >= 5.0
    assert shell_map[350.0].peak_alt_loss_m_per_day > shell_map[550.0].peak_alt_loss_m_per_day
    assert shell_map[350.0].emergency_dv_m_s > shell_map[700.0].emergency_dv_m_s
    assert g5.expected_annual_loss_usd <= g5.var_95_usd <= g5.var_99_usd <= g5.tvar_99_usd
    assert g5.fair_parametric_premium_usd >= g5.expected_annual_loss_usd

    assert live.mode == "live_current"
    assert live.peak_kp >= 0.0
    assert len(live.shell_metrics) == 1


def test_mdao_sobol_pareto_and_all_presets(tmp_path: Path) -> None:
    sobol = run_sobol_sensitivity(n_samples=64)
    assert len(sobol.parameter_names) == 6
    assert sobol.top_parameter in sobol.parameter_names
    assert 0.3 <= sum(sobol.s1.values()) <= 1.25
    for p in sobol.parameter_names:
        assert sobol.st[p] >= sobol.s1[p] - 0.1

    pareto = run_pareto_optimization(pop_size=24, n_gen=12)
    assert pareto.n_solutions >= 4
    pts = pareto.pareto_front
    for i, pi in enumerate(pts):
        for j, pj in enumerate(pts):
            if i == j:
                continue
            assert not (
                pj.lcoc_usd_per_gpu_hr <= pi.lcoc_usd_per_gpu_hr
                and pj.specific_mass_kg_per_kw <= pi.specific_mass_kg_per_kw
                and (
                    pj.lcoc_usd_per_gpu_hr < pi.lcoc_usd_per_gpu_hr
                    or pj.specific_mass_kg_per_kw < pi.specific_mass_kg_per_kw
                )
            )

    assert len(PRESETS) == 4
    with HeliosDataCache(db_path=tmp_path / "presets.duckdb") as cache:
        for preset_id in PRESETS:
            cfg = build_simulation_config(preset_id, cache=cache).model_copy(
                update={"duration_minutes": 10.0, "step_seconds": 60.0}
            )
            telemetry, summary, provenance = run_coupled_simulation(cfg, cache=cache)
            assert len(telemetry) == 10
            assert provenance.summary.scenario_id == preset_id

            econ_ok = evaluate_orbital_vs_terrestrial(summary, cfg.satellite, workload_gamma_bits_per_j=1e-3)
            econ_tight = evaluate_orbital_vs_terrestrial(
                summary, cfg.satellite, workload_gamma_bits_per_j=1.0e9
            )
            assert econ_ok.terrestrial_grid_queue_penalty_usd_per_gpu_hr > 0.0
            assert econ_tight.gamma_feasible is False
            assert econ_tight.orbital_lcoc_usd_per_gpu_hr > econ_ok.orbital_lcoc_usd_per_gpu_hr
