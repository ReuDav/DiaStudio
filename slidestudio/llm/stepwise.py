"""Lépésenkénti generálás: előbb a vázlat, majd a jóváhagyott vázlatból diánként.

Minden választ JSON-séma kényszerít ki (az Ollama `format` mezője), így nem kell
szabad szövegből kihámozni a diát. Egy kérés egyetlen dia: rövidebb a várakozás, és
egy hiba csak azt az egy diát érinti.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..models import PLANNED, Deck, Layout, Slide, clean_bullets, normalize_layout
from ..models.deck import normalize_purpose
from .generator import _PURPOSE_GUIDE
from .json_repair import JSONRepairError, loads_lenient
from .limits import context_size, timeout_seconds
from .ollama_client import OllamaBadAnswerError, OllamaClient, OllamaTruncatedError

MAX_SLIDE_BULLETS = 5
DEFAULT_TITLES = frozenset({"", "Új dia", "Cím nélküli dia"})
_QUESTION_WORDS = re.compile(r"kérdés|ellenőrz|kvíz|teszteld|tudáspróba", re.IGNORECASE)
_TOKENS_OUTLINE_BASE, _TOKENS_OUTLINE_ROW = 300, 110
_TOKENS_SLIDE = 1100
# A nyitó, az ellenőrző és a záró dia külön mező a sémában: így a kisebb modellek sem
# hagyhatják ki, és nem kell miatta az egész vázlatot újrakérni.
_OPENING, _MIDDLE, _CHECK, _CLOSING = "opening", "slides", "check", "closing"
_MIDDLE_LAYOUTS = tuple(
    layout for layout in Layout if layout not in (Layout.TITLE, Layout.CLOSING)
)

SYSTEM = (
    "Tapasztalt magyar tanár vagy, aki jól tanítható diasorokat készít. Csak olyan "
    "tényt, évszámot, nevet és idézetet írsz le, amelyben biztos vagy; ha bizonytalan "
    "vagy, általánosabban fogalmazol. Helyes, természetes nyelven írsz, és csak a kért "
    "JSON-t adod vissza."
)

_LAYOUT_GUIDE: dict[Layout, str] = {
    Layout.TITLE: (
        'A nyitó dia: a "bullets" maradjon üres, a "notes" pedig adjon 2-3 mondatos '
        "ráhangoló bevezetést a tanárnak."
    ),
    Layout.SECTION: (
        'Fejezetnyitó dia: a "bullets" egyetlen rövid mondat arról, mi következik.'
    ),
    Layout.CONTENT: "3-5 vázlatpont.",
    Layout.TWO_COLUMN: (
        "Két hasáb: 4 vázlatpont, az első kettő az egyik, a második kettő a másik "
        "szempontról vagy oldalról (összehasonlítás)."
    ),
    Layout.IMAGE_LEFT: "Képes dia: 2-4 vázlatpont, amelyet a kép szemléltet.",
    Layout.IMAGE_RIGHT: "Képes dia: 2-4 vázlatpont, amelyet a kép szemléltet.",
    Layout.QUOTE: (
        'Kiemelt gondolat: a "bullets" egyetlen elem. Csak akkor legyen szó szerinti '
        "idézet a szerző nevével, ha biztosan pontosan ismered; különben a téma "
        "legfontosabb mondatát írd le a saját szavaiddal, szerző nélkül."
    ),
    Layout.CLOSING: (
        "Záró összefoglalás: 3-4 vázlatpont, amely a diasor legfontosabb, már "
        "elhangzott gondolatait foglalja össze. Új ismeret ne legyen benne."
    ),
}
_QUESTION_GUIDE = (
    'Ellenőrző kérdések: a "bullets" 3-4 rövid kérdés a korábbi diák anyagából, '
    'kérdőjellel; a "notes" sorban a helyes válaszok. Válasz ne legyen a dián.'
)


@dataclass
class SlideDraft:
    """Az AI válasza egyetlen diához, a meglévő dia többi mezője nélkül."""

    title: str = ""
    layout: Layout | None = None
    bullets: list[str] = field(default_factory=list)
    notes: str = ""
    image_query: str = ""


def outline_schema(count: int) -> dict[str, Any]:
    text = {"type": "string"}
    plain = {
        "type": "object",
        "properties": {"title": text, "focus": text},
        "required": ["title", "focus"],
    }
    typed = {
        "type": "object",
        "properties": {
            "title": text,
            "focus": text,
            "type": {"type": "string", "enum": [str(item) for item in _MIDDLE_LAYOUTS]},
        },
        "required": ["title", "focus", "type"],
    }
    check = {_CHECK: plain} if count >= 5 else {}
    middle = count - 2 - len(check)
    properties = {
        _OPENING: plain,
        _MIDDLE: {
            "type": "array",
            "minItems": middle,
            "maxItems": middle,
            "items": typed,
        },
        **check,
        _CLOSING: plain,
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
    }


def slide_schema(layout: Layout | None) -> dict[str, Any]:
    """A dia sémája; `None` típusnál a modell választ elrendezést."""
    low, high = {
        Layout.TITLE: (0, 0),
        Layout.SECTION: (1, 1),
        Layout.QUOTE: (1, 1),
        Layout.TWO_COLUMN: (4, 4),
    }.get(layout, (2, MAX_SLIDE_BULLETS))
    types = (
        [str(layout)]
        if layout
        else [str(Layout.CONTENT), str(Layout.IMAGE_RIGHT), str(Layout.TWO_COLUMN)]
    )
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "type": {"type": "string", "enum": types},
            "bullets": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": low,
                "maxItems": high,
            },
            "notes": {"type": "string"},
            "image_keyword": {"type": "string"},
        },
        "required": ["title", "type", "bullets", "notes", "image_keyword"],
    }


BULLETS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "bullets": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": MAX_SLIDE_BULLETS,
        }
    },
    "required": ["bullets"],
}


def is_question_slide(slide: Slide) -> bool:
    return slide.layout not in (Layout.TITLE, Layout.CLOSING) and bool(
        _QUESTION_WORDS.search(f"{slide.title} {slide.focus}")
    )


def _language(language: str) -> str:
    return "magyar" if (language or "hu").startswith("hu") else "angol"


def _lesson(deck: Deck, language: str) -> str:
    brief = (
        f"\nA tanár jegyzete, ezt vedd alapul:\n{deck.brief.strip()}\n"
        if deck.brief.strip()
        else ""
    )
    return (
        f"Téma: {deck.title}\n"
        f"Kinek szól: {deck.audience.strip() or 'általános közönség'}\n"
        f"Az óra célja: {_PURPOSE_GUIDE[normalize_purpose(deck.purpose)]}\n"
        f"Az óra hossza: {deck.lesson_minutes} perc\n"
        f"Nyelv: {_language(language)}\n{brief}"
    )


def build_outline_prompt(deck: Deck, count: int, language: str = "hu") -> str:
    check = (
        f'- "{_CHECK}": ellenőrző kérdések a tanultakról, az összefoglalás előtt.\n'
        if count >= 5
        else ""
    )
    middle = count - 2 - (1 if check else 0)
    return f"""{_lesson(deck, language)}
