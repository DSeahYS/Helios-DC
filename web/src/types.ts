export interface SupabaseStatus {
  project_name: string;
  key_name: string;
  has_publishable_key: boolean;
  has_url: boolean;
  has_database_url: boolean;
  missing: string[];
  connected: boolean;
  postgres_connected: boolean;
  rest_connected: boolean;
  table_counts: Record<string, number> | null;
  error: string | null;
}

export interface ApiLineageEntry {
  source_url: string;
  last_live_sync_utc: string | null;
  last_loaded_utc: string | null;
  http_status: number | null;
  status: string;
  source: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  supabase: SupabaseStatus;
  api_lineage: Record<string, ApiLineageEntry>;
}

export interface PresetSpec {
  preset_id: string;
  title: string;
  description: string;
  data_sources: string[];
  default_duration_minutes: number;
  default_step_seconds: number;
}

export interface GroundStationSpec {
  id: string;
  name: string;
  lat_deg: number;
  lon_deg: number;
  alt_m: number;
  has_optical: boolean;
  optical_rx_aperture_m: number;
  min_elev_opt_deg: number;
  min_elev_rf_deg: number;
}

export interface WeatherPoint {
  timestamp_utc: string;
  cloud_cover_pct: number;
  cloud_low_pct: number;
  cloud_mid_pct: number;
  cloud_high_pct: number;
  precipitation_mm_h: number;
  relative_humidity_pct: number;
  visibility_m: number | null;
}

export interface OgsStationWithWeather extends GroundStationSpec {
  latest_weather: WeatherPoint | null;
}

export interface CrisisAOISpec {
  id: string;
  name: string;
  category: string;
  lat_deg: number;
  lon_deg: number;
  radius_km: number;
  raw_frame_gb: number;
  triaged_alert_kb: number;
  requires_clear_sky_optical_eo: boolean;
  event_date_utc: string | null;
  source_url: string | null;
}

export interface SpaceWeatherPoint {
  timestamp_utc: string;
  kp: number;
  f107: number;
  sep_pfu: number;
}

export interface CelesTrakGroupSummary {
  count: number;
  latest_epoch_utc: string | null;
  sample_names: string[];
}

export interface LiveFeedsResponse {
  eonet_disasters: CrisisAOISpec[];
  noaa_space_weather: {
    latest: SpaceWeatherPoint | null;
    series: SpaceWeatherPoint[];
  };
  celestrak_omm: Record<string, CelesTrakGroupSummary>;
  ogs_stations: OgsStationWithWeather[];
  api_lineage: Record<string, ApiLineageEntry>;
}

export interface TimestepTelemetry {
  t_idx: number;
  timestamp_utc: string;
  sat_names: string[];
  eci_pos_m: [number, number, number][];
  itrf_pos_m: [number, number, number][];
  lat_deg: number[];
  lon_deg: number[];
  alt_km: number[];
  sun_fraction: number[];
  is_saa: boolean[];
  drag_accel_m_s2: number[];
  radiator_temp_k: number[];
  thermal_throttled: boolean[];
  it_power_actual_kw: number[];
  solar_power_kw: number[];
  battery_soc: number[];
  proton_flux_cm2_s: number[];
  electron_flux_cm2_s: number[];
  seu_rate_per_s: number[];
  goodput_u_eff: number[];
  best_ogs_id: (string | null)[];
  best_link_mode: string[];
  optical_margin_db: number[];
  rf_margin_db: number[];
  downlink_gbps: number[];
  nvme_buffer_tb: number[];
  nvme_dropped_gb: number[];
  isl_edges: [number, number][];
}

export interface SimulationSummary {
  scenario_id: string;
  duration_minutes: number;
  mean_sun_fraction: number;
  mean_goodput_u_eff: number;
  mean_radiator_temp_k: number;
  min_battery_soc: number;
  total_drag_dv_m_s: number;
  annualized_drag_dv_m_s_yr: number;
  peak_nvme_tb: number;
  total_dropped_gb: number;
  total_downlinked_gb: number;
  empirical_gamma_max_bits_per_j: number;
  optical_availability_pct: number;
  rf_fallback_pct: number;
  blackout_pct: number;
  mean_downlink_gbps: number;
}

