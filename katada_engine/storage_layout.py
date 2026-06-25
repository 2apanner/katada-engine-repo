#!/usr/bin/env python3
"""Portable S3 key layout (v2) for pilot / Colab runners — mirrors katada_app storage_keys."""
from __future__ import annotations

PROJECTS = "projects"


def project_root(storage_prefix: str) -> str:
    return f"{PROJECTS}/{storage_prefix}"


# --- Raw ---


def raw_ingest_zip(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/raw/ingest/images.zip"


def raw_images_zip_legacy(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/raw/images.zip"


def raw_zip_download_keys(storage_prefix: str) -> list[str]:
    """Try v2 ingest path first, then legacy."""
    return [raw_ingest_zip(storage_prefix), raw_images_zip_legacy(storage_prefix)]


# --- Frames ---


def frames_full_prefix(storage_prefix: str, shot_slug: str | None = None) -> str:
    base = f"{project_root(storage_prefix)}/processed/frames/full"
    return f"{base}/{shot_slug}" if shot_slug else base


def frames_keyframes_prefix(storage_prefix: str, shot_slug: str | None = None) -> str:
    base = f"{project_root(storage_prefix)}/processed/frames/keyframes"
    return f"{base}/{shot_slug}" if shot_slug else base


def frames_pinhole_prefix(storage_prefix: str, shot_slug: str | None = None) -> str:
    base = f"{project_root(storage_prefix)}/processed/frames/pinhole"
    return f"{base}/{shot_slug}" if shot_slug else base


def frames_engine_prefix(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/frames/engine"


def frames_manifest_path(storage_prefix: str, name: str) -> str:
    return f"{project_root(storage_prefix)}/processed/frames/manifests/{name}"


# --- Reconstruction ---


def reconstruction_lane(lane: str) -> str:
    """Normalize pipeline lane name → reconstruction subfolder."""
    normalized = (lane or "pilot").strip().lower()
    if normalized in ("prod", "production"):
        return "production"
    if normalized == "test":
        return "test"
    if normalized == "preview":
        return "preview"
    return "pilot"


def reconstruction_base(storage_prefix: str, lane: str) -> str:
    return f"{project_root(storage_prefix)}/processed/reconstruction/{reconstruction_lane(lane)}"


def reconstruction_legacy_base(storage_prefix: str, lane: str) -> str | None:
    """Legacy flat processed/{lane}/ — dual-write during migration."""
    normalized = reconstruction_lane(lane)
    if normalized in ("production", "pilot", "test"):
        return f"{project_root(storage_prefix)}/processed/{normalized}"
    return None


def reconstruction_output_bases(storage_prefix: str, pipeline: str | None) -> list[str]:
    """All S3 prefixes to write reconstruction artifacts (v2 + legacy)."""
    lane = reconstruction_lane(pipeline or "pilot")
    bases = [reconstruction_base(storage_prefix, lane)]
    legacy = reconstruction_legacy_base(storage_prefix, lane)
    if legacy and legacy not in bases:
        bases.append(legacy)
    return bases


def reconstruction_cameras_prefix(storage_prefix: str, lane: str) -> str:
    return f"{reconstruction_base(storage_prefix, lane)}/cameras"


# --- Defects ---


def defects_ai_findings_json(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/defects/ai/findings.json"


def defects_ai_findings_legacy(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/production/defects.json"


def defects_ai_manifest_json(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/defects/ai/manifest.json"


def defects_ai_crops_prefix(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/defects/ai/crops"


def defects_ai_overlays_prefix(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/defects/ai/overlays"


# --- Extract ---


def extract_360_meta(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/extract/extract_360.meta.json"


def extract_360_meta_legacy(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/processed/production/extract_360.meta.json"


# --- Pipeline config ---


def pipeline_connection_key(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/pipeline/connection.json"


def pipeline_connection_legacy(storage_prefix: str) -> str:
    return f"{project_root(storage_prefix)}/pilot/connection.json"
