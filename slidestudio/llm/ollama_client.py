"""Ollama kliens – helyi LLM hívása JSON módban."""

from __future__ import annotations

from typing import Any

import requests

from ..config import Settings


class OllamaError(RuntimeError):
    """Emberi nyelvű hiba az Ollama híváshoz."""


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "llama3.1",
        timeout: int = 180,
    ) -> None:
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or "llama3.1"
        self.timeout = max(10, int(timeout))

    @classmethod
    def from_settings(cls, settings: Settings) -> "OllamaClient":
        return cls(settings.ollama_url, settings.ollama_model, settings.ollama_timeout)

    def list_models(self) -> list[str]:
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=10)
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise OllamaError(
                f"Nem érhető el az Ollama itt: {self.base_url}. Indítsd el az Ollama-t, "
                f"vagy ellenőrizd a Beállításokban megadott URL-t. ({exc.__class__.__name__})"
            ) from exc
        return [m.get("name", "") for m in payload.get("models", []) if m.get("name")]

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        *,
        json_mode: bool = True,
        temperature: float = 0.4,
        num_predict: int = 2400,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": num_predict,
                "top_p": 0.9,
            },
        }
        if system:
            payload["system"] = system
        if json_mode:
            payload["format"] = "json"

        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=self.timeout,
            )
        except requests.Timeout as exc:
            raise OllamaError(
                f"Az Ollama nem válaszolt {self.timeout} másodpercen belül. "
                "Próbálj kisebb diaszámot vagy gyorsabb modellt."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaError(
                f"Nem sikerült kapcsolódni az Ollama-hoz ({self.base_url}). "
                f"Ellenőrizd, hogy fut-e: ollama serve. ({exc.__class__.__name__})"
            ) from exc

        if response.status_code == 404:
            raise OllamaError(
                f"A(z) „{self.model}” modell nincs telepítve. Futtasd: ollama pull {self.model}"
            )
        if response.status_code >= 400:
            detail = _short_detail(response)
            raise OllamaError(f"Ollama hiba ({response.status_code}): {detail}")

        try:
            data = response.json()
        except ValueError as exc:
            raise OllamaError("Az Ollama válasza nem értelmezhető JSON.") from exc

        text = data.get("response") or data.get("message", {}).get("content") or ""
        if not isinstance(text, str) or not text.strip():
            raise OllamaError("Az Ollama üres választ adott. Próbáld újra rövidebb vázlattal.")
        return text

    def check(self) -> tuple[bool, str]:
        """(elérhető, üzenet) – a Beállítások ablak kapcsolatpróbájához."""
        try:
            models = self.list_models()
        except OllamaError as exc:
            return False, str(exc)
        if self.model not in models and f"{self.model}:latest" not in models:
            available = ", ".join(models[:5]) if models else "nincs modell"
            return False, (
                f"Az Ollama fut, de a(z) „{self.model}” modell nem található. "
                f"Elérhető: {available}. Telepítés: ollama pull {self.model}"
            )
        return True, f"Kapcsolat rendben – {self.model}"


def _short_detail(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text[:200] or "ismeretlen hiba"
    if isinstance(data, dict):
        return str(data.get("error") or data)[:300]
    return str(data)[:300]


def decode_json(text: str) -> Any:
    """Segéd: a válasz JSON-ként való dekódolása a javító rétegen át."""
    from .json_repair import loads_lenient

    return loads_lenient(text)


__all__ = ["OllamaClient", "OllamaError", "decode_json"]
