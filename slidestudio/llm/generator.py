"""Diasor-generálás Ollamával: prompt, újrapróbálás, diaszám-korrekció."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..models import Deck, Layout, Slide
from ..models.deck import normalize_purpose
from .json_repair import JSONRepairError, loads_lenient
from .ollama_client import OllamaClient, OllamaError
from .parser import DeckParseError, ensure_slide_count, parse_deck

SYSTEM_PROMPT = (
    "Te egy tapasztalt oktatási előadás-tervező vagy, aki tömör, jól olvasható "
    "diákat készít. Csak érvényes JSON-t adsz vissza, magyarázat és markdown nélkül. "
    "A diák szövege tömör: diánként legfeljebb 4 rövid vázlatpont."
)

_SCHEMA = """{
  "title": "a diasor címe",
  "subtitle": "egy rövid alcím",
  "slides": [
    {
      "title": "dia címe",
      "bullets": ["rövid vázlatpont", "legfeljebb 4 pont"],
      "notes": "előadói jegyzet 1-2 mondatban",
      "layout": "title | section | content | image_left | image_right | quote | closing",
      "image_query": "2-4 szavas angol képkereső kifejezés"
    }
  ]
}"""


_PURPOSE_GUIDE: dict[str, str] = {
    "bemutato": (
        "új ismeretek bemutatása – minden fogalmat definiálj, használj "
        "hétköznapi példát, a jegyzet magyarázza el a lényeget"
    ),
    "gyakorlas": (
        "gyakorlás – a vázlatpontok konkrét feladatokra, kérdésekre és "
        "megoldandó helyzetekre épüljenek, a jegyzet adjon megoldási támpontot"
    ),
    "ismetles": (
        "ismétlés és összefoglalás – a kulcsfogalmakat röviden idézd fel, "
        "használj összehasonlítást, a jegyzet a legfontosabb tényeket emelje ki"
    ),
}


@dataclass
class GenerationRequest:
    topic: str
    outline: str = ""
    slide_count: int = 8
    language: str = "hu"
    audience: str = ""
    lesson_minutes: int = 45
    purpose: str = "bemutato"


def build_prompt(request: GenerationRequest) -> str:
    outline = request.outline.strip()
    outline_block = f"\nVázlat / forrásjegyzet:\n{outline}\n" if outline else ""
    language = "magyar" if request.language.startswith("hu") else request.language
    audience = request.audience.strip() or "általános közönség"
    count = max(1, int(request.slide_count or 1))
    minutes = max(1, int(request.lesson_minutes or 45))
    per_slide = max(1, round(minutes / count))
    purpose = _PURPOSE_GUIDE[normalize_purpose(request.purpose)]
    return f"""Készíts diasort a következő témában: {request.topic.strip()}
{outline_block}
Tanóra-kontextus:
- Célközönség: {audience}
- Rendelkezésre álló idő: {minutes} perc {count} diára (kb. {per_slide} perc diánként)
- Az óra célja: {purpose}

Követelmények:
- Pontosan {count} dia legyen a "slides" tömbben.
- Az első dia elrendezése "title" (cím + alcím), az utolsó "closing".
- Használj változatos elrendezéseket: "content", "section", "image_left", "image_right", "quote".
- Diánként legfeljebb 4 vázlatpont, pontonként legfeljebb 12 szó. Ne írj falnyi szöveget.
- A "notes" mező 1-2 mondatos előadói jegyzet, ami segít az adott dia elmagyarázásában.
- A nyelvezet és a példák szintje igazodjon a célközönséghez.
- Az "image_query" mindig 2-4 szavas ANGOL kifejezés (pl. "classroom students learning").
- A diák szövege {language} nyelvű legyen.
- Csak érvényes JSON objektumot adj vissza, semmilyen más szöveget.

