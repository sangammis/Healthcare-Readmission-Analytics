"""Bounded, synchronous Ollama generation for local model workflows."""
import requests

from app.config import Settings


class OllamaError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def generate(prompt: str, settings: Settings) -> dict:
    return _generate(prompt, settings)


def generate_structured(prompt: str, settings: Settings, schema: dict) -> dict:
    """Request a JSON-schema response without changing plain generation."""
    return _generate(prompt, settings, schema)


def _generate(prompt: str, settings: Settings, schema: dict | None = None) -> dict:
    body = {
        "model": settings.model_name,
        "prompt": prompt,
        "stream": False,
        "keep_alive": settings.ollama_keep_alive_seconds,
        "options": {
            "num_ctx": settings.ollama_num_ctx,
            "num_predict": settings.ollama_num_predict,
        },
    }
    if schema is not None:
        body["format"] = schema
    try:
        response = requests.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/generate",
            json=body,
            timeout=(
                settings.ollama_connect_timeout_seconds,
                settings.ollama_read_timeout_seconds,
            ),
        )
        response.raise_for_status()
    except requests.Timeout as exc:
        raise OllamaError(504, "Local model generation timed out. Retry when the model is idle.") from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status == 404:
            raise OllamaError(503, "The configured local model is not available.") from exc
        if status == 429 or status == 503:
            raise OllamaError(503, "The local model is busy or unavailable. Retry shortly.") from exc
        raise OllamaError(502, "The local model returned an error. Check Ollama logs.") from exc
    except requests.RequestException as exc:
        raise OllamaError(503, "Cannot reach the local model. Check Ollama readiness.") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise OllamaError(502, "The local model returned an invalid response.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("response"), str):
        raise OllamaError(502, "The local model returned an invalid response.")
    if not payload["response"].strip():
        raise OllamaError(502, "The local model returned an empty response.")
    return payload
