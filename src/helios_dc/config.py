from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from dotenv import dotenv_values, load_dotenv
from pydantic import BaseModel, ConfigDict, Field


def _extract_project_ref(project_ref: str, supabase_url: str) -> str:
    ref = project_ref.strip()
    if ref:
        return ref
    url = supabase_url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if host.endswith(".supabase.co"):
        return host.split(".", 1)[0]
    return ""


class SupabaseSettings(BaseModel):
    """Configuration for Helios-DC Supabase PostgreSQL, PostgREST, and NASA API access."""

    model_config = ConfigDict(extra="ignore")

    project_name: str = "HeliosDC"
    supabase_url: str = ""
    project_ref: str = ""
    pooler_host: str = ""
    db_password: str = Field(default="", repr=False, exclude=True)
    database_url: str = Field(default="", repr=False, exclude=True)
    publishable_key_name: str = "heliosdc"
    publishable_key: str = Field(default="", repr=False, exclude=True)
    nasa_api_key: str = Field(default="DEMO_KEY", repr=False, exclude=True)

    @classmethod
    def from_env(
        cls,
        env_path: Path | str | None = None,
        *,
        use_dotenv: bool = True,
    ) -> SupabaseSettings:
        """Load settings from `.env` (via `dotenv.load_dotenv`) merged with `os.environ`."""
        env_map: dict[str, str] = {}
        if use_dotenv:
            if env_path is not None:
                path_obj = Path(env_path)
                if path_obj.exists():
                    load_dotenv(dotenv_path=path_obj, override=False)
                    for k, v in dotenv_values(path_obj).items():
                        if v is not None:
                            env_map[k] = v
            else:
                load_dotenv(override=False)

        def _get(key: str, default: str = "") -> str:
            if env_path is not None and key in env_map:
                val = os.environ.get(key)
                return val if val is not None else env_map[key]
            return os.environ.get(key, default)

        return cls(
            project_name=_get("SUPABASE_PROJECT_NAME", "HeliosDC") or "HeliosDC",
            supabase_url=_get("SUPABASE_URL", ""),
            project_ref=_get("SUPABASE_PROJECT_REF", ""),
            pooler_host=_get("SUPABASE_POOLER_HOST", ""),
            db_password=_get("SUPABASE_DB_PASSWORD", ""),
            database_url=_get("DATABASE_URL", ""),
            publishable_key_name=_get("SUPABASE_PUBLISHABLE_KEY_NAME", "heliosdc") or "heliosdc",
            publishable_key=_get("SUPABASE_PUBLISHABLE_KEY", ""),
            nasa_api_key=_get("NASA_API_KEY", "DEMO_KEY") or "DEMO_KEY",
        )

    def resolve_database_url(self) -> str | None:
        """Resolve PostgreSQL DSN from `DATABASE_URL` or `project_ref` + `db_password`."""
        explicit = self.database_url.strip()
        if explicit:
            return explicit
        ref = _extract_project_ref(self.project_ref, self.supabase_url)
        pw = self.db_password
        if not ref or not pw:
            return None
        encoded_pw = quote_plus(pw)
        pooler = self.pooler_host.strip()
        if pooler:
            return f"postgresql://postgres.{ref}:{encoded_pw}@{pooler}:6543/postgres?sslmode=require"
        return f"postgresql://postgres:{encoded_pw}@db.{ref}.supabase.co:5432/postgres?sslmode=require"

    def redacted_status(self) -> dict[str, Any]:
        """Return safe connection metadata without exposing passwords or raw DSN credentials."""
        has_url = bool(self.supabase_url.strip())
        has_key = bool(self.publishable_key.strip())
        has_db_url = self.resolve_database_url() is not None
        missing: list[str] = []
        if not has_url:
            missing.append("SUPABASE_URL")
        if not has_key:
            missing.append("SUPABASE_PUBLISHABLE_KEY")
        if not has_db_url:
            missing.append("DATABASE_URL / SUPABASE_DB_PASSWORD")
        return {
            "project_name": self.project_name,
            "key_name": self.publishable_key_name,
            "has_publishable_key": has_key,
            "has_url": has_url,
            "has_database_url": has_db_url,
            "missing": missing,
        }


def redact_secret_text(text: str, settings: SupabaseSettings | None = None) -> str:
    """Scrub database passwords and DSN userinfo from diagnostic strings."""
    cleaned = re.sub(r"(postgres(?:ql)?://[^:/\s]+:)([^@\s]+)(@)", r"\1***\3", text)
    if settings is not None:
        for secret in (settings.db_password, settings.publishable_key):
            if secret:
                cleaned = cleaned.replace(secret, "***").replace(quote_plus(secret), "***")
    return cleaned