Pontos séma:
{_SCHEMA}"""


class DeckGenerator:
    def __init__(self, client: OllamaClient) -> None:
        self.client = client

    def generate(self, request: GenerationRequest) -> Deck:
        prompt = build_prompt(request)
        first_error: Exception | None = None

        for attempt in range(2):
            try:
                raw = self.client.generate(
                    prompt if attempt == 0 else _repair_prompt(prompt, first_error),
                    system=SYSTEM_PROMPT,
                    temperature=0.45 if attempt == 0 else 0.2,
                )
                deck = parse_deck(raw)
            except (OllamaError, DeckParseError) as exc:
                first_error = exc
                continue

            return finalize_deck(deck, request)

        raise OllamaError(
            "Az LLM válasza nem dolgozható fel diává. "
            f"Részlet: {first_error}. Próbáld újra, vagy adj egyszerűbb vázlatot."
        )


def finalize_deck(deck: Deck, request: GenerationRequest) -> Deck:
    """A kész válaszból lett diasor a kéréshez igazítása (diaszám, címdia, kontextus)."""
    if not deck.title or deck.title == "Névtelen diasor":
        deck.title = request.topic.strip() or deck.title
    outline_lines = _outline_lines(request.outline)
    deck = ensure_slide_count(deck, request.slide_count, outline_lines)
    _ensure_title_slide(deck, request)
    deck.audience = request.audience.strip()
    deck.lesson_minutes = max(1, int(request.lesson_minutes or 45))
    deck.purpose = normalize_purpose(request.purpose)
    return deck


def _repair_prompt(original: str, error: Exception | None) -> str:
    detail = str(error)[:300] if error else "ismeretlen hiba"
    return (
        f"{original}\n\nAz előző válasz hibás volt ({detail}). "
        "Most kizárólag a sémának megfelelő, érvényes JSON-t adj vissza, "
        "markdown keret és kommentár nélkül."
    )


def _outline_lines(outline: str) -> list[str]:
    lines = []
    for raw in re.split(r"[\r\n]+", outline or ""):
        text = re.sub(r"^\s*(?:[-–—•*·]|\d+[.)])\s*", "", raw).strip()
        if len(text) >= 3:
            lines.append(text[:120])
    return lines


def _ensure_title_slide(deck: Deck, request: GenerationRequest) -> None:
    if not deck.slides:
        deck.slides = [Slide(title=deck.title or request.topic or "Diasor", layout=Layout.TITLE)]
        return
    first = deck.slides[0]
    if first.layout is not Layout.TITLE:
        first.layout = Layout.TITLE
    if not first.bullets and not first.title.strip():
        first.title = deck.title


# ---------- célzott, diaszintű AI-műveletek ----------

SLIDE_SYSTEM_PROMPT = (
    "Te egy tapasztalt előadás-szerkesztő vagy. A kapott diát a kért művelet "
    "szerint dolgozod át, megtartva a témát és a tényeket. Csak érvényes JSON-t "
    "adsz vissza, magyarázat nélkül."
)

SLIDE_ACTIONS: dict[str, str] = {
    "regenerate": "Írd újra a diát ugyanabban a témában, friss, pontos megfogalmazással.",
    "shorten": "Tömörítsd a diát: legfeljebb 3 rövid vázlatpont, pontonként max. 8 szó.",
    "expand": "Bővítsd a diát: 3–5 pontosabb vázlatpont, pontonként max. 14 szó.",
    "rephrase": "Fogalmazd át a diát jelentésváltozás nélkül, választékosabban.",
    "notes": "Csak az előadói jegyzetet írd meg 2–3 mondatban; a cím és a pontok maradjanak.",
    "questions": (
        "Írj 2 rövid ellenőrző kérdést a dia vázlatpontjaihoz, amelyek a megértést "
        "ellenőrzik, és mindegyikhez 1–2 mondatos mintaválaszt a tanárnak. "
        "A válasz ne szerepeljen a kérdésben."
    ),
}

_SLIDE_SCHEMA = """{
  "title": "a dia címe",
  "bullets": ["rövid vázlatpont"],
  "notes": "előadói jegyzet",
  "questions": ["ellenőrző kérdés"],
  "answers": ["a kérdéshez tartozó mintaválasz, ugyanabban a sorrendben"],
  "image_query": "2-4 szavas angol képkereső kifejezés"
}"""


class SlideEditError(ValueError):
    """A diaszintű AI-válasz nem dolgozható fel."""


@dataclass
class SlideEditRequest:
    action: str = "rephrase"
    slide: dict[str, Any] = field(default_factory=dict)
    deck_title: str = ""
    index: int = 0
    total: int = 1
    language: str = "hu"


def build_slide_prompt(request: SlideEditRequest) -> str:
    instruction = SLIDE_ACTIONS.get(request.action, SLIDE_ACTIONS["rephrase"])
    language = "magyar" if request.language.startswith("hu") else request.language
    slide = request.slide or {}
    bullets = slide.get("bullets") or []
    bullet_lines = "\n".join(f"- {bullet}" for bullet in bullets) or "(nincs vázlatpont)"
    return f"""Diasor: {request.deck_title or '(névtelen)'}
