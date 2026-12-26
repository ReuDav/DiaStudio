"""DiaStudio – letisztult, oktatói diasor-készítő.

Modulok:
    models/     Pydantic adatmodellek (Deck, Slide)
    llm/        Ollama kliens, JSON-javító parser, diasor-generátor
    templates/  minimál témák (színek, tipográfia)
    images/     Openverse/Wikimedia/Pexels keresés, Pillow optimalizálás, placeholder
    exporters/  PPTX, HTML, PDF exportálók
    ui/         PySide6 felület
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
