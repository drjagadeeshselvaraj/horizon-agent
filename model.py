"""Optional OpenAI-compatible JSON chat backend; no network calls without configuration."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class ModelError(RuntimeError):
    pass


class OpenAICompatibleProvider:
    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 model: str | None = None, timeout: int = 60):
        self.base_url = (base_url or os.getenv("HORIZON_API_BASE", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("HORIZON_API_KEY", "")
        self.model = model if model is not None else os.getenv("HORIZON_MODEL", "")
        self.timeout = timeout

    @property
    def ready(self) -> bool:
        if not self.model:
            return False
        if self.api_key:
            return True
        return self.base_url.startswith(("http://localhost", "http://127.0.0.1"))

    def generate_json(self, system_prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.ready:
            raise ModelError("No model backend configured. Set HORIZON_MODEL and HORIZON_API_KEY, or a local HORIZON_API_BASE.")
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(f"{self.base_url}/chat/completions", data=body,
                                         headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", errors="replace")
            raise ModelError(f"Model endpoint returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ModelError(f"Could not get a valid response from the configured model: {exc}") from exc
        try:
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):
                content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
            result = json.loads(str(content))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ModelError("Model response was not a JSON object") from exc
        if not isinstance(result, dict):
            raise ModelError("Model response must be a JSON object")
        return result
