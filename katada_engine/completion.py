"""Notify Katada App when the production pipeline finishes on S3."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


def notify_production_complete(connection: dict[str, Any]) -> bool:
    """
    POST to Katada /jobs/production/complete when completion block is present.
    Returns True on success. Failures are non-fatal — app poll-sync can finalize later.
    """
    completion = connection.get("completion") or {}
    url = str(completion.get("url") or "").strip()
    secret = str(completion.get("secret") or "").strip()
    job_id = str(completion.get("job_id") or connection.get("job_id") or "").strip()
    if not url or not secret or not job_id:
        return False

    body = json.dumps(
        {
            "job_id": job_id,
            "completion_secret": secret,
            "auto_discover": True,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return 200 <= int(response.status) < 300
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        print(f"WARNING: completion callback HTTP {exc.code}: {detail}", flush=True)
        return False
    except Exception as exc:
        print(f"WARNING: completion callback failed (app poll-sync will retry): {exc}", flush=True)
        return False
