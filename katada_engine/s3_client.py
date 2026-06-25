"""Minimal S3 client helpers for the engine container."""

from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.config import Config

from katada_engine.storage_layout import (
    pipeline_connection_key,
    pipeline_connection_legacy,
    raw_zip_download_keys,
)


def make_s3_client(conn: dict[str, Any]):
    endpoint = conn.get("s3_endpoint_url")
    client_kwargs: dict = {
        "region_name": str(conn.get("aws_region") or "ap-southeast-1"),
        "config": Config(signature_version="s3v4"),
    }
    if endpoint:
        client_kwargs["endpoint_url"] = endpoint
    return boto3.client(
        "s3",
        aws_access_key_id=str(conn["aws_access_key_id"]),
        aws_secret_access_key=str(conn["aws_secret_access_key"]),
        **client_kwargs,
    )


def load_connection_file(path) -> dict[str, Any]:
    from pathlib import Path

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    print(f">> Loaded connection: {path}", flush=True)
    return data


def fetch_connection_from_s3(client, bucket: str, storage_prefix: str) -> dict[str, Any]:
    for key in (pipeline_connection_key(storage_prefix), pipeline_connection_legacy(storage_prefix)):
        try:
            obj = client.get_object(Bucket=bucket, Key=key)
            data = json.loads(obj["Body"].read().decode("utf-8"))
            print(f">> Loaded connection from s3://{bucket}/{key}", flush=True)
            return data
        except Exception:
            continue
    raise FileNotFoundError(f"connection.json not found for {storage_prefix}")


def download_raw_zip(client, bucket: str, storage_prefix: str, dest) -> str:
    from pathlib import Path

    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for key in raw_zip_download_keys(storage_prefix):
        print(f"\n=== Download raw footage ===\n>> s3://{bucket}/{key}", flush=True)
        try:
            client.download_file(bucket, key, str(dest_path))
            return key
        except Exception as exc:
            last_err = exc
            print(f">> Skip {key}: {exc}", flush=True)
    raise RuntimeError(f"Could not download raw zip for {storage_prefix}: {last_err}")
