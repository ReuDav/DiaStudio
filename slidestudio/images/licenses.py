"""Képlicencek felismerése: mit használhat egy tanár, és mit kell feltüntetni.

Csak olyan kép kerülhet a találatok közé, amelyet szabad átméretezni és a diához
vágni. A módosítást tiltó (ND) és a csak nem kereskedelmi (NC) licencű kép kimarad.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_VERSION = re.compile(r"\d\.\d")
_PUBLIC_DOMAIN = {"pdm", "pd", "public domain", "public domain mark"}


@dataclass(frozen=True)
class License:
    name: str
    url: str = ""


def read_license(code: str, version: str = "", url: str = "") -> License | None:
    """Egységes licencnév, vagy None, ha a kép nem használható szabadon."""
    text = (code or "").strip().lower()
    if text in _PUBLIC_DOMAIN or text.startswith("pd-"):
        return License("közkincs", url)
    words = [word for word in re.split(r"[\s_-]+", text) if word and word != "cc"]
    if words and words[0] in ("cc0", "zero", "0"):
        return License("CC0", url or "https://creativecommons.org/publicdomain/zero/1.0/")
    # Csak a pontosan ismert alakot fogadjuk el: ismeretlen licencnél nincs találgatás.
    parts = [word for word in words if not _VERSION.fullmatch(word)]
    if parts not in (["by"], ["by", "sa"]):
        return None
    found = version or next((word for word in words if _VERSION.fullmatch(word)), "")
    if not url and found:
        url = f"https://creativecommons.org/licenses/{'-'.join(parts)}/{found}/"
    return License(f"CC {'-'.join(parts).upper()} {found}".strip(), url)


__all__ = ["License", "read_license"]
