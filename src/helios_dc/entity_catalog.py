from __future__ import annotations

import math
from typing import Any

from helios_dc.models import GroundStationSpec, SatelliteNodeSpec

EARTH_RADIUS_KM = 6378.137
EARTH_RADIUS_M = 6_378_137.0
GM_EARTH_KM3_S2 = 398600.4418
REFERENCE_LEO_ALT_KM = 550.0

CONSTELLATION_CATALOG: list[dict[str, Any]] = [
    {
        "id": "scenario-default",
        "label": "Scenario Default",
        "description": "Use the selected preset's native real OMM catalog or Walker compute shell.",
        "source_group": "preset",
        "orbit_regime": "Preset Native",
    },
    {
        "id": "tanager",
        "label": "Tanager Hyperspectral",
        "description": "Planet Labs / Carbon Mapper Tanager imaging spectrometers in sun-synchronous LEO.",
        "source_group": "tanager",
        "orbit_regime": "SSO (~520 km, 97.3 deg)",
    },
    {
        "id": "stations",
        "label": "Crewed Space Stations",
        "description": "ISS, Tiangong (CSS), and active visiting crew/cargo orbital laboratories.",
        "source_group": "stations",
        "orbit_regime": "LEO (~400-420 km, 41.5-51.6 deg)",
    },
    {
        "id": "starlink",
        "label": "Starlink Optical Mesh",
        "description": "24-plane multi-RAAN Starlink optical ISL shell representative slice.",
        "source_group": "starlink",
        "orbit_regime": "LEO (~540-560 km, 53 deg)",
    },
    {
        "id": "resource",
        "label": "EO Resource Fleet",
        "description": "Copernicus Sentinel, Landsat, ALOS, and Earth observation resource spacecraft.",
        "source_group": "resource",
        "orbit_regime": "SSO / Polar LEO (~500-820 km)",
    },
    {
        "id": "weather",
        "label": "NOAA/MetOp Weather",
        "description": "NOAA JPSS, Suomi NPP, EUMETSAT MetOp, Sentinel-3, and polar meteorological fleet.",
        "source_group": "weather",
        "orbit_regime": "Polar / SSO LEO (~520-850 km)",
    },
    {
        "id": "science",
        "label": "Space Science LEO",
        "description": "Hubble (HST), ESA Swarm, CryoSat-2, OCO-2, NuSTAR, and astrophysics/geodesy LEO craft.",
        "source_group": "science",
        "orbit_regime": "Mixed LEO (~470-720 km)",
    },
    {
        "id": "all-active-mix",
        "label": "Multi-Shell Combined",
        "description": "Combined heterogeneous LEO mesh across Tanager, Stations, Resource, Weather, and Starlink.",
        "source_group": "all-active-mix",
        "orbit_regime": "Multi-Shell LEO (~400-820 km)",
    },
]

