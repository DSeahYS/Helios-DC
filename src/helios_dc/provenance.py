from __future__ import annotations

import hashlib
import importlib.metadata
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from helios_dc.models import ProvenanceBundle, SimulationConfig, SimulationSummary


def compute_config_sha256(config: SimulationConfig) -> str:
    """Return deterministic SHA-256 hex digest of a ``SimulationConfig``."""
    canonical = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_seed_manifest(seeds_dir: Path | None = None) -> dict[str, str]:
    """Compute SHA-256 digests for every seed snapshot under ``data/seeds/``."""
    target_dir = (
        seeds_dir
        if seeds_dir is not None
        else Path(__file__).resolve().parents[2] / "data" / "seeds"
    )
    if not target_dir.exists():
        return {}
    manifest: dict[str, str] = {}
    for path in sorted(target_dir.glob("*.json")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest[path.name] = digest
    return manifest


def get_model_versions() -> dict[str, str]:
    """Collect installed package versions for reproducibility provenance."""
    packages = (
        "helios-dc",
        "satkit",
        "aep8",
        "astropy",
        "numpy",
        "scipy",
        "pydantic",
        "pint",
        "duckdb",
        "httpx",
    )
    versions: dict[str, str] = {}
    for pkg in packages:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "unavailable"
    return versions


def build_provenance_bundle(
    config: SimulationConfig,
    summary: SimulationSummary,
    seeds_dir: Path | None = None,
    api_sources: dict[str, dict[str, Any]] | None = None,
) -> ProvenanceBundle:
    """Assemble a complete ``ProvenanceBundle`` for a simulation run."""
    return ProvenanceBundle(
        generated_utc=datetime.now(timezone.utc),
        config_sha256=compute_config_sha256(config),
        seed_manifest=compute_seed_manifest(seeds_dir),
        api_sources=api_sources or {},
        model_versions=get_model_versions(),
        summary=summary,
    )


def export_provenance_bundle(bundle: ProvenanceBundle, output_path: Path) -> Path:
    """Write ``ProvenanceBundle`` JSON deterministically to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
    return output_path
