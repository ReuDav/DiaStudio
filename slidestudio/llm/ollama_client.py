"""Ollama kliens – helyi LLM hívása JSON módban."""

from __future__ import annotations

import logging
from typing import Any

import requests

from ..config import DEFAULT_MODEL, Settings


_log = logging.getLogger("diastudio")


class OllamaError(RuntimeError):
    """Emberi nyelvű hiba az Ollama híváshoz."""


class OllamaBadAnswerError(OllamaError):
    """A kapcsolat jó, de a válasz nem használható – érdemes újrapróbálni."""


class OllamaTruncatedError(OllamaBadAnswerError):
    """A válasz elérte a hosszkorlátot, ezért félbeszakadt."""

    def __init__(self, message: str, text: str = "") -> None:
        super().__init__(message)
        self.text = text


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = DEFAULT_MODEL,
        timeout: int = 180,
    ) -> None:
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or DEFAULT_MODEL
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
                "Az AI most nem érhető el, mert az Ollama program nem fut. "
                "Indítsd el a Start menüből, majd ellenőrizd újra."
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
        num_ctx: int | None = None,
        timeout: int | None = None,
    ) -> str:
        # A beállított idő az alsó határ; a hívó a feladathoz mérten emelheti.
        wait = max(self.timeout, int(timeout or 0))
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
        if num_ctx:
            payload["options"]["num_ctx"] = int(num_ctx)
        if system:
            payload["system"] = system
        if json_mode:
            payload["format"] = "json"

        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=wait,
            )
        except requests.Timeout as exc:
            raise OllamaError(
                f"Az AI {max(1, wait // 60)} percen belül nem válaszolt. "
                "Próbálj kisebb diaszámot vagy gyorsabb modellt."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaError(
                "Megszakadt a kapcsolat az AI-val. Nézd meg, fut-e az Ollama program "
                "(Start menü), majd próbáld újra."
            ) from exc

        if response.status_code == 404:
            raise OllamaError(
                f"A(z) „{self.model}” AI-modell még nincs letöltve erre a gépre. "
                "Az 1. lépésben a „Hogyan állítsam be az AI-t?” gomb megmutatja, hogyan "
                "töltheted le, vagy válassz másik modellt a Beállításokban."
            )
        if response.status_code >= 400:
            detail = _short_detail(response)
            _log.error("Ollama %s: %s", response.status_code, detail)
            raise OllamaError(
                "Az AI hibát jelzett, és nem készült el a válasz. Gyakori ok, hogy kevés "
                "a szabad memória: zárj be néhány programot, vagy válassz kisebb modellt "
                "a Beállításokban."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise OllamaError("Az AI válasza nem értelmezhető. Próbáld újra.") from exc

        text = data.get("response") or data.get("message", {}).get("content") or ""
        if not isinstance(text, str) or not text.strip():
            raise OllamaBadAnswerError(
                "Az AI üres választ adott. Próbáld újra, vagy írd le rövidebben a témát."
            )
        if data.get("done_reason") == "length":
            raise OllamaTruncatedError("Az AI válasza félbeszakadt. Próbáld újra.", text)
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
                f"Az Ollama fut, de a(z) „{self.model}” AI-modell még nincs letöltve. "
                f"A gépeden lévő modellek: {available}. A Beállításokban ezek közül is "
                "választhatsz."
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


__all__ = [
    "OllamaBadAnswerError",
    "OllamaClient",
    "OllamaError",
    "OllamaTruncatedError",
    "decode_json",
]