_SATELLITE_PROFILES: list[tuple[tuple[str, ...], dict[str, str]]] = [
    (
        ("TANAGER",),
        {
            "operator": "Planet Labs / Carbon Mapper",
            "mission_summary": "Hyperspectral imaging spectrometer fleet tracking methane, CO2 plumes, and disaster hotspots.",
            "payload_sensors": "400-2500 nm VSWIR imaging spectrometer (5 nm spectral, 30 m GSD)",
            "helios_role": "Onboard hyperspectral plume triage & alert compression before OGS/ISL relay.",
        },
    ),
    (
        ("ISS", "ZARYA", "NAUKA", "POISK", "PROGRESS", "SOYUZ", "DRAGON", "CYGNUS"),
        {
            "operator": "NASA / Roscosmos / ESA / JAXA / CSA",
            "mission_summary": "International Space Station complex and visiting crew/cargo orbital logistics vehicles.",
            "payload_sensors": "ECOSTRESS, EMIT, GEDI, optical/IR Earth payloads & docked edge racks",
            "helios_role": "Crewed microgravity compute hub & multi-payload optical relay node.",
        },
    ),
    (
        ("CSS", "TIANHE", "WENTIAN", "MENGTIAN", "SHENZHOU", "TIANZHOU"),
        {
            "operator": "CMSA (China Manned Space Agency)",
            "mission_summary": "Tiangong modular orbital station and visiting Shenzhou/Tianzhou spacecraft.",
            "payload_sensors": "Modular orbital lab racks, Earth observation cameras & space science bays",
            "helios_role": "High-power orbital research node in 41.5 deg mid-inclination LEO.",
        },
    ),
    (
        ("STARLINK",),
        {
            "operator": "SpaceX",
            "mission_summary": "High-capacity LEO broadband and laser inter-satellite link (OISL) transport constellation.",
            "payload_sensors": "Ka/Ku phased arrays & 1550 nm optical inter-satellite laser terminals",
            "helios_role": "Sunlit compute live-migration fabric & multi-hop OISL backbone.",
        },
    ),
    (
        ("SENTINEL",),
        {
            "operator": "ESA / Copernicus",
            "mission_summary": "Copernicus operational multispectral optical, C-band SAR, and ocean topography fleet.",
            "payload_sensors": "MSI / OLCI / SLSTR optical-IR imagers, C-band SAR & radar altimeter",
            "helios_role": "Disaster flood/wildfire edge classification & cloud-aware optical downlink.",
        },
    ),
    (
        ("LANDSAT",),
        {
            "operator": "NASA / USGS",
            "mission_summary": "Long-continuity global land surface multispectral and thermal infrared monitoring.",
            "payload_sensors": "OLI-2 visible/SWIR radiometer & TIRS-2 thermal infrared sensor",
            "helios_role": "Thermal anomaly detection & land-cover change edge triage.",
        },
    ),
    (
        ("ALOS",),
        {
            "operator": "JAXA",
            "mission_summary": "Advanced Land Observing Satellite delivering all-weather L-band SAR & wide-swath EO.",
            "payload_sensors": "PALSAR-2/3 L-band SAR & optical wide-swath PRISM/AVNIR payloads",
            "helios_role": "Cloud-penetrating SAR disaster & maritime dark-vessel detection node.",
        },
    ),
    (
        ("NOAA",),
        {
            "operator": "NOAA / NASA (JPSS)",
            "mission_summary": "Polar-orbiting Joint Polar Satellite System driving global numerical weather prediction.",
            "payload_sensors": "VIIRS imager, CrIS IR sounder, ATMS microwave sounder & OMPS",
            "helios_role": "Real-time severe storm sounding & atmospheric attenuation feed.",
        },
    ),
    (
        ("SUOMI",),
        {
            "operator": "NOAA / NASA",
            "mission_summary": "Suomi National Polar-orbiting Partnership bridging EOS and JPSS climate/weather records.",
            "payload_sensors": "VIIRS Day/Night Band, CrIS, ATMS, CERES & OMPS",
            "helios_role": "Nighttime wildfire radiance triage & global cloud-mask telemetry.",
        },
    ),
    (
        ("METOP",),
        {
            "operator": "EUMETSAT / ESA",
            "mission_summary": "European polar meteorological constellation providing morning-orbit atmospheric profiles.",
            "payload_sensors": "IASI hyperspectral IR sounder, ASCAT scatterometer, AVHRR & GOME-2",
            "helios_role": "High-volume hyperspectral sounding compression & polar OGS relay.",
        },
    ),
    (
        ("SMOS",),
        {
            "operator": "ESA / CNES / CDTI",
            "mission_summary": "Soil Moisture and Ocean Salinity L-band interferometric radiometry mission.",
            "payload_sensors": "MIRAS 1.4 GHz L-band 2D interferometric microwave radiometer",
            "helios_role": "Global flood-risk soil saturation telemetry & microwave EO node.",
        },
    ),
    (
        ("WORLDVIEW",),
        {
            "operator": "Maxar Intelligence",
            "mission_summary": "Sub-meter commercial electro-optical Earth imaging constellation.",
            "payload_sensors": "30-50 cm panchromatic & 8-16 band VNIR/SWIR electro-optical imager",
            "helios_role": "High-resolution crisis damage assessment & onboard frame filtering.",
        },
    ),
    (
        ("CARTOSAT",),
        {
            "operator": "ISRO",
            "mission_summary": "High-resolution stereo cartographic and urban/disaster mapping satellite series.",
            "payload_sensors": "Sub-meter panchromatic & multispectral pushbroom optical cameras",
            "helios_role": "Rapid stereo terrain & flood-corridor edge segmentation.",
        },
    ),
    (
        ("HST",),
        {
            "operator": "NASA / ESA (STScI)",
            "mission_summary": "Hubble Space Telescope orbital UV/optical/near-IR astrophysics observatory.",
            "payload_sensors": "2.4 m Ritchey-Chretien telescope, WFC3, ACS, COS & STIS",
            "helios_role": "High-sensitivity astrophysics observatory benchmark in 520 km LEO.",
        },
    ),
    (
        ("SWARM",),
        {
            "operator": "ESA",
            "mission_summary": "Three-satellite constellation mapping Earth's geomagnetic field and thermospheric drag.",
            "payload_sensors": "Vector & scalar magnetometers, electric field instrument & accelerometer",
            "helios_role": "In-situ geomagnetic storm & SAA boundary validation sensor node.",
        },
    ),
    (
        ("TERRA",),
        {
            "operator": "NASA EOS",
            "mission_summary": "Morning-orbit flagship Earth Observing System climate, fire, and aerosol observatory.",
            "payload_sensors": "MODIS, ASTER, CERES, MISR & MOPITT",
            "helios_role": "Global active-fire hotspot & aerosol optical-depth reference node.",
        },
    ),
    (
        ("AQUA",),
        {
            "operator": "NASA EOS",
            "mission_summary": "Afternoon-orbit Earth Observing System water-cycle and thermal anomaly mission.",
            "payload_sensors": "MODIS, AIRS, AMSU-A & CERES",
            "helios_role": "Afternoon thermal wildfire & ocean heat-content triage node.",
        },
    ),
    (
        ("RESURS",),
        {
            "operator": "Roscosmos",
            "mission_summary": "High-resolution multispectral and hyperspectral civil Earth observation series.",
            "payload_sensors": "Geoton-L1 panchromatic/multispectral & GSA hyperspectral imagers",
            "helios_role": "Wide-area resource & environmental monitoring LEO node.",
        },
    ),
    (
        ("METEOR",),
        {
            "operator": "Roshydromet / Roscosmos",
            "mission_summary": "Polar-orbiting hydrometeorological and space-weather monitoring constellation.",
            "payload_sensors": "MSU-MR multispectral scanner, MTVZA microwave & IKFS-2 IR sounder",
            "helios_role": "Polar weather imagery & space-environment particle monitor.",
        },
    ),
    (
        ("FENGYUN",),
        {
            "operator": "CMA / NSMC",
            "mission_summary": "Fengyun-3 polar meteorological and solar-terrestrial monitoring fleet.",
            "payload_sensors": "MERSI-II/III imager, HIRAS-II IR sounder & MWRI microwave radiometer",
            "helios_role": "Global storm tracking & multi-band weather edge inference node.",
        },
    ),
    (
        ("CRYOSAT",),
        {
            "operator": "ESA",
            "mission_summary": "Polar ice-sheet thickness and sea-ice elevation radar altimetry mission.",
            "payload_sensors": "SIRAL Ku-band SAR interferometric radar altimeter",
            "helios_role": "High-latitude polar science & Arctic OISL visibility node.",
        },
    ),
    (
        ("OCO",),
        {
            "operator": "NASA JPL",
            "mission_summary": "Orbiting Carbon Observatory measuring global atmospheric CO2 column concentrations.",
            "payload_sensors": "3-band high-resolution grating imaging spectrometer (O2 A-band, CO2)",
            "helios_role": "Atmospheric greenhouse-gas spectroscopy & edge spectral reduction.",
        },
    ),
    (
        ("NUSTAR", "IXPE", "FGRST"),
        {
            "operator": "NASA / ASI / International",
            "mission_summary": "High-energy X-ray / gamma-ray space astrophysics observatory in low-inclination LEO.",
            "payload_sensors": "Focusing X-ray optics, polarization detectors, or pair-conversion gamma tracker",
            "helios_role": "Low-inclination equatorial compute & SAA radiation exposure benchmark.",
        },
    ),
    (
        ("CYGFM",),
        {
            "operator": "NASA / Univ. of Michigan (CYGNSS)",
            "mission_summary": "Cyclone Global Navigation Satellite System measuring tropical cyclone surface winds.",
            "payload_sensors": "Delay-Doppler GNSS reflectometry (GNSS-R) L-band receivers",
            "helios_role": "Tropical storm rapid-revisit wind-field edge analytics.",
        },
    ),
    (
        ("DMSP",),
        {
            "operator": "US Space Force / NOAA",
            "mission_summary": "Defense Meteorological Satellite Program polar weather and aurora monitoring craft.",
            "payload_sensors": "OLS optical/IR imager, SSMIS microwave & SSJ/SSIES space weather sensors",
            "helios_role": "Polar aurora/ionospheric scintillation & cloud-cover observer.",
        },
    ),
]

