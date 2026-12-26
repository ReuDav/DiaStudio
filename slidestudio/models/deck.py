"""Pydantic modellek a diasorhoz, megengedő normalizálással.

A modellek akkor sem dobják el a teljes diasort, ha az LLM kicsit
pontatlan sémát ad: ismert kulcs-aliasokat leképezünk, a felesleget
eldobjuk, a hiányzó mezőket alapértékkel töltjük.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from enum import StrEnum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

PLANNED, FAILED = "planned", "failed"
MAX_BULLETS = 6
MAX_BULLET_CHARS = 240
MAX_TITLE_CHARS = 120
MAX_QUESTIONS = 4
# Szöveges jelölésnél ezek a "nincs bejelölve" értékek.
_FALSE_WORDS = frozenset({"0", "false", "no", "nem"})

PURPOSES: tuple[str, ...] = ("bemutato", "gyakorlas", "ismetles")

_PURPOSE_ALIASES: dict[str, str] = {
    "bemutato": "bemutato",
    "bemutatas": "bemutato",
    "uj_anyag": "bemutato",
    "presentation": "bemutato",
    "introduce": "bemutato",
    "gyakorlas": "gyakorlas",
    "gyakorlat": "gyakorlas",
    "practice": "gyakorlas",
    "exercises": "gyakorlas",
    "ismetles": "ismetles",
    "ismetlo": "ismetles",
    "osszefoglalo": "ismetles",
    "review": "ismetles",
    "summary": "ismetles",
}


class Layout(StrEnum):
    TITLE = "title"
    SECTION = "section"
    CONTENT = "content"
    TWO_COLUMN = "two_column"
    IMAGE_LEFT = "image_left"
    IMAGE_RIGHT = "image_right"
    QUOTE = "quote"
    CLOSING = "closing"


class ImageFit(StrEnum):
    COVER = "cover"
    CONTAIN = "contain"


_LAYOUT_ALIASES: dict[str, Layout] = {
    "title": Layout.TITLE,
    "cover": Layout.TITLE,
    "intro": Layout.TITLE,
    "nyito": Layout.TITLE,
    "nyito_dia": Layout.TITLE,
    "borito": Layout.TITLE,
    "section": Layout.SECTION,
    "chapter": Layout.SECTION,
    "fejezet": Layout.SECTION,
    "divider": Layout.SECTION,
    "content": Layout.CONTENT,
    "bullets": Layout.CONTENT,
    "text": Layout.CONTENT,
    "tartalom": Layout.CONTENT,
    "felsorolas": Layout.CONTENT,
    "two_column": Layout.TWO_COLUMN,
    "twocolumn": Layout.TWO_COLUMN,
    "two_columns": Layout.TWO_COLUMN,
    "columns": Layout.TWO_COLUMN,
    "ket_hasab": Layout.TWO_COLUMN,
    "ket_oszlop": Layout.TWO_COLUMN,
    "hasabok": Layout.TWO_COLUMN,
    "image": Layout.IMAGE_RIGHT,
    "image_left": Layout.IMAGE_LEFT,
    "kep_bal": Layout.IMAGE_LEFT,
    "kep_balra": Layout.IMAGE_LEFT,
    "bal_oldali_kep": Layout.IMAGE_LEFT,
    "image_right": Layout.IMAGE_RIGHT,
    "kep_jobb": Layout.IMAGE_RIGHT,
    "kep_jobbra": Layout.IMAGE_RIGHT,
    "jobb_oldali_kep": Layout.IMAGE_RIGHT,
    "quote": Layout.QUOTE,
    "quotation": Layout.QUOTE,
    "idezet": Layout.QUOTE,
    "closing": Layout.CLOSING,
    "end": Layout.CLOSING,
    "outro": Layout.CLOSING,
    "koszonjuk": Layout.CLOSING,
    "zaras": Layout.CLOSING,
}

_LAYOUT_WORDS = re.compile(r"[\s\-/]+")
_SMART_QUOTES = str.maketrans({
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u00a0": " ",
})
# Felsorolásjel a sor elején. A számjegy előtti kötőjel előjel („-5 °C”), nem jel.
_BULLET_MARK = re.compile(r"^\s*(?:[•*·●▪]\s*|[-–—](?:\s+|(?=[^\s\d])))")
# Sorszám: csak szóközzel követve, így a „3.5 liter” nem sorszámozott elem.
_BULLET_NUMBER = re.compile(r"^\s*(\d{1,2})[.)]\s+")

# A validálás környezete a már elfogadott (mentett, visszavont) tartalomhoz:
# ilyenkor az AI-válaszoknak szánt vágások és átírások nem futhatnak le.
_STORED = {"stored": True}


def _is_stored(info: ValidationInfo) -> bool:
    return bool(info.context and info.context.get("stored"))


def _stored_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else _clean_text(value)


def _is_text_list(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value)


def strip_bullet_mark(text: str) -> str:
    """A sor eleji felsorolásjel levágása; a sorszám és az előjel megmarad."""
    return _BULLET_MARK.sub("", text, count=1).strip()


def parse_bullet_lines(text: str) -> list[str]:
    """A szerkesztőmező sorai vázlatpontként – darabszám-korlát nélkül."""
    lines = (strip_bullet_mark(raw) for raw in (text or "").splitlines())
    return [line for line in lines if line]


def parse_answer_lines(text: str, count: int) -> list[str]:
    """Válaszsorok a kérdések sorrendjében; az üres sor hiányzó választ jelöl."""
    answers = [strip_bullet_mark(raw) for raw in (text or "").splitlines()][:count]
    while answers and not answers[-1]:
        answers.pop()
    return answers


def remap_quiz_flags(
    old_questions: list[str], old_flags: list[bool], new_questions: list[str]
) -> list[bool]:
    """A dolgozat-jelölés a kérdést kövesse, ne a sorszámát (törlés, beszúrás)."""
    flags = list(old_flags) + [True] * max(0, len(old_questions) - len(old_flags))
    if len(old_questions) == len(new_questions):
        return flags[: len(new_questions)]
    by_text = dict(zip(old_questions, flags))
    return [by_text.get(question, True) for question in new_questions]


def _alias_key(value: str) -> str:
    """Ékezet nélküli, egységes kulcs az alias-táblákhoz."""
    folded = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", value.strip().lower())
        if not unicodedata.combining(ch)
    )
    return _LAYOUT_WORDS.sub("_", folded)


def normalize_layout(value: Any) -> Layout:
    """Bármilyen elrendezés-jelölésből érvényes Layout lesz (ékezet nélkül is)."""
    if isinstance(value, Layout):
        return value
    if not isinstance(value, str):
        return Layout.CONTENT
    return _LAYOUT_ALIASES.get(_alias_key(value), Layout.CONTENT)


_FIT_ALIASES: dict[str, ImageFit] = {
    "cover": ImageFit.COVER,
    "kitoltes": ImageFit.COVER,
    "kitolt": ImageFit.COVER,
    "crop": ImageFit.COVER,
    "vagas": ImageFit.COVER,
    "contain": ImageFit.CONTAIN,
    "befoglalas": ImageFit.CONTAIN,
    "beles": ImageFit.CONTAIN,
    "fit": ImageFit.CONTAIN,
    "aranytarto": ImageFit.CONTAIN,
}

_HEX_COLOR = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def normalize_purpose(value: Any) -> str:
    """Óra célja: bemutato / gyakorlas / ismetles (bármilyen jelölésből)."""
    if not isinstance(value, str) or not value.strip():
        return "bemutato"
    return _PURPOSE_ALIASES.get(_alias_key(value), "bemutato")


def normalize_fit(value: Any) -> ImageFit:
    """Bármilyen illesztés-jelölésből érvényes ImageFit lesz."""
    if isinstance(value, ImageFit):
        return value
    if not isinstance(value, str):
        return ImageFit.COVER
    return _FIT_ALIASES.get(_alias_key(value), ImageFit.COVER)


def clean_color(value: Any) -> str:
    """#RRGGBB szín vagy üres érték (alapértelmezett téma)."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or text.lower() in ("default", "alap", "alapértelmezett", "none", "auto"):
        return ""
    match = _HEX_COLOR.match(text)
    if not match:
        return ""
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits.upper()


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return re.sub(r"\s+", " ", value.translate(_SMART_QUOTES)).strip()