Feladat: tervezd meg egy {count} diás diasor vázlatát. A diák szövege még nem kell.

- "{_OPENING}": a nyitó dia.
- "{_MIDDLE}": {middle} tartalmi dia, amelyek egymásra épülnek, az alapoktól az
  összetettebb felé. Mindegyik a téma más részéről szóljon.
{check}- "{_CLOSING}": záró összefoglalás.

Minden diánál:
- "title": rövid, konkrét cím, legfeljebb 7 szó, helyes magyar kifejezéssel. Ne legyen
  sablon, mint „Bevezetés” vagy „Fontos tudnivalók”.
- "focus": 5-10 szó arról, pontosan mi szerepeljen a dián, például „a gyökér, a szár és
  a levél feladata”. Minden diánál más legyen.
- "type": "content" vázlatpontok; "two_column" két dolog összehasonlítása; "image_left"
  vagy "image_right", ha a dolog jól lefényképezhető; "section" fejezetnyitó, csak 12
  diánál hosszabb diasorban; "quote" egyetlen kiemelt gondolat."""


def _context(deck: Deck, index: int, language: str) -> str:
    """A kérés közös eleje.

    A kész diák a sorrendjükben, egymás után állnak benne, így a következő dia kérése
    ugyanígy kezdődik, és az Ollamának csak a folytatást kell feldolgoznia.
    """
    outline = "\n".join(
        f"{position}. {slide.title}" + (f" ({slide.focus})" if slide.focus else "")
        for position, slide in enumerate(deck.slides, start=1)
    )
    ready = "\n".join(
        f"{position}. {slide.title}: " + "; ".join(slide.bullets)
        for position, slide in enumerate(deck.slides[:index], start=1)
        if slide.bullets
    )
    return (
        f"{_lesson(deck, language)}\n"
        "Szabályok a diák szövegéhez:\n"
        "- Egy vázlatpont legfeljebb 12 szó, és önmagában is érthető, konkrét állítás.\n"
        "- A magyarázat, a példa és a részlet az előadói jegyzetbe kerüljön.\n"
        "- Ne ismételd el, ami egy másik dián már szerepel.\n"
        "- A szókincs és a példák a megadott közönség szintjéhez illjenek.\n"
        f"- A szöveg {_language(language)} nyelvű.\n\n"
        f"A diasor vázlata:\n{outline}\n\n"
        f"Az eddig elkészült diák tartalma:\n{ready or '(még nincs)'}\n"
    )


def _next_slide(deck: Deck, index: int) -> str:
    following = deck.slide(index + 1)
    if following is None or not following.bullets:
        return ""
    return (
        f"\nA rákövetkező dia már kész: {following.title}: "
        + "; ".join(following.bullets)
    )


def build_slide_prompt(deck: Deck, index: int, language: str = "hu") -> str:
    slide = deck.slides[index]
    if slide.title.strip() in DEFAULT_TITLES:
        task = (
            "Ez új, beszúrt dia: adj neki rövid, konkrét címet, és válassz hozzá "
            "típust úgy, hogy illeszkedjen az előtte és utána álló diához."
        )
        guide = "2-5 vázlatpont."
    else:
        task = f"A dia címe: {slide.title}"
        guide = _QUESTION_GUIDE if is_question_slide(slide) else _LAYOUT_GUIDE[slide.layout]
    focus = f"\nErről szóljon: {slide.focus}" if slide.focus else ""
    return f"""{_context(deck, index, language)}
