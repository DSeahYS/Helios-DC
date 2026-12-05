from __future__ import annotations

import math
from typing import Any

import numpy as np
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import ElementwiseProblem
from pymoo.optimize import minimize
from SALib.analyze import sobol as sobol_analyze
from SALib.sample import sobol as sobol_sample

from helios_dc.models import HeliosBaseModel, SatelliteNodeSpec, SimulationSummary
from helios_dc.physics.radiation import (
    EFFECTIVE_VULNERABLE_DEVICES_PER_NODE,
    GCR_BACKGROUND_FLUX_CM2_S,
    electron_shielding_transmittance,
    proton_shielding_transmittance,
    young_daly_goodput,
)
from helios_dc.physics.thermal_power import (
    BATTERY_EFFICIENCY,
    EARTH_RADIUS_KM,
    SOLAR_CONSTANT_W_M2,
    compute_radiator_env_loads_w,
    compute_radiator_rejection_w,
    solve_steady_state_radiator_temp,
)

HOURS_PER_YEAR = 8766.0
MISSION_YEARS = 5.0
GPU_TDP_KW = 0.70
GPU_CAPEX_USD = 35_000.0
TERRESTRIAL_BASE_LCOC_USD_PER_GPU_HR = 2.20
HALL_THRUSTER_VE_M_S = 15_690.0
LI_ION_KWH_PER_KG = 0.16
SOLAR_KG_PER_M2 = 2.8
RADIATOR_KG_PER_M2 = 6.5


class EconomicsResult(HeliosBaseModel):
    """Techno-economic comparison between orbital compute and grid-queued terrestrial DC."""

    scenario_id: str
    launch_cost_usd_per_kg: float
    grid_delay_months: float
    workload_gamma_bits_per_j: float
    empirical_gamma_max_bits_per_j: float
    gamma_feasible: bool
    specific_mass_kg_per_kw: float
    effective_gpu_count: float
    annual_gpu_hours: float
    launch_capex_usd: float
    hardware_capex_usd: float
    total_capex_usd: float
    annual_opex_usd: float
    orbital_lcoc_usd_per_gpu_hr: float
    terrestrial_base_lcoc_usd_per_gpu_hr: float
    terrestrial_grid_queue_penalty_usd_per_gpu_hr: float
    terrestrial_lcoc_usd_per_gpu_hr: float
    orbital_advantage_pct: float
    npv_5yr_usd: float


class SobolSensitivityReport(HeliosBaseModel):
    """SALib Sobol global variance sensitivity analysis over orbital LCOC."""

    n_samples: int
    total_evaluations: int
    output_metric: str
    parameter_names: list[str]
    s1: dict[str, float]
    st: dict[str, float]
    s1_conf: dict[str, float]
    st_conf: dict[str, float]
    top_parameter: str


class ParetoPoint(HeliosBaseModel):
    """Single non-dominated design point on the orbital MDAO Pareto front."""

    altitude_km: float
    radiator_area_m2: float
    it_power_kw: float
    battery_capacity_kwh: float
    shielding_mm_al: float
    total_mass_kg: float
    lcoc_usd_per_gpu_hr: float
    specific_mass_kg_per_kw: float
    mean_goodput_u_eff: float


class ParetoReport(HeliosBaseModel):
    """NSGA-II multi-objective Pareto front minimizing LCOC and specific mass."""

    pop_size: int
    n_gen: int
    n_solutions: int
    pareto_front: list[ParetoPoint]
    best_lcoc_point: ParetoPoint
    best_specific_mass_point: ParetoPoint