def clean_bullets(value: Any) -> list[str]:
    """Stringből vagy listából tiszta, rövid vázlatpontok."""
    if value is None:
        return []
    if isinstance(value, str):
        text = value.replace("\r", "")
        parts = re.split(r"\n|;|\u2022", text)
    elif isinstance(value, (list, tuple, set)):
        parts = [p for item in value for p in _as_list(item)]
    else:
        return []

    cleaned = [text for text in (_clean_text(part) for part in parts) if text]
    numbers = [_BULLET_NUMBER.match(text) for text in cleaned]
    numbered = sum(1 for match in numbers if match)

    bullets: list[str] = []
    for position, (text, number) in enumerate(zip(cleaned, numbers), start=1):
        # Csak a valódi sorszámot vágjuk le (1., 2., 3. …): a „19. század” marad.
        if number and int(number.group(1)) == position and (position > 1 or numbered > 1):
            text = text[number.end():]
        text = _clean_text(strip_bullet_mark(text))
        if not text:
            continue
        if len(text) > MAX_BULLET_CHARS:
            text = text[: MAX_BULLET_CHARS - 1].rstrip(" ,.;:") + "…"
        bullets.append(text)
        if len(bullets) >= MAX_BULLETS:
            break
    return bullets


def _as_list(item: Any) -> list[str]:
    if isinstance(item, str):
        return [item]
    if isinstance(item, dict):
        for key in ("text", "title", "bullet", "point", "content"):
            if key in item and isinstance(item[key], str):
                return [item[key]]
        return []
    return [str(item)] if item is not None else []