_STATION_PROFILES: dict[str, dict[str, str]] = {
    "ogs-atacama": {
        "operator": "European Southern Observatory (ESO)",
        "hardware_summary": "0.8 m optical adaptive-optics telescope + 1550 nm coherent Rx & Ka-band backup",
        "site_rationale": "2,635 m hyper-arid Atacama plateau (>320 clear nights/yr, minimal precipitable water vapor).",
    },
    "ogs-tenerife": {
        "operator": "ESA / IAC Teide Observatory",
        "hardware_summary": "1.0 m ESA Optical Ground Station (Zeiss Cassegrain + AO) + Ka-band feeder link",
        "site_rationale": "2,393 m Atlantic trade-wind inversion altitude; premier European LEO/GEO optical testbed.",
    },
    "ogs-table-mountain": {
        "operator": "NASA JPL Optical Communications Telescope Laboratory",
        "hardware_summary": "1.0 m f/75.3 coude telescope with daytime solar-rejection filter & beacon uplink",
        "site_rationale": "2,285 m San Gabriel ridge above LA marine layer; NASA deep-space & LEO lasercomm hub.",
    },
    "ogs-koganei": {
        "operator": "NICT (National Institute of Information and Communications Technology)",
        "hardware_summary": "1.5 m Ritchey-Chretien optical aperture + superconducting nanowire photon-counting Rx",
        "site_rationale": "Asia-Pacific optical feeder terminal bridging Pacific LEO passes with Ka-band diversity.",
    },
    "ogs-oberpfaffenhofen": {
        "operator": "DLR Institute of Communications and Navigation",
        "hardware_summary": "0.6 m Transportable/Fixed OGS with coherent BPSK receiver & turbulence profiler",
        "site_rationale": "Central European R&D optical downlink station demonstrating cloud-diversity handoff.",
    },
    "ogs-learmonth": {
        "operator": "Australian Bureau of Meteorology / USAF / CSIRO",
        "hardware_summary": "0.7 m optical tracking terminal + Ka/X-band dish & solar radio observatory co-site",
        "site_rationale": "Semi-arid North West Cape coast offering clear Indian Ocean orbital pass coverage.",
    },
    "ogs-alice-springs": {
        "operator": "CSIRO / Geoscience Australia / Optical Network",
        "hardware_summary": "0.7 m optical transceiver + dual-band Ka/X tracking antenna",
        "site_rationale": "545 m arid Red Centre interior; extremely low cloud fraction for Southern Hemisphere downlinks.",
    },
    "ogs-dongara": {
        "operator": "Yatharagga / Western Australia Space Precinct",
        "hardware_summary": "0.7 m optical receiver + high-elevation Ka-band ground terminal",
        "site_rationale": "Western Australian coastal corridor complementing Learmonth & Alice Springs site diversity.",
    },
}


