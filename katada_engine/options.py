"""Connection + profile options for engine_repo v0.1 (self-contained)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from katada_engine import ENGINE_REPO_ROOT

CONNECTION_VERSION = 2
TRAIN_ITERS_BY_TIER = {"fast": 5500, "balanced": 7500, "full": 10000}
DEFAULT_CHECKPOINT_URL = (
    "https://huggingface.co/buckets/apanner/VGGT-1B-Commercial-bucket"
    "/resolve/vggt_1B_commercial.pt"
)

MANIFEST_PATH = ENGINE_REPO_ROOT / "manifest.json"


def load_manifest() -> dict:
    if not MANIFEST_PATH.is_file():
        return {}
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def normalize_profile(value: str | None) -> str:
    profile = (value or "production").strip().lower()
    if profile in ("preview", "production", "hero"):
        return profile
    return "production"


def normalize_model(value: str | None) -> str:
    model = (value or "ppisp").strip().lower()
    if model in ("nerfstudio", "ppisp"):
        return model
    return "ppisp"


def profile_quality_tier(profile: str) -> str:
    manifest = load_manifest()
    entry = (manifest.get("profiles") or {}).get(normalize_profile(profile)) or {}
    tier = str(entry.get("quality_tier") or "balanced").strip().lower()
    if tier in TRAIN_ITERS_BY_TIER:
        return tier
    return "balanced"


def slugify_shot_name(shot_name: str) -> str:
    slug = (shot_name or "").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    return slug or "shot"


def engine_slug_for_model(model: str) -> str:
    return "kat_ppisp" if normalize_model(model) == "ppisp" else "kat_vggt"


def output_stem(storage_prefix: str, model: str, shot_name: str | None = None) -> str:
    shot = slugify_shot_name(shot_name) if shot_name else slugify_shot_name(storage_prefix)
    return f"{shot}_{engine_slug_for_model(model)}"


def default_extract_360_options(profile: str) -> dict:
    manifest = load_manifest()
    entry = (manifest.get("profiles") or {}).get(normalize_profile(profile)) or {}
    base = {
        "enabled": True,
        "max_keyframes": 250,
        "blur_threshold": 100.0,
        "remove_operators": False,
        "pinhole_fov_deg": 90,
        "views_per_equirect": 6,
        "repo": (manifest.get("preprocessing") or {}).get("360extractor", {}).get(
            "repo", "https://github.com/2apanner/Kat_360Extractor.git"
        ),
    }
    base.update(entry.get("extract_360") or {})
    return base


def default_defect_options(profile: str) -> dict:
    manifest = load_manifest()
    defect_cfg = manifest.get("defect_detection") or {}
    entry = (manifest.get("profiles") or {}).get(normalize_profile(profile)) or {}
    profile_defect = entry.get("defect_detection") or {}
    yolo = defect_cfg.get("yolov8") or {}
    crack = defect_cfg.get("crack_model") or {}
    return {
        "enabled": bool(profile_defect.get("enabled", True)),
        "stride": int(profile_defect.get("stride") or 1),
        "yolo_weights": str(yolo.get("weights") or "yolov8n.pt"),
        "yolo_confidence": float(yolo.get("confidence") or 0.35),
        "yolo_iou": float(yolo.get("iou") or 0.45),
        "crack_enabled": bool(crack.get("enabled", False)),
        "crack_weights_url": str(crack.get("weights_url") or ""),
        "crack_confidence": float(crack.get("confidence") or 0.4),
    }


def build_production_connection(
    storage_prefix: str,
    *,
    shot_name: str | None = None,
    model: str = "ppisp",
    frame_count: int | None = None,
    profile: str = "production",
    pose_engine: str = "auto",
    extract_360: dict | None = None,
    defect_detection: dict | None = None,
) -> dict[str, Any]:
    tier = profile_quality_tier(profile)
    manifest = load_manifest()
    engines = manifest.get("engines") or {}
    resolved_extract = default_extract_360_options(profile)
    if extract_360:
        resolved_extract.update(extract_360)
    resolved_defect = default_defect_options(profile)
    if defect_detection:
        resolved_defect.update(defect_detection)

    return {
        "version": CONNECTION_VERSION,
        "pipeline": "prod",
        "storage_prefix": storage_prefix,
        "shot_name": shot_name or slugify_shot_name(storage_prefix),
        "model": normalize_model(model),
        "profile": normalize_profile(profile),
        "pose_engine": pose_engine,
        "quality_tier": tier,
        "train_iters": TRAIN_ITERS_BY_TIER[tier],
        "frame_count": int(frame_count or 0),
        "vggt_checkpoint_url": DEFAULT_CHECKPOINT_URL,
        "vggt_repo": (engines.get("katada_vggt_engine") or {}).get(
            "repo", "https://github.com/2apanner/katada-vggt-engine.git"
        ),
        "engine_repo": (engines.get("katada_vggt_engine") or {}).get(
            "repo", "https://github.com/2apanner/katada-vggt-engine.git"
        ),
        "ppisp_repo": (engines.get("kat_ppisp") or {}).get(
            "repo", "https://github.com/2apanner/kat_ppisp.git"
        ),
        "extract_360": resolved_extract,
        "defect_detection": resolved_defect,
    }
