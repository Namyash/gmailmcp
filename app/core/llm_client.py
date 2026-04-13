"""LLM client — communicates with a local LM Studio endpoint."""

from __future__ import annotations

from typing import Any

import requests

from app.core.config import LLM_TEMPERATURE, LLM_TIMEOUT, LM_STUDIO_URL, MODEL_NAME


def call_model(messages: list[dict[str, str]]) -> dict[str, Any]:
    """Send a list of chat messages to the local LM Studio model.

    Returns the parsed JSON response dict.
    Raises ``RuntimeError`` with a user-friendly message on failure.
    """
    payload: dict[str, Any] = {
        "model": MODEL_NAME,
        "messages": messages,
        "temperature": LLM_TEMPERATURE,
    }
    try:
        response = requests.post(LM_STUDIO_URL, json=payload, timeout=LLM_TIMEOUT)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "Cannot reach LM Studio. Make sure LM Studio is open and the local "
            f"server is running on {LM_STUDIO_URL}."
        )
    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"LM Studio did not respond within {LLM_TIMEOUT}s. "
            "The model may be loading — please wait a moment and try again."
        )
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "?"
        raise RuntimeError(
            f"LM Studio returned an error (HTTP {status}). "
            "Check that a model is fully loaded and try again."
        ) from exc