def _match_satellite_profile(name: str, constellation_group: str) -> dict[str, str]:
    upper = name.upper().strip()
    for prefixes, profile in _SATELLITE_PROFILES:
        if any(upper.startswith(p) or p in upper for p in prefixes):
            return profile

    if constellation_group == "weather":
        return {
            "operator": "International Meteorological Agency (WMO)",
            "mission_summary": "Polar-orbiting operational meteorological and atmospheric sounding satellite.",
            "payload_sensors": "Multispectral visible/IR radiometers & microwave atmospheric sounders",
            "helios_role": "Global weather telemetry & cloud-cover forecast validation node.",
        }
    if constellation_group == "science":
        return {
            "operator": "International Space Science Consortium",
            "mission_summary": "Dedicated orbital space-science, magnetospheric, or astrophysics research craft.",
            "payload_sensors": "Precision scientific spectrometers, magnetometers, or particle detectors",
            "helios_role": "Low-Earth-orbit scientific edge processing & radiation telemetry node.",
        }
    if constellation_group == "resource":
        return {
            "operator": "Civil Earth Observation Agency",
            "mission_summary": "Operational multispectral or SAR Earth resource and environmental monitoring satellite.",
            "payload_sensors": "Multispectral VNIR/SWIR pushbroom imagers or synthetic aperture radar",
            "helios_role": "Onboard disaster/resource frame triage & optical downlink source.",
        }
    if constellation_group == "scenario-default":
        return {
            "operator": "Helios-DC Reference Orbital Compute Shell",
            "mission_summary": "Simulated Walker-Delta orbital data center shell for coupled thermal/radiation/MDAO trades.",
            "payload_sensors": "Liquid-cooled GPU compute sled, 1550 nm OISL terminal & Ka-band backup",
            "helios_role": "Coupled orbital data center node benchmarking sun-fraction, drag, and LCOC.",
        }
    return {
        "operator": "CelesTrak Active LEO Operator",
        "mission_summary": f"Active LEO spacecraft propagated from CelesTrak '{constellation_group}' catalog.",
        "payload_sensors": "Catalogued LEO bus with modeled Helios-DC optical/RF compute payload",
        "helios_role": "Orbital compute & optical inter-satellite relay mesh participant.",
    }


