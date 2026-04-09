"""Model client for communicating with a local LM Studio endpoint."""

from __future__ import annotations

from typing import Any

import requests


LM_STUDIO_URL = "http://127.0.0.1:1234/v1/chat/completions"
MODEL_NAME = "gemma-4-e2b-it"
DEFAULT_TIMEOUT = 120


def call_model(messages: list[dict[str, str]]) -> dict[str, Any]:
    """Send chat messages to the local LM Studio model and return parsed JSON."""
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "temperature": 0.2,
    }

    response = requests.post(LM_STUDIO_URL, json=payload, timeout=DEFAULT_TIMEOUT)
    response.raise_for_status()
    return response.json()
