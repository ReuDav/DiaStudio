"""Ollama kliens – helyi LLM hívása JSON módban."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import requests

from ..config import DEFAULT_MODEL, Settings


_log = logging.getLogger("diastudio")
_SERVER_ERROR = (
    "Az AI hibát jelzett, és nem készült el a válasz. Gyakori ok, hogy kevés a szabad "
    "memória: zárj be néhány programot, vagy válassz kisebb modellt a Beállításokban."
)


class OllamaError(RuntimeError):
    """Emberi nyelvű hiba az Ollama híváshoz."""


class OllamaBadAnswerError(OllamaError):
    """A kapcsolat jó, de a válasz nem használható – érdemes újrapróbálni."""


class OllamaUnavailableError(OllamaError):
    """Nem fut az Ollama, vagy nincs meg a modell: a többi kérés is elbukna."""


class OllamaCancelled(OllamaError):
    """A tanár megszakította a műveletet."""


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
            raise OllamaUnavailableError(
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
        schema: dict[str, Any] | None = None,
        on_text: Callable[[str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> str:
        """Egy válasz. `on_text` megadásakor érkezés közben is jelzi az eddigi szöveget,
        a `should_stop` pedig bármikor megszakíthatja."""
        # A beállított idő az alsó határ; a hívó a feladathoz mérten emelheti.
        wait = max(self.timeout, int(timeout or 0))
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": on_text is not None,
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
            payload["format"] = schema or "json"

        extra = {"stream": True} if on_text is not None else {}
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=wait,
                **extra,
            )
            if on_text is not None and response.status_code < 400:
                return _read_stream(response, on_text, should_stop)
        except requests.Timeout as exc:
            raise OllamaError(
                f"Az AI {max(1, wait // 60)} percen belül nem válaszolt. "
                "Próbálj kisebb diaszámot vagy gyorsabb modellt."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaUnavailableError(
                "Megszakadt a kapcsolat az AI-val. Nézd meg, fut-e az Ollama program "
                "(Start menü), majd próbáld újra."
            ) from exc

        if response.status_code == 404:
            raise OllamaUnavailableError(
                f"A(z) „{self.model}” AI-modell még nincs letöltve erre a gépre. "
                "Az 1. lépésben a „Hogyan állítsam be az AI-t?” gomb megmutatja, hogyan "
                "töltheted le, vagy válassz másik modellt a Beállításokban."
            )
        if response.status_code >= 400:
            detail = _short_detail(response)
            _log.error("Ollama %s: %s", response.status_code, detail)
            raise OllamaError(_SERVER_ERROR)

        try:
            data = response.json()
        except ValueError as exc:
            raise OllamaError("Az AI válasza nem értelmezhető. Próbáld újra.") from exc

        text = data.get("response") or data.get("message", {}).get("content") or ""
        return _checked(text, data.get("done_reason"))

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


def _checked(text: Any, done_reason: Any) -> str:
    if not isinstance(text, str) or not text.strip():
        raise OllamaBadAnswerError(
            "Az AI üres választ adott. Próbáld újra, vagy írd le rövidebben a témát."
        )
    if done_reason == "length":
        raise OllamaTruncatedError("Az AI válasza félbeszakadt. Próbáld újra.", text)
    return text


def _read_stream(
    response: requests.Response,
    on_text: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
) -> str:
    """Soronként egy JSON-darab; a kapcsolat bontása az Ollamát is leállítja."""
    text = ""
    done_reason: Any = "length"  # ha a „done” sor meg sem jön, a válasz csonka
    with response:
        for line in response.iter_lines():
            if should_stop is not None and should_stop():
                raise OllamaCancelled("Megszakítva.")
            if not line:
                continue
            try:
                data = json.loads(line)
            except ValueError as exc:
                raise OllamaBadAnswerError(
                    "Az AI válasza nem értelmezhető. Próbáld újra."
                ) from exc
            if data.get("error"):
                _log.error("Ollama: %s", data["error"])
                raise OllamaError(_SERVER_ERROR)
            text += data.get("response") or ""
            on_text(text)
            if data.get("done"):
                done_reason = data.get("done_reason")
    return _checked(text, done_reason)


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
