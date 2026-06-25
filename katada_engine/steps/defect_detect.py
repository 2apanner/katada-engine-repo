#!/usr/bin/env python3
"""Facade defect detection — YOLOv8 + optional crack classifier."""
from __future__ import annotations

import json
import uuid
import urllib.request
from pathlib import Path

DEFECT_CLASSES = (
    "crack",
    "spalling",
    "corrosion",
    "moisture_stain",
    "delamination",
    "efflorescence",
    "other",
)


def _log(msg: str) -> None:
    print(msg, flush=True)


def _download_weights(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        return dest
    _log(f">> Downloading weights → {dest.name}")
    urllib.request.urlretrieve(url, dest)
    return dest


def _map_label(label: str) -> str:
    normalized = label.strip().lower().replace(" ", "_")
    for defect in DEFECT_CLASSES:
        if defect in normalized or normalized in defect:
            return defect
    if "crack" in normalized:
        return "crack"
    if "spall" in normalized:
        return "spalling"
    if "rust" in normalized or "corros" in normalized:
        return "corrosion"
    if "stain" in normalized or "moist" in normalized:
        return "moisture_stain"
    return "other"


def _save_crop_and_overlay(
    frame_path: Path,
    bbox_xyxy: list[float],
    finding_id: str,
    crops_dir: Path,
    overlays_dir: Path,
) -> None:
    import cv2

    img = cv2.imread(str(frame_path))
    if img is None:
        return
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in bbox_xyxy]
    x1 = max(0, min(x1, w - 1))
    x2 = max(0, min(x2, w))
    y1 = max(0, min(y1, h - 1))
    y2 = max(0, min(y2, h))
    if x2 <= x1 or y2 <= y1:
        return

    crops_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)
    crop = img[y1:y2, x1:x2]
    cv2.imwrite(str(crops_dir / f"{finding_id}.jpg"), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    overlay = img.copy()
    cv2.rectangle(overlay, (x1, y1), (x2, y2), (0, 200, 255), 2)
    cv2.imwrite(str(overlays_dir / f"{finding_id}.jpg"), overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 90])


def run_defect_detection(
    frames_dir: Path,
    out_path: Path,
    *,
    options: dict,
    assets_dir: Path | None = None,
) -> dict:
    """Run YOLOv8 (+ optional crack model). Writes findings.json + crops/overlays."""
    assets_root = assets_dir or out_path.parent
    crops_dir = assets_root / "crops"
    overlays_dir = assets_root / "overlays"

    if not options.get("enabled", True):
        meta = {"enabled": False, "detections": []}
        out_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError("ultralytics not installed — pip install ultralytics") from exc

    frames = sorted(frames_dir.glob("frame_*.jpg"))
    if not frames:
        frames = sorted(
            p for p in frames_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
        )
    stride = max(1, int(options.get("stride") or 1))
    sampled = frames[::stride]
    if not sampled:
        raise RuntimeError("No frames available for defect detection")

    yolo_weights = str(options.get("yolo_weights") or "yolov8n.pt")
    yolo_conf = float(options.get("yolo_confidence") or 0.35)
    yolo_iou = float(options.get("yolo_iou") or 0.45)

    _log(f">> YOLOv8 defect scan on {len(sampled)} frames (stride={stride})")
    yolo = YOLO(yolo_weights)

    crack_model = None
    if options.get("crack_enabled") and options.get("crack_weights_url"):
        crack_weights_path = _download_weights(
            str(options["crack_weights_url"]),
            frames_dir.parent / "models" / "crack.pt",
        )
        crack_model = YOLO(str(crack_weights_path))
        _log(">> Crack classifier loaded")

    detections: list[dict] = []

    def append_detection(frame_path: Path, model: str, label: str, raw_label: str, conf: float, xyxy: list[float]) -> None:
        finding_id = uuid.uuid4().hex[:12]
        _save_crop_and_overlay(frame_path, xyxy, finding_id, crops_dir, overlays_dir)
        detections.append(
            {
                "id": finding_id,
                "frame": frame_path.name,
                "model": model,
                "label": label,
                "raw_label": raw_label,
                "confidence": conf,
                "bbox_xyxy": xyxy,
                "crop_key": f"{finding_id}.jpg",
                "overlay_key": f"{finding_id}.jpg",
                "ai_detected": True,
            }
        )

    for frame_path in sampled:
        results = yolo.predict(
            source=str(frame_path),
            conf=yolo_conf,
            iou=yolo_iou,
            verbose=False,
        )
        for result in results:
            boxes = result.boxes
            if boxes is None:
                continue
            for box in boxes:
                cls_id = int(box.cls.item())
                label = result.names.get(cls_id, str(cls_id))
                xyxy = [float(v) for v in box.xyxy[0].tolist()]
                append_detection(
                    frame_path,
                    "yolov8",
                    _map_label(label),
                    label,
                    float(box.conf.item()),
                    xyxy,
                )

        if crack_model is not None:
            crack_results = crack_model.predict(
                source=str(frame_path),
                conf=float(options.get("crack_confidence") or 0.4),
                verbose=False,
            )
            for result in crack_results:
                boxes = result.boxes
                if boxes is None:
                    continue
                for box in boxes:
                    xyxy = [float(v) for v in box.xyxy[0].tolist()]
                    append_detection(
                        frame_path,
                        "crack_classifier",
                        "crack",
                        "crack",
                        float(box.conf.item()),
                        xyxy,
                    )

    meta = {
        "version": 1,
        "enabled": True,
        "frame_count": len(sampled),
        "detection_count": len(detections),
        "yolo_weights": yolo_weights,
        "crack_enabled": bool(crack_model),
        "detections": detections,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _log(f">> Defect detection complete: {len(detections)} flags (+ crops/overlays)")
    return meta
