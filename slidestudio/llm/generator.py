"""Diasor-generálás Ollamával: prompt, újrapróbálás, diaszám-korrekció."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models import Deck, Layout, Slide
from ..models.deck import normalize_purpose
from .json_repair import JSONRepairError, is_truncated, loads_lenient
from .limits import context_size, timeout_seconds, token_budget
from .ollama_client import (
    OllamaBadAnswerError,
    OllamaClient,
    OllamaError,
    OllamaTruncatedError,
)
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


class IncompleteDeckError(OllamaBadAnswerError):
    """Kevesebb dia készült el a kértnél; a kész rész a `partial` mezőben van."""

    def __init__(self, requested: int, partial: Deck | None = None) -> None:
        self.requested = requested
        self.partial = partial
        ready = len(partial.slides) if partial else 0
        super().__init__(
            f"A válasz félbeszakadt vagy hiányos: a kért {requested} diából {ready} "
            "készült el. Próbáld újra, vagy kérj kevesebb diát."
        )


class DeckGenerator:
    def __init__(self, client: OllamaClient) -> None:
        self.client = client

    def generate(self, request: GenerationRequest) -> Deck:
        prompt = build_prompt(request)
        count = max(1, int(request.slide_count or 1))
        budget = token_budget(count)
        first_error: Exception | None = None
        partial: Deck | None = None

        # Csak a rossz válasz indít újrapróbálást. Kapcsolódási hibánál, hiányzó
        # modellnél vagy időtúllépésnél a második kör csak a várakozást duplázná.
        for attempt in range(2):
            text = prompt if attempt == 0 else _repair_prompt(prompt, first_error)
            truncated = False
            try:
                try:
                    raw = self.client.generate(
                        text,
                        system=SYSTEM_PROMPT,
                        temperature=0.45 if attempt == 0 else 0.2,
                        num_predict=budget,
                        num_ctx=context_size(SYSTEM_PROMPT + text, budget),
                        timeout=timeout_seconds(count),
                    )
                    truncated = is_truncated(raw)
                except OllamaTruncatedError as exc:
                    raw, truncated = exc.text, True
                deck = parse_deck(raw)
            except (OllamaBadAnswerError, DeckParseError) as exc:
                first_error = (
                    IncompleteDeckError(count, partial) if truncated else exc
                )
                continue
            except OllamaError:
                if partial is None:
                    raise
                break  # a már kész diák ne vesszenek el egy kapcsolati hiba miatt

            if truncated:
                # Az utolsó dia közepén szakadt meg: a fél dia nem számít késznek.
                deck.slides = deck.slides[:-1]
                budget = int(budget * 1.5)
            # Ha a modell túlírt, a kért diák csonka vég mellett is készen vannak.
            if len(deck.slides) >= count:
                return finalize_deck(deck, request)
            if deck.slides and len(deck.slides) > (len(partial.slides) if partial else 0):
                partial = finalize_deck(deck, request)
            first_error = IncompleteDeckError(count, partial)

        if partial is not None or isinstance(first_error, IncompleteDeckError):
            raise IncompleteDeckError(count, partial)
        raise OllamaError(
            "Az AI válasza nem dolgozható fel diává. "
            "Próbáld újra, vagy adj egyszerűbb vázlatot."
        )


def finalize_deck(deck: Deck, request: GenerationRequest) -> Deck:
    """A kész válaszból lett diasor a kéréshez igazítása (diaszám, címdia, kontextus)."""
    if not deck.title or deck.title == "Névtelen diasor":
        deck.title = request.topic.strip() or deck.title
    deck = ensure_slide_count(deck, request.slide_count)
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


_SLIDE_TRUNCATED = (
    "A válasz félbeszakadt, ezért a diát nem módosítottam. Próbáld újra."
)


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
        prompt = build_slide_prompt(request)
        budget = token_budget(1)
        try:
            raw = self.client.generate(
                prompt,
                system=SLIDE_SYSTEM_PROMPT,
                temperature=0.35,
                num_predict=budget,
                num_ctx=context_size(SLIDE_SYSTEM_PROMPT + prompt, budget),
                timeout=timeout_seconds(1),
            )
        except OllamaTruncatedError as exc:
            raise SlideEditError(_SLIDE_TRUNCATED) from exc
        if is_truncated(raw):
            raise SlideEditError(_SLIDE_TRUNCATED)

        try:
            payload = loads_lenient(raw)
        except JSONRepairError as exc:
            raise SlideEditError(
                "Az AI válasza nem dolgozható fel. Próbáld újra rövidebb diával."
            ) from exc

        if isinstance(payload, dict) and isinstance(payload.get("slide"), dict):
            payload = payload["slide"]
        if not isinstance(payload, dict):
            raise SlideEditError("Az AI nem diát adott vissza. Próbáld újra.")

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
            raise SlideEditError("Az AI válasza hibás volt, ezért a diát nem módosítottam. Próbáld újra.") from exc

        if request.action == "notes" and not slide.notes.strip():
            raise SlideEditError("Az AI nem adott használható jegyzetet. Próbáld újra.")
        if request.action == "questions" and not slide.questions:
            raise SlideEditError("Az AI nem adott ellenőrző kérdéseket. Próbáld újra.")
        if request.action == "questions" and len(slide.answers) < len(slide.questions):
            raise SlideEditError(
                "Az AI nem adott minden kérdéshez választ. Próbáld újra."
            )
        if request.action not in ("notes", "questions") and not slide.bullets:
            raise SlideEditError("Az AI nem adott vázlatpontokat. Próbáld újra.")
        return slide


def generate_deck(request: GenerationRequest, client: OllamaClient) -> Deck:
    return DeckGenerator(client).generate(request)


__all__ = [
    "DeckGenerator",
    "GenerationRequest",
    "IncompleteDeckError",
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
