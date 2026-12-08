"""Optional n8n boundary webhook. Sends ids only (no PII); never blocks the workflow."""

from __future__ import annotations

import logging

import httpx
from django.conf import settings

log = logging.getLogger(__name__)


def notify(event: str, payload: dict) -> bool:
    url = settings.N8N_WEBHOOK_URL
    if not url:
        return False
    try:
        httpx.post(url, json={"event": event, **payload}, timeout=5).raise_for_status()
        return True
    except httpx.HTTPError as exc:
        log.warning("n8n webhook %s failed: %s", event, type(exc).__name__)
        return False
