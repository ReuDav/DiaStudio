"""Megengedő JSON-bekérdező: markdown code block, extra szöveg, hiányos JSON.

Az Ollama válasza gyakran ilyen:

    Íme a diasor:
    ```json
    { "title": "...", "slides": [ ... ] }
    ```

vagy csonka (max token), vagy lazább szintaxissal jön. Ez a modul
megkeresi a hasznos JSON-t, és ha kell, kijavítja a tipikus hibákat.
Semmilyen külső függőséget nem használ.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator

_FENCE_RE = re.compile(r"```(?:json|JSON|javascript|js)?\s*(.*?)(?:```|\Z)", re.S)
_SMART_QUOTES = str.maketrans({
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u00ab": '"',
    "\u00bb": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u00a0": " ",
    "\ufeff": "",
})
_PY_LITERALS = re.compile(r"(?<![\w\"])(True|False|None)(?![\w\"])")
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_LINE_COMMENT = re.compile(r"(?<![:\\])//[^\n\r]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_UNQUOTED_KEY = re.compile(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_\- ]*?)(\s*:)')
_CLOSERS = {"{": "}", "[": "]"}


class JSONRepairError(ValueError):
    """A válaszból nem sikerült érvényes JSON-t kinyerni."""


def strip_code_fences(text: str) -> str:
    """Markdown code block és a körülötte lévő szöveg eltávolítása."""
    if not isinstance(text, str):
        raise JSONRepairError("A válasz nem szöveg.")
    cleaned = text.replace("\ufeff", "").strip()
    fenced = _FENCE_RE.search(cleaned)
    if fenced and fenced.group(1).strip():
        cleaned = fenced.group(1)
    cleaned = cleaned.replace("```json", "").replace("```JSON", "").replace("```", "")
    return cleaned.strip()


def extract_json_fragment(text: str) -> str:
    """Az első kiegyensúlyozott JSON objektum/tömb kiemelése."""
    cleaned = strip_code_fences(text)
    start = _first_json_start(cleaned)
    if start < 0:
        raise JSONRepairError("A válaszban nincs JSON objektum vagy tömb.")
    fragment, balanced = _scan_balanced(cleaned[start:])
    if not fragment.strip():
        raise JSONRepairError("Üres JSON a válaszban.")
    return fragment if balanced else _close_truncated(fragment)


def _first_json_start(text: str) -> int:
    positions = [p for p in (text.find("{"), text.find("[")) if p >= 0]
    return min(positions) if positions else -1


def _scan_balanced(fragment: str) -> tuple[str, bool]:
    """Végigmegy a szövegen, és a legkülső JSON érték végéig vág."""
    depth = 0
    in_string = False
    escape = False
    quote = '"'
    for index, char in enumerate(fragment):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                in_string = False
            continue
        if char in ('"', "'"):
            in_string = True
            quote = char
            continue
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
            if depth == 0:
                return fragment[: index + 1], True
            if depth < 0:
                return fragment[: index], False
    return fragment, False


def _close_truncated(fragment: str) -> str:
    """Csonka JSON lezárása: string, objektum/tömb, hiányos utolsó elem."""
    text = fragment.rstrip()
    stack: list[str] = []
    in_string = False
    escape = False
    for char in text:
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in _CLOSERS:
            stack.append(_CLOSERS[char])
        elif char in "}]" and stack:
            stack.pop()

    if in_string:
        text += '"'
    text = text.rstrip()
    if text.endswith(":"):
        text += " null"
    text = re.sub(r",\s*$", "", text.rstrip())
    return text + "".join(reversed(stack))


def _drop_trailing_member(text: str) -> str:
    """Az utolsó (csonka) tag elhagyása a legutolsó vesszőnél, stringen kívül."""
    depth = 0
    in_string = False
    escape = False
    last_comma = -1
    for index, char in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == "," and depth >= 1:
            last_comma = index
    if last_comma <= 0:
        return text
    return _close_truncated(text[:last_comma])


def _to_double_quotes(text: str) -> str:
    """Egyszerű aposztrófos stringek átalakítása dupla idézőjelesre."""
    out: list[str] = []
    in_string = False
    escape = False
    for char in text:
        if in_string:
            if escape:
                out.append(char)
                escape = False
            elif char == "\\":
                out.append(char)
                escape = True
            elif char == "'":
                out.append('"')
                in_string = False
            elif char == '"':
                out.append('\\"')
            else:
                out.append(char)
            continue
        if char == "'":
            out.append('"')
            in_string = True
        else:
            out.append(char)
    return "".join(out)


def _basic_repairs(text: str) -> str:
    text = _BLOCK_COMMENT.sub("", text)
    text = _LINE_COMMENT.sub("", text)
    text = _UNQUOTED_KEY.sub(lambda m: f'{m.group(1)}"{m.group(2).strip()}"{m.group(3)}', text)
    text = _PY_LITERALS.sub(
        lambda m: {"True": "true", "False": "false", "None": "null"}[m.group(1)], text
    )
    text = _TRAILING_COMMA.sub(r"\1", text)
    return text


def is_truncated(text: str) -> bool:
    """Igaz, ha a válaszban a legkülső JSON érték nincs lezárva (félbeszakadt)."""
    if not isinstance(text, str):
        return False
    # Az idézőjel-cserés olvasat is számít: a „ ” a szövegben is állhat.
    for candidate in (text, text.translate(_SMART_QUOTES)):
        cleaned = strip_code_fences(candidate)
        start = _first_json_start(cleaned)
        if start < 0:
            return False
        if _scan_balanced(cleaned[start:])[1]:
            return False
    return True


def _variants(text: str) -> Iterator[str]:
    """Javítási próbálkozások a legkevésbé beavatkozótól a legerősebbig.

    A tipográfiai idézőjelek cseréje csak azután jöhet, hogy az eredeti szöveg
    nem olvasható: a magyar „idézet” a JSON-szövegen belül érvényes, `"` jelre
    cserélve viszont épp ez törné el a jó választ.
    """
    originals = [text]
    translated = text.translate(_SMART_QUOTES)
    if translated != text:
        originals.append(translated)
    for candidate in originals:
        yield from _repairs(candidate)
    # Tartalomvesztéssel járó javítás (a csonka vég eldobása) csak legvégül.
    for candidate in originals:
        yield from _shortened(candidate)


def _repairs(text: str) -> Iterator[str]:
    cleaned = strip_code_fences(text)
    yield cleaned
    try:
        fragment = extract_json_fragment(cleaned)
    except JSONRepairError:
        fragment = cleaned

    yield fragment

    repaired = _basic_repairs(fragment)
    yield repaired
    yield _TRAILING_COMMA.sub(r"\1", _close_truncated(repaired))
    yield _to_double_quotes(repaired)


def _shortened(text: str) -> Iterator[str]:
    try:
        fragment = extract_json_fragment(text)
    except JSONRepairError:
        return
    candidate = _close_truncated(_basic_repairs(fragment))
    for _ in range(6):
        yield candidate
        candidate = _drop_trailing_member(candidate)
        if not candidate.strip():
            break


def loads_lenient(text: str) -> Any:
    """JSON betöltése több javítási stratégiával; hiba esetén JSONRepairError."""
    if isinstance(text, (dict, list)):
        return text
    if not isinstance(text, str) or not text.strip():
        raise JSONRepairError("Üres válasz – nincs mit feldolgozni.")

    last_error: Exception | None = None
    for variant in _variants(text):
        try:
            return json.loads(variant)
        except (json.JSONDecodeError, ValueError) as exc:
            last_error = exc
            continue
    raise JSONRepairError(f"A válasz nem alakítható JSON-ná: {last_error}")


def dumps_compact(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


__all__ = [
    "JSONRepairError",
    "strip_code_fences",
    "extract_json_fragment",
    "is_truncated",
    "loads_lenient",
    "dumps_compact",
]