def evaluate_orbital_vs_terrestrial(
    summary: SimulationSummary,
    satellite: SatelliteNodeSpec,
    launch_cost_usd_per_kg: float = 2500.0,
    grid_delay_months: float = 61.0,
    workload_gamma_bits_per_j: float = 1.0e-3,
) -> EconomicsResult:
    """Compare orbital LCOC against terrestrial DC including LBNL grid queue delay and Gamma gate."""
    eff_gpus = max(0.1, satellite.it_power_kw / GPU_TDP_KW)
    launch_capex = satellite.mass_kg * float(launch_cost_usd_per_kg)
    hardware_capex = eff_gpus * GPU_CAPEX_USD + satellite.mass_kg * 1200.0
    total_capex = launch_capex + hardware_capex
    propellant_mass_yr_kg = satellite.mass_kg * (
        1.0 - math.exp(-max(0.0, summary.annualized_drag_dv_m_s_yr) / HALL_THRUSTER_VE_M_S)
    )
    annual_opex = total_capex * 0.03 + propellant_mass_yr_kg * (float(launch_cost_usd_per_kg) + 150.0)

    gamma_max = float(summary.empirical_gamma_max_bits_per_j)
    if workload_gamma_bits_per_j <= 0.0:
        gamma_feasible = True
        io_throttle = 1.0
    else:
        gamma_feasible = workload_gamma_bits_per_j <= gamma_max
        io_throttle = 1.0 if gamma_feasible else max(0.05, gamma_max / workload_gamma_bits_per_j)

    duty = max(0.05, summary.mean_goodput_u_eff) * io_throttle
    annual_gpu_hours = eff_gpus * HOURS_PER_YEAR * duty
    total_5yr_cost = total_capex + MISSION_YEARS * annual_opex
    orbital_lcoc = total_5yr_cost / max(1.0, MISSION_YEARS * annual_gpu_hours)

    delay_years = max(0.0, float(grid_delay_months)) / 12.0
    queue_penalty = (
        TERRESTRIAL_BASE_LCOC_USD_PER_GPU_HR * ((1.10**delay_years) - 1.0) * 1.15
    )
    terrestrial_lcoc = TERRESTRIAL_BASE_LCOC_USD_PER_GPU_HR + queue_penalty
    advantage_pct = 100.0 * (terrestrial_lcoc - orbital_lcoc) / terrestrial_lcoc
    npv_5yr = (terrestrial_lcoc - orbital_lcoc) * (MISSION_YEARS * annual_gpu_hours)
    spec_mass = satellite.mass_kg / max(0.1, satellite.it_power_kw)

    return EconomicsResult(
        scenario_id=summary.scenario_id,
        launch_cost_usd_per_kg=round(float(launch_cost_usd_per_kg), 2),
        grid_delay_months=round(float(grid_delay_months), 2),
        workload_gamma_bits_per_j=float(workload_gamma_bits_per_j),
        empirical_gamma_max_bits_per_j=float(gamma_max),
        gamma_feasible=gamma_feasible,
        specific_mass_kg_per_kw=round(spec_mass, 4),
        effective_gpu_count=round(eff_gpus, 2),
        annual_gpu_hours=round(annual_gpu_hours, 2),
        launch_capex_usd=round(launch_capex, 2),
        hardware_capex_usd=round(hardware_capex, 2),
        total_capex_usd=round(total_capex, 2),
        annual_opex_usd=round(annual_opex, 2),
        orbital_lcoc_usd_per_gpu_hr=round(orbital_lcoc, 4),
        terrestrial_base_lcoc_usd_per_gpu_hr=TERRESTRIAL_BASE_LCOC_USD_PER_GPU_HR,
        terrestrial_grid_queue_penalty_usd_per_gpu_hr=round(queue_penalty, 4),
        terrestrial_lcoc_usd_per_gpu_hr=round(terrestrial_lcoc, 4),
        orbital_advantage_pct=round(advantage_pct, 2),
        npv_5yr_usd=round(npv_5yr, 2),
    )