Dia: {request.index + 1} / {request.total}

Jelenlegi dia:
Cím: {slide.get('title', '')}
Vázlatpontok:
{bullet_lines}
Előadói jegyzet: {slide.get('notes', '') or '(nincs)'}

Feladat: {instruction}

Követelmények:
- A dián legfeljebb 5 rövid vázlatpont legyen, pontonként legfeljebb 14 szó.
- A szöveg {language} nyelvű legyen.
- Az "image_query" maradjon 2–4 szavas ANGOL kifejezés.
- Csak érvényes JSON objektumot adj vissza, semmilyen más szöveget.

Pontos séma:
{_SLIDE_SCHEMA}"""


class SlideAssistant:
    """Egyetlen dia átdolgozása Ollamával (nem generál teljes diasort)."""

    def __init__(self, client: OllamaClient) -> None:
        self.client = client

    def edit(self, request: SlideEditRequest) -> Slide:
        if request.action not in SLIDE_ACTIONS:
            raise SlideEditError(f"Ismeretlen művelet: {request.action}")
        try:
            raw = self.client.generate(
                build_slide_prompt(request),
                system=SLIDE_SYSTEM_PROMPT,
                temperature=0.35,
                num_predict=700,
            )
        except OllamaError:
            raise

        try:
            payload = loads_lenient(raw)
        except JSONRepairError as exc:
            raise SlideEditError(
                "Az LLM válasza nem dolgozható fel. Próbáld újra rövidebb diával."
            ) from exc

        if isinstance(payload, dict) and isinstance(payload.get("slide"), dict):
            payload = payload["slide"]
        if not isinstance(payload, dict):
            raise SlideEditError("Az LLM nem diát adott vissza. Próbáld újra.")

        base = dict(request.slide or {})
        merged = {
            **base,
            "title": payload.get("title") or base.get("title"),
            "bullets": payload.get("bullets") or base.get("bullets"),
            "notes": payload.get("notes") or base.get("notes"),
            "questions": payload.get("questions") or base.get("questions"),
            "answers": payload.get("answers") or base.get("answers"),
            "image_query": payload.get("image_query") or base.get("image_query"),
        }
        if request.action == "notes":
            merged["title"] = base.get("title")
            merged["bullets"] = base.get("bullets")
            merged["questions"] = base.get("questions")
            merged["answers"] = base.get("answers")
        if request.action == "questions":
            merged["title"] = base.get("title")
            merged["bullets"] = base.get("bullets")
            merged["notes"] = base.get("notes")

        try:
            slide = Slide.model_validate(merged)
        except Exception as exc:  # pydantic ValidationError
            raise SlideEditError(f"Az LLM válasza hibás sémájú: {exc}") from exc

        if request.action == "notes" and not slide.notes.strip():
            raise SlideEditError("Az LLM nem adott használható jegyzetet. Próbáld újra.")
        if request.action == "questions" and not slide.questions:
            raise SlideEditError("Az LLM nem adott ellenőrző kérdéseket. Próbáld újra.")
        if request.action == "questions" and len(slide.answers) < len(slide.questions):
            raise SlideEditError(
                "Az LLM nem adott minden kérdéshez választ. Próbáld újra."
            )
        if request.action not in ("notes", "questions") and not slide.bullets:
            raise SlideEditError("Az LLM nem adott vázlatpontokat. Próbáld újra.")
        return slide


def generate_deck(request: GenerationRequest, client: OllamaClient) -> Deck:
    return DeckGenerator(client).generate(request)


__all__ = [
    "DeckGenerator",
    "GenerationRequest",
    "SLIDE_ACTIONS",
    "SLIDE_SYSTEM_PROMPT",
    "SYSTEM_PROMPT",
    "SlideAssistant",
    "SlideEditError",
    "SlideEditRequest",
    "build_prompt",
    "build_slide_prompt",
    "finalize_deck",
    "generate_deck",
]