class Slide(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Cím nélküli dia"
    bullets: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    # A kérdésekhez tartozó válaszok, ugyanabban a sorrendben (tanári forgatókönyvhöz).
    answers: list[str] = Field(default_factory=list)
    # Kérdésenként: bekerül-e a kérdésbank-exportba (a kérdésekkel azonos sorrendben).
    in_quiz: list[bool] = Field(default_factory=list)
    notes: str = ""
    layout: Layout = Layout.CONTENT
    # Kézi időkeret percben; 0 = automatikus becslés a diasor órakeretéből.
    minutes: int = 0
    image_query: str = ""
    image_path: str = ""
    image_fit: ImageFit = ImageFit.COVER
    accent: str = ""
    background: str = ""
    image_credit: str = ""
    # Honnan töltöttük le a képet. Megjeleníteni mindig a helyi másolatot kell.
    image_url: str = ""
    image_source: str = ""
    image_author: str = ""
    image_author_url: str = ""
    image_page_url: str = ""
    image_title: str = ""
    image_license: str = ""
    image_license_url: str = ""
    # Miről szóljon a dia: a vázlat rövid leírása, a generáló ebből dolgozik.
    focus: str = ""
    # "" = kész vagy kézi dia, "planned" = csak a vázlatban van meg, "failed" = az AI
    # nem tudta elkészíteni, újra kell próbálni.
    state: str = ""
    # Az AI által írt tartalom ujjlenyomata: ebből látszik, hogy átírta-e a tanár.
    ai_digest: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_aliases(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"title": data}
        if not isinstance(data, dict):
            return {"title": "Cím nélküli dia"}

        title = _first(data, "title", "cim", "heading", "headline", "name", "topic", "text")
        bullets = _first(
            data, "bullets", "bullet_points", "points", "content", "body", "items", "outline", "felsorolas"
        )
        layout = _first(data, "layout", "type", "elrendezes")
        minutes = _first(
            data,
            "minutes",
            "time_minutes",
            "perc",
            "idokeret",
            "idotartam_perc",
        )
        image_query = _first(data, "image_query", "image", "image_keyword", "keyword", "kep", "kep_kulcsszo")
        notes = _first(data, "notes", "speaker_notes", "note", "jegyzet", "speaker_notes_text")
        questions = _first(
            data,
            "questions",
            "kerdesek",
            "check_questions",
            "ellenorzo_kerdesek",
            "quiz",
        )
        answers = _first(
            data,
            "answers",
            "valaszok",
            "answer",
            "megoldasok",
            "solutions",
        )
        in_quiz = _first(
            data,
            "in_quiz",
            "quiz_selected",
            "quiz_flags",
            "bejelolve",
            "kivalasztva",
        )

        return {
            "title": title,
            "bullets": bullets,
            "questions": questions,
            "answers": answers,
            "in_quiz": in_quiz,
            "notes": notes,
            "layout": layout,
            "minutes": minutes,
            "image_query": image_query,
            "image_path": _first(data, "image_path", "image_file", "kep_utvonal"),
            "image_fit": _first(data, "image_fit", "image_fit_mode", "fit", "kep_illesztes"),
            "accent": _first(data, "accent", "accent_color", "kiemelo_szin", "akcentszin"),
            "background": _first(data, "background", "bg", "hatterszin", "background_color"),
            "image_credit": _first(data, "image_credit", "credit", "photo_credit", "foto_credit"),
            "image_url": _first(
                data, "image_url", "image_source_url", "hotlink", "photo_url", "kep_url"
            ),
            "image_source": _first(data, "image_source", "image_provider", "photo_source"),
            "image_author": _first(
                data, "image_author", "photographer", "photo_author", "foto_szerzo"
            ),
            "image_author_url": _first(
                data, "image_author_url", "photographer_url", "author_page"
            ),
            "image_page_url": _first(data, "image_page_url", "photo_page", "page_url"),
            "image_title": data.get("image_title"),
            "image_license": data.get("image_license"),
            "image_license_url": data.get("image_license_url"),
            "focus": data.get("focus"),
            "state": data.get("state"),
            "ai_digest": data.get("ai_digest"),
        }

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: Any, info: ValidationInfo) -> str:
        if _is_stored(info):
            return _stored_text(value) or "Cím nélküli dia"
        text = strip_bullet_mark(_clean_text(value).lstrip("#•* "))
        if len(text) > MAX_TITLE_CHARS:
            text = text[: MAX_TITLE_CHARS - 1].rstrip(" ,.;:") + "…"
        return text or "Cím nélküli dia"

    @field_validator("bullets", mode="before")
    @classmethod
    def _clean_bullet_list(cls, value: Any, info: ValidationInfo) -> list[str]:
        if _is_stored(info) and _is_text_list(value):
            return [text for text in map(_stored_text, value) if text]
        return clean_bullets(value)

    @field_validator("questions", mode="before")
    @classmethod
    def _clean_question_list(cls, value: Any, info: ValidationInfo) -> list[str]:
        if _is_stored(info) and _is_text_list(value):
            return [text for text in map(_stored_text, value) if text]
        return clean_bullets(value)[:MAX_QUESTIONS]

    @field_validator("answers", mode="before")
    @classmethod
    def _clean_answer_list(cls, value: Any, info: ValidationInfo) -> list[str]:
        if _is_text_list(value):
            # Az üres elem helye számít: a válasz a saját kérdésénél marad.
            if _is_stored(info):
                return [_stored_text(text) for text in value]
            return [
                (clean_bullets([text]) or [""])[0] for text in value[:MAX_QUESTIONS]
            ]
        return clean_bullets(value)[:MAX_QUESTIONS]

    @field_validator("in_quiz", mode="before")
    @classmethod
    def _clean_quiz_flags(cls, value: Any) -> list[bool]:
        """Jelölés-lista: logikai értékek, számok vagy soronkénti igen/nem szöveg."""
        if value is None:
            return []
        if isinstance(value, bool):
            return [value]
        if isinstance(value, (int, float)):
            return [bool(value)]
        if isinstance(value, str):
            parts: list[Any] = re.split(r"[\n;,]", value)
        elif isinstance(value, (list, tuple)):
            parts = list(value)
        else:
            return []
        return [
            part.strip().lower() not in _FALSE_WORDS
            if isinstance(part, str)
            else bool(part)
            for part in parts
        ]

    @model_validator(mode="after")
    def _align_answers(self) -> "Slide":
        """Válasz nem maradhat kérdés nélkül (a sorrend a kérdésekhez igazodik)."""
        if len(self.answers) > len(self.questions):
            self.answers = self.answers[: len(self.questions)]
        return self

    @model_validator(mode="after")
    def _align_quiz_flags(self) -> "Slide":
        """Új kérdés alapból a dolgozatba kerül; a jelölés kövesse a kérdések számát."""
        missing = len(self.questions) - len(self.in_quiz)
        self.in_quiz = self.in_quiz[: len(self.questions)] + [True] * max(0, missing)
        return self

    def is_in_quiz(self, index: int) -> bool:
        """A kérdés bekerül-e a dolgozatba (hiányzó jelölés = igen)."""
        return index >= len(self.in_quiz) or bool(self.in_quiz[index])

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, value: Any) -> str:
        if not isinstance(value, str):
            return "" if value is None else _clean_text(value)
        return value.replace("\r\n", "\n").strip()

    @field_validator("layout", mode="before")
    @classmethod
    def _clean_layout(cls, value: Any) -> Layout:
        return normalize_layout(value)

    @field_validator("minutes", mode="before")
    @classmethod
    def _clean_minutes(cls, value: Any) -> int:
        """0 = automatikus; a kézi érték 1–120 perc közé esik."""
        try:
            minutes = int(float(value))
        except (TypeError, ValueError):
            return 0
        if minutes <= 0:
            return 0
        return min(120, minutes)

    @field_validator(
        "image_query",
        "image_path",
        "image_credit",
        "image_url",
        "image_source",
        "image_author",
        "image_author_url",
        "image_page_url",
        "image_title",
        "image_license",
        "image_license_url",
        "focus",
        "ai_digest",
        mode="before",
    )
    @classmethod
    def _clean_optional(cls, value: Any, info: ValidationInfo) -> str:
        return _stored_text(value) if _is_stored(info) else _clean_text(value)

    @field_validator("state", mode="before")
    @classmethod
    def _clean_state(cls, value: Any) -> str:
        return value if value in (PLANNED, FAILED) else ""

    @field_validator("accent", "background", mode="before")
    @classmethod
    def _clean_colors(cls, value: Any) -> str:
        return clean_color(value)

    @field_validator("image_fit", mode="before")
    @classmethod
    def _clean_fit(cls, value: Any) -> ImageFit:
        return normalize_fit(value)

    @property
    def has_text(self) -> bool:
        return bool(self.bullets or self.notes.strip())

    def content_digest(self) -> str:
        text = "\0".join([self.title, *self.bullets, "", self.notes])
        return hashlib.blake2b(text.encode("utf-8"), digest_size=8).hexdigest()

    @property
    def hand_edited(self) -> bool:
        """Van-e a dián olyan szöveg, amit a tanár írt vagy javított."""
        return self.has_text and self.ai_digest != self.content_digest()

    def set_image(self, path: str = "", **source: str) -> None:
        """Új kép (vagy üres úttal kép nélkül); az előző kép forrásadatai törlődnek."""
        self.image_path = path
        for name in (
            "credit url source author author_url page_url title license license_url"
        ).split():
            setattr(self, f"image_{name}", source.get(name, ""))

    @classmethod
    def from_stored(cls, data: Any) -> "Slide":
        """Már elfogadott dia visszaolvasása a szöveg átírása nélkül."""
        return cls.model_validate(data, context=_STORED)