def _fast_coupled_design_eval(
    *,
    altitude_km: float,
    radiator_area_m2: float,
    it_power_kw: float,
    battery_capacity_kwh: float,
    shielding_mm_al: float,
    max_junction_temp_k: float = 358.0,
    ogs_cloud_factor: float = 0.25,
    battery_max_dod: float = 0.35,
    seu_cross_section_cm2: float = 1.0e-9,
    launch_cost_usd_per_kg: float = 2500.0,
    workload_gamma_bits_per_j: float = 1.0e-3,
    scenario_id: str = "mdao-eval",
) -> tuple[EconomicsResult, float]:
    r_orb_km = EARTH_RADIUS_KM + altitude_km
    eclipse_frac = math.asin(min(1.0, EARTH_RADIUS_KM / r_orb_km)) / math.pi
    sun_frac = 1.0 - eclipse_frac
    orbit_period_hr = (
        2.0 * math.pi * math.sqrt(((r_orb_km * 1000.0) ** 3) / 3.986004418e14)
    ) / 3600.0
    eclipse_hr = orbit_period_hr * eclipse_frac

    bus_power_kw = 0.8 + 0.05 * it_power_kw
    solar_area_m2 = ((it_power_kw + bus_power_kw) / max(0.25, sun_frac)) * 1000.0 / (
        SOLAR_CONSTANT_W_M2 * 0.30
    )
    chassis_area_m2 = 1.2 + 0.15 * it_power_kw
    total_mass_kg = (
        120.0
        + 21.5 * it_power_kw
        + radiator_area_m2 * RADIATOR_KG_PER_M2
        + solar_area_m2 * SOLAR_KG_PER_M2
        + battery_capacity_kwh / LI_ION_KWH_PER_KG
        + 2.7 * shielding_mm_al * chassis_area_m2
    )

    # Battery Sizing Factor scales mass sensitivity to DoD in Sobol evaluations.
    req_batt_kwh = ((it_power_kw + bus_power_kw) * eclipse_hr) / (battery_max_dod * BATTERY_EFFICIENCY)
    if battery_capacity_kwh < req_batt_kwh:
        eclipse_duty = max(0.0, battery_capacity_kwh / max(1e-6, req_batt_kwh))
    else:
        eclipse_duty = 1.0
    effective_power_duty = sun_frac + eclipse_frac * eclipse_duty

    sat = SatelliteNodeSpec(
        mass_kg=total_mass_kg,
        drag_area_m2=6.0 + 0.1 * solar_area_m2,
        it_power_kw=it_power_kw,
        bus_power_kw=bus_power_kw,
        solar_area_m2=solar_area_m2,
        radiator_area_m2=radiator_area_m2,
        max_junction_temp_k=max_junction_temp_k,
        battery_capacity_kwh=battery_capacity_kwh,
        battery_max_dod=battery_max_dod,
        shielding_mm_al=shielding_mm_al,
        seu_cross_section_cm2=seu_cross_section_cm2,
    )

    t_rad_max_k = max_junction_temp_k - sat.loop_delta_t_k
    t_eq_sun = solve_steady_state_radiator_temp(sat, it_power_kw, 1.0, altitude_km)
    if t_eq_sun > t_rad_max_k:
        q_sol, q_alb, q_ir = compute_radiator_env_loads_w(sat, 1.0, altitude_km)
        q_emit_max = compute_radiator_rejection_w(sat, t_rad_max_k)
        it_max_sun = max(0.0, (q_emit_max - (q_sol + q_alb + q_ir)) / 1000.0 - bus_power_kw)
        thermal_factor = sun_frac * min(1.0, it_max_sun / max(1e-6, it_power_kw)) + eclipse_frac
    else:
        thermal_factor = 1.0

    # Inner Van Allen proton belt rises steeply above ~650 km; SAA + polar background below.
    alt_proton = 8.0 + 420.0 * math.exp(((altitude_km - 850.0) / 180.0)) if altitude_km > 450.0 else 6.0
    alt_electron = 40.0 + 600.0 * math.exp(((altitude_km - 900.0) / 220.0))
    eff_p = alt_proton * proton_shielding_transmittance(shielding_mm_al)
    eff_e = alt_electron * electron_shielding_transmittance(shielding_mm_al)
    seu_rate = (
        seu_cross_section_cm2
        * EFFECTIVE_VULNERABLE_DEVICES_PER_NODE
        * (eff_p + 0.05 * eff_e + GCR_BACKGROUND_FLUX_CM2_S)
    )
    rad_goodput = float(young_daly_goodput(seu_rate, sat.checkpoint_seconds))
    combined_goodput = max(0.05, rad_goodput * thermal_factor * effective_power_duty)

    # Thermospheric drag delta-v decays exponentially with scale height above 350 km.
    rho_kg_m3 = 8.5e-12 * math.exp(-(altitude_km - 350.0) / 58.0)
    v_orb = math.sqrt(3.986004418e14 / (r_orb_km * 1000.0))
    drag_accel = 0.5 * (sat.cd * sat.drag_area_m2 / total_mass_kg) * rho_kg_m3 * (v_orb**2)
    annual_dv = drag_accel * 365.25 * 86400.0

    # OGS contact duty ~18% across 8 global OGS sites; optical vs RF determined by cloud factor.
    contact_duty = 0.18
    clear_frac = max(0.0, min(1.0, 1.0 - ogs_cloud_factor))
    mean_downlink_gbps = contact_duty * (clear_frac * 22.0 + (1.0 - clear_frac) * 1.4)
    mean_it_w = it_power_kw * 1000.0 * combined_goodput
    gamma_max = (mean_downlink_gbps * 1.0e9) / max(1.0, mean_it_w)

    summary = SimulationSummary(
        scenario_id=scenario_id,
        duration_minutes=90.0,
        mean_sun_fraction=sun_frac,
        mean_goodput_u_eff=combined_goodput,
        mean_radiator_temp_k=min(t_eq_sun, t_rad_max_k),
        min_battery_soc=1.0 - battery_max_dod,
        total_drag_dv_m_s=annual_dv / 365.25,
        annualized_drag_dv_m_s_yr=annual_dv,
        peak_nvme_tb=0.5,
        total_dropped_gb=0.0,
        total_downlinked_gb=mean_downlink_gbps * 5400.0 / 8.0,
        empirical_gamma_max_bits_per_j=gamma_max,
        optical_availability_pct=100.0 * contact_duty * clear_frac,
        rf_fallback_pct=100.0 * contact_duty * (1.0 - clear_frac),
        blackout_pct=100.0 * (1.0 - contact_duty),
        mean_downlink_gbps=mean_downlink_gbps,
    )

    econ = evaluate_orbital_vs_terrestrial(
        summary=summary,
        satellite=sat,
        launch_cost_usd_per_kg=launch_cost_usd_per_kg,
        grid_delay_months=61.0,
        workload_gamma_bits_per_j=workload_gamma_bits_per_j,
    )
    return econ, total_mass_kg


