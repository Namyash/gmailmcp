"""LLM client — communicates with a local LM Studio endpoint."""

from __future__ import annotations

from typing import Any

import requests

from app.core.config import LLM_TEMPERATURE, LLM_TIMEOUT, LM_STUDIO_URL, MODEL_NAME


def call_model(messages: list[dict[str, str]]) -> dict[str, Any]:
    """Send a list of chat messages to the local LM Studio model.

    Returns the parsed JSON response dict.
    Raises ``requests.HTTPError`` on non-2xx responses.
    """
    payload: dict[str, Any] = {
        "model": MODEL_NAME,
        "messages": messages,
        "temperature": LLM_TEMPERATURE,
    }
    response = requests.post(LM_STUDIO_URL, json=payload, timeout=LLM_TIMEOUT)
    response.raise_for_status()
    return response.json()