class Deck(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Névtelen diasor"
    subtitle: str = ""
    author: str = ""
    # Órakontextus: kinek, mennyi idő alatt, milyen céllal készül az anyag.
    audience: str = ""
    lesson_minutes: int = 45
    purpose: str = "bemutato"
    # A tanár saját jegyzete, forrásszövege az AI-nak (több soros).
    brief: str = ""
    slides: list[Slide]

    @model_validator(mode="before")
    @classmethod
    def _from_aliases(cls, data: Any) -> Any:
        if isinstance(data, list):
            return {"slides": data}
        if not isinstance(data, dict):
            return {"slides": [{"title": "Névtelen diasor"}]}

        if "slides" not in data and "diak" not in data and "dia" not in data:
            for wrapper in ("deck", "presentation", "dia_sor", "diasor", "result"):
                inner = data.get(wrapper)
                if isinstance(inner, dict):
                    merged = dict(inner)
                    for key in ("title", "subtitle", "author"):
                        if key not in merged and key in data:
                            merged[key] = data[key]
                    data = merged
                    break

        slides = _first(data, "slides", "dia", "diak", "items", "list", "presentation_slides")
        if isinstance(slides, dict):
            slides = list(slides.values())
        if slides is None:
            slides = []

        return {
            "title": _first(data, "title", "cim", "deck_title", "topic", "name"),
            "subtitle": _first(data, "subtitle", "alcim", "sub_title", "tagline"),
            "author": _first(data, "author", "szerzo", "presenter", "speaker"),
            "audience": _first(
                data, "audience", "kozonseg", "celkozonseg", "grade", "evfolyam"
            ),
            "lesson_minutes": _first(
                data,
                "lesson_minutes",
                "ora_hossza",
                "ora_perc",
                "duration_minutes",
                "lesson_length_minutes",
            ),
            "purpose": _first(data, "purpose", "cel", "lesson_purpose", "ora_celja"),
            "brief": data.get("brief"),
            "slides": slides,
        }

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: Any, info: ValidationInfo) -> str:
        text = _stored_text(value) if _is_stored(info) else _clean_text(value)
        return text or "Névtelen diasor"

    @field_validator("subtitle", "author", "audience", mode="before")
    @classmethod
    def _clean_sub(cls, value: Any, info: ValidationInfo) -> str:
        return _stored_text(value) if _is_stored(info) else _clean_text(value)

    @field_validator("brief", mode="before")
    @classmethod
    def _clean_brief(cls, value: Any) -> str:
        return value.replace("\r\n", "\n").strip() if isinstance(value, str) else ""

    @field_validator("lesson_minutes", mode="before")
    @classmethod
    def _clean_minutes(cls, value: Any) -> int:
        try:
            minutes = int(float(value))
        except (TypeError, ValueError):
            return 45
        if minutes <= 0:
            return 45
        return max(5, min(300, minutes))

    @field_validator("purpose", mode="before")
    @classmethod
    def _clean_purpose(cls, value: Any) -> str:
        return normalize_purpose(value)

    @field_validator("slides", mode="before")
    @classmethod
    def _clean_slides(cls, value: Any) -> list[Any]:
        if value is None:
            value = []
        if isinstance(value, (str, dict)):
            value = [value]
        if not isinstance(value, (list, tuple)):
            value = []
        slides = list(value)
        if not slides:
            slides = [{"title": "Névtelen diasor", "layout": Layout.TITLE}]
        return slides

    @field_validator("slides")
    @classmethod
    def _cap_slides(cls, value: list[Slide], info: ValidationInfo) -> list[Slide]:
        return value if _is_stored(info) else value[:60]

    # ---------- kényelmi segédek ----------

    def slide(self, index: int) -> Slide | None:
        return self.slides[index] if 0 <= index < len(self.slides) else None

    def model_copy_deep(self) -> "Deck":
        return Deck.from_stored(self.model_dump())

    @classmethod
    def from_stored(cls, data: Any) -> "Deck":
        """Mentett vagy visszavont diasor visszaolvasása változatlan szöveggel.

        Az AI-válaszok tisztítása (pontszám- és hosszkorlát, sorszám levágása)
        itt nem futhat le, mert a tanár által beírt tartalmat rövidítené meg.
        """
        return cls.model_validate(data, context=_STORED)


def _first(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, "", []):
            return data[key]
    return None