def run_sobol_sensitivity(n_samples: int = 128) -> SobolSensitivityReport:
    """Run SALib Sobol variance decomposition over 6 coupled physical/economic parameters."""
    param_names = [
        "launch_cost_usd_per_kg",
        "max_junction_temp_k",
        "ogs_cloud_factor",
        "workload_gamma_log10",
        "battery_max_dod",
        "seu_cross_section_log10",
    ]
    problem: dict[str, Any] = {
        "num_vars": 6,
        "names": param_names,
        "bounds": [
            [500.0, 5000.0],
            [338.0, 383.0],
            [0.0, 0.90],
            [4.0, 6.5],
            [0.15, 0.70],
            [-11.0, -7.0],
        ],
    }

    samples = sobol_sample.sample(problem, int(n_samples), calc_second_order=False, seed=42)
    outputs = np.empty(samples.shape[0], dtype=np.float64)

    for idx, row in enumerate(samples):
        launch_cost, t_junc, cloud_f, gamma_log10, max_dod, seu_log10 = row
        # Battery sized to satisfy eclipse energy at sampled DoD so DoD variance drives mass.
        req_batt_kwh = (11.0 * 0.55) / (float(max_dod) * BATTERY_EFFICIENCY)
        econ, _ = _fast_coupled_design_eval(
            altitude_km=550.0,
            radiator_area_m2=8.0,
            it_power_kw=10.0,
            battery_capacity_kwh=req_batt_kwh,
            shielding_mm_al=4.0,
            max_junction_temp_k=float(t_junc),
            ogs_cloud_factor=float(cloud_f),
            battery_max_dod=float(max_dod),
            seu_cross_section_cm2=10.0 ** float(seu_log10),
            launch_cost_usd_per_kg=float(launch_cost),
            workload_gamma_bits_per_j=10.0 ** float(gamma_log10),
            scenario_id="sobol-sample",
        )
        outputs[idx] = econ.orbital_lcoc_usd_per_gpu_hr

    si = sobol_analyze.analyze(problem, outputs, calc_second_order=False, seed=42)
    s1_map = {name: round(float(si["S1"][i]), 6) for i, name in enumerate(param_names)}
    st_map = {name: round(float(si["ST"][i]), 6) for i, name in enumerate(param_names)}
    s1_conf = {name: round(float(si["S1_conf"][i]), 6) for i, name in enumerate(param_names)}
    st_conf = {name: round(float(si["ST_conf"][i]), 6) for i, name in enumerate(param_names)}
    top_param = max(param_names, key=lambda name: st_map[name])

    return SobolSensitivityReport(
        n_samples=int(n_samples),
        total_evaluations=int(samples.shape[0]),
        output_metric="orbital_lcoc_usd_per_gpu_hr",
        parameter_names=param_names,
        s1=s1_map,
        st=st_map,
        s1_conf=s1_conf,
        st_conf=st_conf,
        top_parameter=top_param,
    )


