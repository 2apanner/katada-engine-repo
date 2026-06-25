"""Upload helpers for v2 storage layout (+ legacy dual-write)."""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from katada_engine.storage_layout import (
    defects_ai_crops_prefix,
    defects_ai_findings_json,
    defects_ai_findings_legacy,
    defects_ai_manifest_json,
    defects_ai_overlays_prefix,
    extract_360_meta,
    extract_360_meta_legacy,
    frames_full_prefix,
    frames_keyframes_prefix,
    frames_manifest_path,
    frames_pinhole_prefix,
    reconstruction_cameras_prefix,
    reconstruction_lane,
    reconstruction_output_bases,
)


def _log(msg: str) -> None:
    print(msg, flush=True)


def _upload_file(s3, bucket: str, local: Path, key: str) -> None:
    content_type, _ = mimetypes.guess_type(str(local))
    extra = {"ContentType": content_type} if content_type else {}
    if extra:
        s3.upload_file(str(local), bucket, key, ExtraArgs=extra)
    else:
        s3.upload_file(str(local), bucket, key)
    _log(f">> s3://{bucket}/{key}")


def _upload_dir(s3, bucket: str, local_dir: Path, s3_prefix: str) -> int:
    if not local_dir.is_dir():
        return 0
    count = 0
    for path in sorted(local_dir.iterdir()):
        if not path.is_file():
            continue
        key = f"{s3_prefix.rstrip('/')}/{path.name}"
        _upload_file(s3, bucket, path, key)
        count += 1
    return count


def upload_frames_bundle(
    s3,
    bucket: str,
    storage_prefix: str,
    *,
    pinhole_dir: Path,
    keyframes_dir: Path | None = None,
    full_dir: Path | None = None,
    shot_slug: str | None = None,
    extract_meta: dict | None = None,
) -> dict:
    stats: dict = {}
    pinhole_prefix = frames_pinhole_prefix(storage_prefix, shot_slug)
    stats["pinhole"] = _upload_dir(s3, bucket, pinhole_dir, pinhole_prefix)

    if keyframes_dir and keyframes_dir.is_dir():
        stats["keyframes"] = _upload_dir(
            s3, bucket, keyframes_dir, frames_keyframes_prefix(storage_prefix, shot_slug)
        )

    if full_dir and full_dir.is_dir():
        stats["full"] = _upload_dir(
            s3, bucket, full_dir, frames_full_prefix(storage_prefix, shot_slug)
        )

    if extract_meta:
        pinhole_manifest = {
            "version": 1,
            "shot_slug": shot_slug,
            "s3_prefix": pinhole_prefix,
            "frame_count": stats.get("pinhole", 0),
            **extract_meta,
        }
        manifest_local = pinhole_dir.parent / "pinhole.manifest.json"
        manifest_local.write_text(json.dumps(pinhole_manifest, indent=2), encoding="utf-8")
        _upload_file(
            s3,
            bucket,
            manifest_local,
            frames_manifest_path(storage_prefix, "pinhole.json"),
        )

    return stats


def upload_defects_bundle(
    s3,
    bucket: str,
    storage_prefix: str,
    findings_path: Path,
    *,
    crops_dir: Path | None = None,
    overlays_dir: Path | None = None,
) -> None:
    if findings_path.is_file():
        for key in (defects_ai_findings_json(storage_prefix), defects_ai_findings_legacy(storage_prefix)):
            _upload_file(s3, bucket, findings_path, key)

    if crops_dir and crops_dir.is_dir():
        _upload_dir(s3, bucket, crops_dir, defects_ai_crops_prefix(storage_prefix))

    if overlays_dir and overlays_dir.is_dir():
        _upload_dir(s3, bucket, overlays_dir, defects_ai_overlays_prefix(storage_prefix))

    if findings_path.is_file():
        manifest = json.loads(findings_path.read_text(encoding="utf-8"))
        manifest_path = findings_path.parent / "defects.manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        _upload_file(s3, bucket, manifest_path, defects_ai_manifest_json(storage_prefix))


def upload_extract_meta(s3, bucket: str, storage_prefix: str, meta_path: Path) -> None:
    if not meta_path.is_file():
        return
    for key in (extract_360_meta(storage_prefix), extract_360_meta_legacy(storage_prefix)):
        _upload_file(s3, bucket, meta_path, key)


def upload_reconstruction_outputs(
    s3,
    bucket: str,
    storage_prefix: str,
    output_file: Path,
    *,
    pipeline: str,
    processed_dir: Path | None = None,
    log_file: Path | None = None,
) -> list[str]:
    """Upload .ply/.splat to v2 reconstruction paths (+ legacy dual-write)."""
    output_bases = reconstruction_output_bases(storage_prefix, pipeline)
    uploaded: list[str] = []
    uploads: list[tuple[Path, str]] = []

    for output_base in output_bases:
        uploads.append((output_file, f"{output_base}/{output_file.name}"))

    if log_file and log_file.is_file():
        for output_base in output_bases:
            uploads.append((log_file, f"{output_base}/{log_file.name}"))

    if processed_dir and processed_dir.is_dir():
        lane = reconstruction_lane(pipeline)
        cameras_prefix = reconstruction_cameras_prefix(storage_prefix, lane)
        for name in ("camera_index.json", "frame_manifest.json"):
            artifact = processed_dir / name
            if not artifact.is_file():
                continue
            uploads.append((artifact, f"{cameras_prefix}/{name}"))
            for output_base in output_bases:
                uploads.append((artifact, f"{output_base}/{name}"))

    for path, s3_key in uploads:
        _upload_file(s3, bucket, path, s3_key)
        uploaded.append(s3_key)

    return uploaded