Feladat: írd meg a(z) {index + 1}. diát.
{task}{focus}{_next_slide(deck, index)}
{guide}
A "notes" 3-5 mondat, amit a tanár elmondhat. Az "image_keyword" 2-4 szavas ANGOL
kifejezés egy jól lefényképezhető dologra, amely a dia témájához illik."""


def build_bullets_prompt(deck: Deck, index: int, language: str = "hu") -> str:
    slide = deck.slides[index]
    current = "; ".join(slide.bullets) or "(még nincs)"
    guide = _QUESTION_GUIDE if is_question_slide(slide) else _LAYOUT_GUIDE[slide.layout]
    focus = f"\nErről szól: {slide.focus}" if slide.focus else ""
    return f"""{_context(deck, index, language)}
Feladat: írd újra a(z) {index + 1}. dia vázlatpontjait, más megfogalmazással és
szempontból. A cím és a jegyzet nem változik.
A dia címe: {slide.title}{focus}{_next_slide(deck, index)}
A mostani vázlatpontok: {current}
Az előadói jegyzet, ehhez illeszkedjenek: {slide.notes or '(nincs)'}
{guide}"""


class StepwiseGenerator:
    def __init__(self, client: OllamaClient, language: str = "hu") -> None:
        self.client = client
        self.language = language

    def outline(self, deck: Deck, count: int, **stream: Any) -> list[Slide]:
        """Új vázlat a diasor témájából; tartalom nélküli, tervezett diák."""
        count = max(3, int(count))
        # A séma pontosan ennyi diát kér; ha mégis kevesebb jön, még egyszer próbáljuk.
        for attempt in range(2):
            data = self._ask(
                build_outline_prompt(deck, count, self.language),
                outline_schema(count),
                _TOKENS_OUTLINE_BASE + _TOKENS_OUTLINE_ROW * count,
                timeout_seconds(max(1, count // 3)),
                0.5 if attempt == 0 else 0.3,
                **stream,
            )
            slides = _outline_slides(data)
            if len(slides) == count:
                return slides
        raise OllamaBadAnswerError(
            f"Az AI nem adott teljes, {count} diás vázlatot. Próbáld újra, "
            "vagy kérj kevesebb diát."
        )

    def slide(self, deck: Deck, index: int, **stream: Any) -> SlideDraft:
        """Egyetlen dia tartalma a jóváhagyott vázlat alapján."""
        slide = deck.slides[index]
        fresh = slide.title.strip() in DEFAULT_TITLES
        layout = None if fresh else slide.layout
        data = self._ask(
            build_slide_prompt(deck, index, self.language),
            slide_schema(layout),
            _TOKENS_SLIDE,
            timeout_seconds(1),
            0.4,
            **stream,
        )
        draft = SlideDraft(
            title=Slide(title=str(data.get("title") or "")).title,
            layout=layout or normalize_layout(data.get("type")),
            bullets=clean_bullets(data.get("bullets"))[:MAX_SLIDE_BULLETS],
            notes=str(data.get("notes") or "").strip(),
            image_query=Slide(image_query=data.get("image_keyword")).image_query,
        )
        if draft.layout is Layout.TITLE:
            draft.bullets = []
        elif not draft.bullets:
            raise OllamaBadAnswerError("Az AI nem írt vázlatpontokat. Próbáld újra.")
        return draft

    def bullets(self, deck: Deck, index: int, **stream: Any) -> list[str]:
        """Csak a vázlatpontok újra; a cím és a jegyzet marad."""
        data = self._ask(
            build_bullets_prompt(deck, index, self.language),
            BULLETS_SCHEMA,
            _TOKENS_SLIDE // 2,
            timeout_seconds(1),
            0.6,
            **stream,
        )
        bullets = clean_bullets(data.get("bullets"))[:MAX_SLIDE_BULLETS]
        if not bullets:
            raise OllamaBadAnswerError("Az AI nem írt vázlatpontokat. Próbáld újra.")
        return bullets

    def _ask(
        self,
        prompt: str,
        schema: dict[str, Any],
        tokens: int,
        timeout: int,
        temperature: float,
        *,
        on_text: Callable[[str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Egy sémázott kérés; rossz vagy csonka válasznál egyszer újrapróbálja."""
        for attempt in range(2):
            try:
                raw = self.client.generate(
                    prompt,
                    system=SYSTEM,
                    temperature=temperature if attempt == 0 else 0.2,
                    num_predict=tokens,
                    num_ctx=_context_size(prompt, tokens),
                    timeout=timeout,
                    schema=schema,
                    on_text=on_text or (lambda _text: None),
                    should_stop=should_stop,
                )
                data = loads_lenient(raw)
            except OllamaTruncatedError:
                tokens = int(tokens * 1.5)
            except (OllamaBadAnswerError, JSONRepairError):
                pass
            else:
                if isinstance(data, dict):
                    return data
        raise OllamaBadAnswerError(
            "Az AI válasza kétszer is hibás vagy félbeszakadt volt. Próbáld újra."
        )