class _OrbitalDesignProblem(ElementwiseProblem):
    def __init__(self) -> None:
        super().__init__(
            n_var=5,
            n_obj=2,
            n_ieq_constr=0,
            xl=np.array([350.0, 5.0, 2.0, 2.0, 1.0], dtype=np.float64),
            xu=np.array([1200.0, 80.0, 50.0, 100.0, 20.0], dtype=np.float64),
        )

    def _evaluate(self, x: np.ndarray, out: dict[str, Any], *args: Any, **kwargs: Any) -> None:
        alt_km, rad_m2, it_kw, batt_kwh, shield_mm = [float(v) for v in x]
        econ, _ = _fast_coupled_design_eval(
            altitude_km=alt_km,
            radiator_area_m2=rad_m2,
            it_power_kw=it_kw,
            battery_capacity_kwh=batt_kwh,
            shielding_mm_al=shield_mm,
            scenario_id="nsga2-cand",
        )
        out["F"] = [econ.orbital_lcoc_usd_per_gpu_hr, econ.specific_mass_kg_per_kw]


def _filter_nondominated(points: list[ParetoPoint]) -> list[ParetoPoint]:
    kept: list[ParetoPoint] = []
    for i, pi in enumerate(points):
        dominated = False
        for j, pj in enumerate(points):
            if i == j:
                continue
            if (
                pj.lcoc_usd_per_gpu_hr <= pi.lcoc_usd_per_gpu_hr
                and pj.specific_mass_kg_per_kw <= pi.specific_mass_kg_per_kw
                and (
                    pj.lcoc_usd_per_gpu_hr < pi.lcoc_usd_per_gpu_hr
                    or pj.specific_mass_kg_per_kw < pi.specific_mass_kg_per_kw
                )
            ):
                dominated = True
                break
        if not dominated:
            kept.append(pi)
    return sorted(kept, key=lambda pt: pt.lcoc_usd_per_gpu_hr)


def run_pareto_optimization(pop_size: int = 32, n_gen: int = 20) -> ParetoReport:
    """Run pymoo NSGA-II trade study minimizing orbital LCOC and specific mass."""
    problem = _OrbitalDesignProblem()
    algorithm = NSGA2(pop_size=int(pop_size))
    res = minimize(
        problem,
        algorithm,
        ("n_gen", int(n_gen)),
        seed=42,
        verbose=False,
    )

    x_arr = np.atleast_2d(res.X)
    raw_points: list[ParetoPoint] = []
    for row in x_arr:
        alt_km, rad_m2, it_kw, batt_kwh, shield_mm = [float(v) for v in row]
        econ, mass_kg = _fast_coupled_design_eval(
            altitude_km=alt_km,
            radiator_area_m2=rad_m2,
            it_power_kw=it_kw,
            battery_capacity_kwh=batt_kwh,
            shielding_mm_al=shield_mm,
            scenario_id="nsga2-pareto",
        )
        mean_gp = econ.annual_gpu_hours / max(1e-6, econ.effective_gpu_count * HOURS_PER_YEAR)
        raw_points.append(
            ParetoPoint(
                altitude_km=round(alt_km, 2),
                radiator_area_m2=round(rad_m2, 2),
                it_power_kw=round(it_kw, 2),
                battery_capacity_kwh=round(batt_kwh, 2),
                shielding_mm_al=round(shield_mm, 2),
                total_mass_kg=round(mass_kg, 2),
                lcoc_usd_per_gpu_hr=econ.orbital_lcoc_usd_per_gpu_hr,
                specific_mass_kg_per_kw=econ.specific_mass_kg_per_kw,
                mean_goodput_u_eff=round(mean_gp, 4),
            )
        )

    front = _filter_nondominated(raw_points)
    best_lcoc = min(front, key=lambda pt: pt.lcoc_usd_per_gpu_hr)
    best_mass = min(front, key=lambda pt: pt.specific_mass_kg_per_kw)

    return ParetoReport(
        pop_size=int(pop_size),
        n_gen=int(n_gen),
        n_solutions=len(front),
        pareto_front=front,
        best_lcoc_point=best_lcoc,
        best_specific_mass_point=best_mass,
    )
