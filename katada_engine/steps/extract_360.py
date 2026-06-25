#!/usr/bin/env python3
"""360° footage preprocessing — 360Extractor with Katada fallback."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".insv"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
KAT_360EXTRACTOR_REPO = "https://github.com/2apanner/Kat_360Extractor.git"


def _log(msg: str) -> None:
    print(msg, flush=True)


def _blur_score(path: Path) -> float:
    import cv2
    import numpy as np

    gray = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return 0.0
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _motion_score(prev_path: Path, curr_path: Path) -> float:
    import cv2
    import numpy as np

    prev = cv2.imread(str(prev_path), cv2.IMREAD_GRAYSCALE)
    curr = cv2.imread(str(curr_path), cv2.IMREAD_GRAYSCALE)
    if prev is None or curr is None:
        return 0.0
    if prev.shape != curr.shape:
        curr = cv2.resize(curr, (prev.shape[1], prev.shape[0]))
    diff = cv2.absdiff(prev, curr)
    return float(np.mean(diff))


def _find_source_media(raw_dir: Path) -> Path | None:
    for ext in VIDEO_EXTS:
        matches = sorted(raw_dir.rglob(f"*{ext}"))
        if matches:
            return matches[0]
    images = sorted(p for p in raw_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
    if len(images) >= 3:
        return raw_dir
    return None


def _extract_video_frames(video_path: Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "equirect_%06d.jpg")
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-qscale:v",
        "2",
        pattern,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "ffmpeg failed")[-800:])
    frames = sorted(out_dir.glob("equirect_*.jpg"))
    if len(frames) < 3:
        raise RuntimeError(f"Need at least 3 frames from video, got {len(frames)}")
    return frames


def _collect_image_frames(raw_dir: Path, out_dir: Path) -> list[Path]:
    images = sorted(p for p in raw_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
    if len(images) < 3:
        raise RuntimeError(f"Need at least 3 images, found {len(images)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for idx, src in enumerate(images):
        dest = out_dir / f"equirect_{idx:06d}.jpg"
        shutil.copy2(src, dest)
        written.append(dest)
    return written


def _select_keyframes(
    frames: list[Path],
    *,
    max_keyframes: int,
    blur_threshold: float,
) -> list[Path]:
    if len(frames) <= max_keyframes:
        candidates = frames
    else:
        scores: list[tuple[float, Path]] = []
        prev = frames[0]
        scores.append((0.0, prev))
        for frame in frames[1:]:
            scores.append((_motion_score(prev, frame), frame))
            prev = frame
        scores.sort(key=lambda item: item[0], reverse=True)
        top = sorted((item[1] for item in scores[:max_keyframes]), key=lambda p: p.name)
        candidates = top

    kept: list[Path] = []
    for frame in candidates:
        if _blur_score(frame) >= blur_threshold:
            kept.append(frame)
    return kept or candidates[:max_keyframes]


def _equirect_to_pinhole(
    equirect_path: Path,
    out_dir: Path,
    *,
    frame_idx: int,
    fov_deg: float,
    views_per_equirect: int,
) -> list[Path]:
    import cv2
    import numpy as np

    img = cv2.imread(str(equirect_path))
    if img is None:
        return []
    h, w = img.shape[:2]
    out_h = max(256, h // 2)
    out_w = out_h
    fov = math.radians(fov_deg)
    focal = 0.5 * out_w / math.tan(fov / 2.0)
    cx = (out_w - 1) / 2.0
    cy = (out_h - 1) / 2.0
    K = np.array([[focal, 0, cx], [0, focal, cy], [0, 0, 1]], dtype=np.float64)

    written: list[Path] = []
    for view_idx in range(views_per_equirect):
        yaw = (360.0 / views_per_equirect) * view_idx
        yaw_rad = math.radians(yaw)
        R = np.array(
            [
                [math.cos(yaw_rad), 0, math.sin(yaw_rad)],
                [0, 1, 0],
                [-math.sin(yaw_rad), 0, math.cos(yaw_rad)],
            ],
            dtype=np.float64,
        )
        map_x = np.zeros((out_h, out_w), dtype=np.float32)
        map_y = np.zeros((out_h, out_w), dtype=np.float32)
        for y in range(out_h):
            for x in range(out_w):
                ray_cam = np.linalg.inv(K) @ np.array([x, y, 1.0])
                ray_world = R @ ray_cam
                ray_world = ray_world / np.linalg.norm(ray_world)
                lon = math.atan2(ray_world[0], ray_world[2])
                lat = math.asin(max(-1.0, min(1.0, ray_world[1])))
                u = (lon / math.pi + 1.0) * 0.5 * (w - 1)
                v = (0.5 - lat / math.pi) * (h - 1)
                map_x[y, x] = float(u)
                map_y[y, x] = float(v)
        pinhole = cv2.remap(img, map_x, map_y, interpolation=cv2.INTER_LINEAR)
        dest = out_dir / f"frame_{frame_idx:04d}_v{view_idx}.jpg"
        cv2.imwrite(str(dest), pinhole, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        written.append(dest)
    return written


def _build_extractor_config(options: dict) -> dict:
    """Kat_360Extractor JSON config — keys match SettingsManager.DEFAULT_SETTINGS."""
    interval = float(
        options.get("interval_sec")
        or options.get("extract_interval_sec")
        or 1.0
    )
    return {
        "fov": float(options.get("pinhole_fov_deg") or 90),
        "camera_count": int(options.get("views_per_equirect") or 6),
        "interval_value": interval,
        "resolution": int(options.get("target_long_edge") or 1920),
        "blur_filter_enabled": True,
        "blur_threshold": float(options.get("blur_threshold") or 100.0),
        "ai_mode": "Mask" if options.get("remove_operators") else "None",
        "output_format": "jpg",
        "naming_mode": "simple",
        "image_pattern": "frame_{frame}_{camera}",
        "layout_mode": "ring",
    }


def _collect_pinhole_frames(search_root: Path) -> list[Path]:
    frames = sorted(
        p
        for p in search_root.rglob("*.jpg")
        if p.is_file() and "_mask" not in p.stem.lower()
    )
    return frames


def _resolve_extractor_root(options: dict, work_dir: Path) -> Path | None:
    env_root = options.get("local_root") or os.environ.get("KATADA_360EXTRACTOR_ROOT")
    if env_root:
        candidate = Path(str(env_root)).resolve()
        if (candidate / "src" / "main.py").is_file():
            return candidate

    repo = str(options.get("repo") or KAT_360EXTRACTOR_REPO)
    clone_dir = work_dir / "kat_360extractor"
    if (clone_dir / "src" / "main.py").is_file():
        return clone_dir

    _log(f">> Cloning Kat_360Extractor from {repo}")
    result = subprocess.run(
        ["git", "clone", "--depth", "1", repo, str(clone_dir)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if result.returncode != 0:
        _log(f">> Kat_360Extractor clone failed: {(result.stderr or result.stdout)[-400:]}")
        return None
    return clone_dir if (clone_dir / "src" / "main.py").is_file() else None


def _try_360extractor(
    source: Path,
    out_dir: Path,
    options: dict,
    *,
    work_dir: Path,
    keyframes_dir: Path | None = None,
) -> list[Path] | None:
    clone_dir = _resolve_extractor_root(options, work_dir)
    if clone_dir is None:
        return None

    req = clone_dir / "requirements.txt"
    if req.is_file():
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "-r", str(req)],
            check=False,
            timeout=900,
        )

    extractor_input = keyframes_dir if keyframes_dir and keyframes_dir.is_dir() else source
    out_dir.mkdir(parents=True, exist_ok=True)

    config = _build_extractor_config(options)
    config_path = work_dir / "kat_360extractor_config.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    main_py = clone_dir / "src" / "main.py"
    cmd = [
        sys.executable,
        str(main_py),
        "--config",
        str(config_path),
        "--input",
        str(extractor_input),
        "--output",
        str(out_dir),
        "--interval",
        str(config["interval_value"]),
        "--camera-count",
        str(config["camera_count"]),
        "--resolution",
        str(config["resolution"]),
    ]
    if options.get("remove_operators"):
        cmd.append("--ai-mask")

    _log(f">> Running Kat_360Extractor: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=7200, cwd=str(clone_dir))
    if result.returncode != 0:
        _log(f">> Kat_360Extractor failed: {(result.stderr or result.stdout)[-600:]}")
        return None

    frames = _collect_pinhole_frames(out_dir)
    if len(frames) < 3:
        frames = _collect_pinhole_frames(out_dir.parent)
    if len(frames) >= 3:
        return frames
    return None


def run_extract_360(
    raw_zip: Path,
    out_dir: Path,
    *,
    options: dict,
    work_dir: Path,
) -> dict:
    """Extract pinhole frames from equirectangular footage. Returns metadata dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = work_dir / "raw_staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(raw_zip, "r") as zf:
        zf.extractall(staging)

    source = _find_source_media(staging)
    if source is None:
        raise RuntimeError("No video or image sequence found in raw/images.zip")

    equirect_dir = work_dir / "equirect_frames"
    if equirect_dir.exists():
        shutil.rmtree(equirect_dir)
    equirect_dir.mkdir(parents=True, exist_ok=True)

    if source.is_file():
        equirect_frames = _extract_video_frames(source, equirect_dir)
        source_kind = "video"
        source_name = source.name
    else:
        equirect_frames = _collect_image_frames(source, equirect_dir)
        source_kind = "images"
        source_name = "image_sequence"

    max_keyframes = int(options.get("max_keyframes") or 250)
    blur_threshold = float(options.get("blur_threshold") or 100.0)
    keyframes = _select_keyframes(
        equirect_frames,
        max_keyframes=max_keyframes,
        blur_threshold=blur_threshold,
    )
    _log(f">> Keyframe selection: {len(equirect_frames)} → {len(keyframes)} frames")

    keyframes_dir = work_dir / "keyframes"
    if keyframes_dir.exists():
        shutil.rmtree(keyframes_dir)
    keyframes_dir.mkdir(parents=True, exist_ok=True)
    for idx, kf in enumerate(keyframes):
        dest = keyframes_dir / f"keyframe_{idx:04d}.jpg"
        shutil.copy2(kf, dest)

    extractor_frames = _try_360extractor(
        source if source.is_file() else equirect_dir,
        out_dir,
        options,
        work_dir=work_dir,
        keyframes_dir=keyframes_dir,
    )

    pinhole_frames: list[Path] = []
    if extractor_frames:
        pinhole_frames = extractor_frames
        method = "kat_360extractor"
    else:
        _log(">> Kat_360Extractor unavailable — using Katada equirect→pinhole fallback")
        fov_deg = float(options.get("pinhole_fov_deg") or 90)
        views = int(options.get("views_per_equirect") or 6)
        for idx, frame in enumerate(keyframes):
            pinhole_frames.extend(
                _equirect_to_pinhole(
                    frame,
                    out_dir,
                    frame_idx=idx,
                    fov_deg=fov_deg,
                    views_per_equirect=views,
                )
            )
        method = "katada_fallback"

    if len(pinhole_frames) < 3:
        raise RuntimeError(f"Extract step produced only {len(pinhole_frames)} pinhole frames")

    full_dir = work_dir / "full_equirect"
    if full_dir.exists():
        shutil.rmtree(full_dir)
    full_dir.mkdir(parents=True, exist_ok=True)
    for idx, frame in enumerate(equirect_frames):
        dest = full_dir / f"equirect_{idx:06d}.jpg"
        shutil.copy2(frame, dest)

    meta = {
        "method": method,
        "source_kind": source_kind,
        "source_name": source_name,
        "equirect_count": len(equirect_frames),
        "keyframe_count": len(keyframes),
        "pinhole_count": len(pinhole_frames),
        "options": options,
        "frames": [p.name for p in pinhole_frames],
        "keyframes_dir": str(keyframes_dir),
        "full_equirect_dir": str(full_dir),
    }
    meta_path = out_dir / "extract_360.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _log(f">> Extract complete: {len(pinhole_frames)} pinhole frames ({method})")
    return meta