def describe_satellite_omm(
    omm: dict[str, Any],
    constellation_group: str,
    sat_spec: SatelliteNodeSpec,
) -> dict[str, Any]:
    """Build factual orbital mechanics and mission metadata for a catalogued OMM spacecraft."""
    name = str(omm.get("OBJECT_NAME", "UNKNOWN"))
    norad_cat_id = int(omm.get("NORAD_CAT_ID", 0))
    cospar_id = str(omm.get("OBJECT_ID", ""))
    epoch = str(omm.get("EPOCH", ""))
    mean_motion = max(1.0, float(omm.get("MEAN_MOTION", 15.0)))
    eccentricity = max(0.0, min(0.95, float(omm.get("ECCENTRICITY", 0.0))))
    inclination_deg = float(omm.get("INCLINATION", 0.0))
    raan_deg = float(omm.get("RA_OF_ASC_NODE", 0.0))

    n_rad_s = mean_motion * 2.0 * math.pi / 86400.0
    semi_major_axis_km = (GM_EARTH_KM3_S2 / (n_rad_s * n_rad_s)) ** (1.0 / 3.0)
    period_min = 1440.0 / mean_motion
    apogee_km = semi_major_axis_km * (1.0 + eccentricity) - EARTH_RADIUS_KM
    perigee_km = semi_major_axis_km * (1.0 - eccentricity) - EARTH_RADIUS_KM

    profile = _match_satellite_profile(name, constellation_group)

    return {
        "name": name,
        "norad_cat_id": norad_cat_id,
        "cospar_id": cospar_id,
        "epoch": epoch,
        "constellation_group": constellation_group,
        "mean_motion_rev_day": round(mean_motion, 6),
        "period_min": round(period_min, 2),
        "semi_major_axis_km": round(semi_major_axis_km, 2),
        "apogee_km": round(apogee_km, 2),
        "perigee_km": round(perigee_km, 2),
        "inclination_deg": round(inclination_deg, 3),
        "raan_deg": round(raan_deg, 3),
        "eccentricity": round(eccentricity, 7),
        "operator": profile["operator"],
        "mission_summary": profile["mission_summary"],
        "payload_sensors": profile["payload_sensors"],
        "helios_role": profile["helios_role"],
        "it_power_kw": sat_spec.it_power_kw,
        "isl_rate_gbps": sat_spec.isl_rate_gbps,
        "nvme_capacity_tb": sat_spec.nvme_capacity_tb,
    }


def _ground_footprint_radius_m(min_elev_deg: float, alt_km: float = REFERENCE_LEO_ALT_KM) -> float:
    el_rad = math.radians(max(0.0, min(89.0, float(min_elev_deg))))
    ratio = (EARTH_RADIUS_KM / (EARTH_RADIUS_KM + alt_km)) * math.cos(el_rad)
    ratio = max(-1.0, min(1.0, ratio))
    central_angle_rad = max(0.0, math.acos(ratio) - el_rad)
    return EARTH_RADIUS_M * central_angle_rad


def describe_ground_station(station: GroundStationSpec) -> dict[str, Any]:
    """Build factual operator, hardware, site rationale, and 550 km LEO footprint radii."""
    profile = _STATION_PROFILES.get(
        station.id,
        {
            "operator": "Helios-DC Partner Optical/RF Network",
            "hardware_summary": f"{station.optical_rx_aperture_m:.1f} m optical Rx + Ka-band RF backup",
            "site_rationale": "High-availability ground terminal positioned for orbital pass diversity.",
        },
    )
    opt_radius_m = _ground_footprint_radius_m(station.min_elev_opt_deg, REFERENCE_LEO_ALT_KM)
    rf_radius_m = _ground_footprint_radius_m(station.min_elev_rf_deg, REFERENCE_LEO_ALT_KM)
    return {
        "id": station.id,
        "name": station.name,
        "lat_deg": station.lat_deg,
        "lon_deg": station.lon_deg,
        "alt_m": station.alt_m,
        "has_optical": station.has_optical,
        "optical_rx_aperture_m": station.optical_rx_aperture_m,
        "min_elev_opt_deg": station.min_elev_opt_deg,
        "min_elev_rf_deg": station.min_elev_rf_deg,
        "operator": profile["operator"],
        "hardware_summary": profile["hardware_summary"],
        "site_rationale": profile["site_rationale"],
        "optical_footprint_radius_m": round(opt_radius_m, 1),
        "rf_footprint_radius_m": round(rf_radius_m, 1),
    }
