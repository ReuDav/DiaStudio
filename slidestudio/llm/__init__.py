"""LLM-réteg."""

from .generator import (
    DeckGenerator,
    GenerationRequest,
    SlideAssistant,
    SlideEditError,
    SlideEditRequest,
    build_prompt,
    build_slide_prompt,
    generate_deck,
)
from .json_repair import JSONRepairError, loads_lenient
from .ollama_client import OllamaClient, OllamaError
from .parser import DeckParseError, ensure_slide_count, parse_deck

__all__ = [
    "DeckGenerator",
    "GenerationRequest",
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
