"""LLM-réteg."""

from .generator import (
    DeckGenerator,
    GenerationRequest,
    IncompleteDeckError,
    SlideAssistant,
    SlideEditError,
    SlideEditRequest,
    build_prompt,
    build_slide_prompt,
    generate_deck,
)
from .json_repair import JSONRepairError, loads_lenient
from .limits import expected_duration_text
from .ollama_client import OllamaClient, OllamaError
from .parser import DeckParseError, ensure_slide_count, parse_deck

__all__ = [
    "DeckGenerator",
    "GenerationRequest",
    "IncompleteDeckError",
    "expected_duration_text",
    "build_prompt",
    "build_slide_prompt",
    "generate_deck",
    "JSONRepairError",
    "loads_lenient",
    "OllamaClient",
    "OllamaError",
    "DeckParseError",
    "ensure_slide_count",
    "parse_deck",
    "SlideAssistant",
    "SlideEditError",
    "SlideEditRequest",
]