def _context_size(prompt: str, tokens: int) -> int:
    """Duplázódó lépések: eltérő méretnél az Ollama percekig újratöltené a modellt."""
    needed, size = context_size(SYSTEM + prompt, tokens), 4096
    while size < needed:
        size *= 2
    return size


def _outline_slides(data: dict[str, Any]) -> list[Slide]:
    middle = data.get(_MIDDLE)
    rows = [
        (data.get(_OPENING), Layout.TITLE),
        *((row, None) for row in (middle if isinstance(middle, list) else [])),
        *([(data[_CHECK], Layout.CONTENT)] if _CHECK in data else []),
        (data.get(_CLOSING), Layout.CLOSING),
    ]
    slides: list[Slide] = []
    for row, layout in rows:
        if not isinstance(row, dict) or not str(row.get("title") or "").strip():
            continue
        slide = Slide(
            title=row["title"],
            focus=row.get("focus"),
            layout=layout or row.get("type"),
            state=PLANNED,
        )
        # A kérdésdiát a leírásáról ismerjük fel, akkor is, ha a tanár átírja a címét.
        if row is data.get(_CHECK) and not is_question_slide(slide):
            slide.focus = f"Ellenőrző kérdések: {slide.focus}"
        slides.append(slide)
    return slides


def readable_tail(raw: str, length: int = 70) -> str:
    """A készülő JSON utolsó szövegdarabja, hogy látszódjon az előrehaladás."""
    parts = re.findall(r'"((?:[^"\\]|\\.)*)', raw)
    for part in reversed(parts):
        text = part.replace("\\n", " ").replace("\\", "").strip()
        if len(text) > 12:
            return f"…{text[-length:]}" if len(text) > length else text
    return ""


__all__ = [
    "BULLETS_SCHEMA",
    "DEFAULT_TITLES",
    "SlideDraft",
    "StepwiseGenerator",
    "build_bullets_prompt",
    "build_outline_prompt",
    "build_slide_prompt",
    "is_question_slide",
    "outline_schema",
    "readable_tail",
    "slide_schema",
]