export interface ProvenanceBundle {
  schema_version: string;
  generated_utc: string;
  config_sha256: string;
  seed_manifest: Record<string, string>;
  api_sources: Record<string, ApiLineageEntry>;
  model_versions: Record<string, string>;
  summary: SimulationSummary;
}

export interface EconomicsResult {
  scenario_id: string;
  launch_cost_usd_per_kg: number;
  grid_delay_months: number;
  workload_gamma_bits_per_j: number;
  empirical_gamma_max_bits_per_j: number;
  gamma_feasible: boolean;
  specific_mass_kg_per_kw: number;
  effective_gpu_count: number;
  annual_gpu_hours: number;
  launch_capex_usd: number;
  hardware_capex_usd: number;
  total_capex_usd: number;
  annual_opex_usd: number;
  orbital_lcoc_usd_per_gpu_hr: number;
  terrestrial_base_lcoc_usd_per_gpu_hr: number;
  terrestrial_grid_queue_penalty_usd_per_gpu_hr: number;
  terrestrial_lcoc_usd_per_gpu_hr: number;
  orbital_advantage_pct: number;
  npv_5yr_usd: number;
}

export interface ConstellationSpec {
  id: string;
  label: string;
  description: string;
  source_group: string;
  orbit_regime: string;
  sat_count: number;
}

export interface SatelliteMetadata {
  name: string;
  norad_cat_id: number;
  cospar_id: string;
  epoch: string;
  constellation_group: string;
  mean_motion_rev_day: number;
  period_min: number;
  semi_major_axis_km: number;
  apogee_km: number;
  perigee_km: number;
  inclination_deg: number;
  raan_deg: number;
  eccentricity: number;
  operator: string;
  mission_summary: string;
  payload_sensors: string;
  helios_role: string;
  it_power_kw: number;
  isl_rate_gbps: number;
  nvme_capacity_tb: number;
}

export interface StationMetadata extends GroundStationSpec {
  operator: string;
  hardware_summary: string;
  site_rationale: string;
  optical_footprint_radius_m: number;
  rf_footprint_radius_m: number;
}

export type SelectedEntityRef =
  | { kind: "satellite"; satIdx: number }
  | { kind: "station"; stationId: string }
  | { kind: "aoi"; aoiId: string }
  | { kind: "isl"; satA: number; satB: number }
  | { kind: "saa" };

export type GlobeViewMode = "3d" | "2d" | "2.5d";
export type MapImageryMode = "hybrid" | "satellite" | "dark";

export interface CameraCommand {
  id: number;
  type: "fly_sat" | "fly_ground" | "reset";
  lat?: number;
  lon?: number;
  alt_m?: number;
  height_m?: number;
}

export interface SimulateResponse {
  constellation_group: string;
  summary: SimulationSummary;
  provenance: ProvenanceBundle;
  economics: EconomicsResult;
  stations: GroundStationSpec[];
  station_metadata: Record<string, StationMetadata>;
  sat_metadata: SatelliteMetadata[];
  aois: CrisisAOISpec[];
  telemetry: TimestepTelemetry[];
  supabase_saved: boolean;
}

export interface TriageAlertResult {
  alert_id: string;
  eonet_id: string;
  disaster_title: string;
  category: string;
  lat_deg: number;
  lon_deg: number;
  satellite_name: string;
  norad_cat_id: number;
  observation_utc: string;
  elevation_deg: number;
  aoi_cloud_cover_pct: number;
  cloud_masked_out: boolean;
  relay_path: string[];
  relay_hops: number;
  ogs_id: string;
  link_mode: string;
  latency_minutes: number;
  raw_latency_minutes: number;
  speedup_factor: number;
  raw_frame_gb: number;
  triaged_alert_kb: number;
  bandwidth_saved_pct: number;
  ed25519_pubkey: string;
  payload_sha256: string;
  signature_hex: string;
  verified: boolean;
}

export interface PlanetaryTriageReport {
  start_utc: string;
  duration_minutes: number;
  step_seconds: number;
  constellation_size: number;
  satellite_names: string[];
  aois_evaluated: number;
  aois_observed: number;
  unobserved_eonet_ids: string[];
  mean_helios_latency_minutes: number;
  mean_raw_latency_minutes: number;
  mean_speedup_factor: number;
  mean_bandwidth_saved_pct: number;
  all_signatures_verified: boolean;
  persisted_to_supabase: boolean;
  alerts: TriageAlertResult[];
}

export interface MigrationSweepPoint {
  state_size_gb: number;
  transfer_duration_s: number;
  fits_in_lookahead: boolean;
  migration_overhead_fraction: number;
  battery_mass_deleted_kg: number;
  solar_area_saved_m2: number;
  launch_capex_saved_usd: number;
  lcoc_baseline_usd_per_gpu_hr: number;
  lcoc_migrated_usd_per_gpu_hr: number;
  lcoc_delta_usd_per_gpu_hr: number;
  viable: boolean;
}

export interface DaylightMigrationReport {
  start_utc: string;
  duration_minutes: number;
  step_seconds: number;
  constellation_size: number;
  lookahead_seconds: number;
  isl_rate_gbps: number;
  eclipse_fraction: number;
  saa_fraction: number;
  hazard_fraction: number;
  min_sunlit_sats: number;
  mean_isl_edges: number;
  migrations_scheduled: number;
  migrations_routed: number;
  isl_reachability_pct: number;
  mean_isl_hops: number;
  mean_prop_delay_ms: number;
  max_viable_state_gb: number;
  sweep: MigrationSweepPoint[];
}

export interface StormBreachEvent {
  timestamp_utc: string;
  altitude_km: number;
  trigger_type: string;
  kp: number;
  f107: number;
  sep_pfu: number;
  drag_ratio: number;
  min_goodput_u_eff: number;
}

export interface ShellStormMetrics {
  altitude_km: number;
  mean_drag_ratio: number;
  peak_drag_ratio: number;
  mean_alt_loss_m_per_day: number;
  peak_alt_loss_m_per_day: number;
  storm_drag_dv_m_s: number;
  emergency_dv_m_s: number;
  min_goodput_u_eff: number;
  mean_goodput_u_eff: number;
  breach_count: number;
}

export interface StormRiskReport {
  mode: "may2024_g5" | "live_current";
  window_start_utc: string;
  window_end_utc: string;
  peak_kp: number;
  peak_f107: number;
  peak_sep_pfu: number;
  ogs_mean_cloud_cover_pct: number;
  shell_metrics: ShellStormMetrics[];
  total_breaches: number;
  triggered_rules: string[];
  breach_events: StormBreachEvent[];
  mc_trials: number;
  expected_annual_loss_usd: number;
  var_95_usd: number;
  var_99_usd: number;
  tvar_99_usd: number;
  fair_parametric_premium_usd: number;
}

export interface SobolSensitivityReport {
  n_samples: number;
  total_evaluations: number;
  output_metric: string;
  parameter_names: string[];
  s1: Record<string, number>;
  st: Record<string, number>;
  s1_conf: Record<string, number>;
  st_conf: Record<string, number>;
  top_parameter: string;
}

export interface ParetoPoint {
  altitude_km: number;
  radiator_area_m2: number;
  it_power_kw: number;
  battery_capacity_kwh: number;
  shielding_mm_al: number;
  total_mass_kg: number;
  lcoc_usd_per_gpu_hr: number;
  specific_mass_kg_per_kw: number;
  mean_goodput_u_eff: number;
}

export interface ParetoReport {
  pop_size: number;
  n_gen: number;
  n_solutions: number;
  pareto_front: ParetoPoint[];
  best_lcoc_point: ParetoPoint;
  best_specific_mass_point: ParetoPoint;
}

export interface MdaoAnalyzeResponse {
  sobol: SobolSensitivityReport;
  pareto: ParetoReport;
}

export interface CacheSyncResponse {
  feed_statuses: Record<string, string>;
  supabase_sync: Record<string, unknown>;
  api_lineage: Record<string, ApiLineageEntry>;
}

export interface DbMigrateResponse {
  applied: boolean;
  reason?: string;
  supabase: SupabaseStatus;
  supabase_sync?: Record<string, unknown>;
}

export interface DefaultBundle {
  presets: PresetSpec[];
  constellations: ConstellationSpec[];
  live_feeds: LiveFeedsResponse;
  simulate: SimulateResponse;
  triage: PlanetaryTriageReport;
  migration: DaylightMigrationReport;
  storm_may2024: StormRiskReport;
  storm_live: StormRiskReport;
  mdao: MdaoAnalyzeResponse;
}
