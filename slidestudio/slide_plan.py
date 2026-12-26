"""A dia tartalmi terve – a négy megjelenítő (előnézet, HTML, PDF, PPTX) közös alapja.

Itt dől el, hogy egy elrendezésen **mi** jelenik meg: melyik szöveg, melyik
pontok, hány hasábban, melyik oldalon a képpel. A megjelenítők csak azt adják
hozzá, **hogyan** (betűméret, hely, HTML-címke, PowerPoint-doboz). Így egy
tartalmi javítást egy helyen kell elvégezni.

A képpontos megjelenítők (előnézet és raszteres PDF) a függőleges elrendezést is
közösen számolják: lásd `Step` és `flow`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field

from .models import Deck, Layout, Slide

# A dia építőelemei. A `BULLETS` felsorolás, a `LEDE` egyetlen pont alcímként.
RULE = "rule"
NUMBER = "number"
TITLE = "title"
SUBTITLE = "subtitle"
AUTHOR = "author"
BULLETS = "bullets"
LEDE = "lede"
COLUMNS = "columns"
QUOTE_MARK = "quote_mark"
QUOTE = "quote"
SOURCE = "source"
IMAGE = "image"


@dataclass(frozen=True)
class Block:
    role: str
    text: str = ""
    items: tuple[str, ...] = ()
    # Csak hasáboknál: a bal és a jobb oldali pontok.
    columns: tuple[tuple[str, ...], tuple[str, ...]] = ((), ())


@dataclass(frozen=True)
class SlidePlan:
    layout: Layout
    blocks: tuple[Block, ...]
    # Igaz, ha a felsorolás miatt a tartalom feljebb kezdődik, hogy kiférjen.
    raised: bool = False
    image_left: bool = False
    _by_role: Mapping[str, Block] = field(default_factory=dict, compare=False)

    def get(self, role: str) -> Block | None:
        return self._by_role.get(role)

    def author_last(self) -> tuple[Block, ...]:
        """Az elemek úgy, hogy a szerző a dia aljára kerül (HTML, PPTX)."""
        rest = tuple(block for block in self.blocks if block.role != AUTHOR)
        return rest + tuple(block for block in self.blocks if block.role == AUTHOR)

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(block.role for block in self.blocks)


def plan_slide(slide: Slide, deck: Deck | None, index: int) -> SlidePlan:
    """Mi kerül a diára, rajzolási sorrendben. Minden vázlatpont szerepel benne."""
    layout = slide.layout
    items = tuple(slide.bullets)
    several = len(items) > 1
    title = Block(TITLE, slide.title)
    author = [Block(AUTHOR, deck.author)] if deck and deck.author else []
    listing = [Block(BULLETS, items=items)] if items else []
    # Fejezet- és záró dián egyetlen pont alcímként áll, több pont felsorolásként.
    points = listing if several else [Block(LEDE, items[0])] if items else []
    raised = False
    blocks: list[Block]

    if layout is Layout.TITLE:
        subtitle = [Block(SUBTITLE, deck.subtitle)] if deck and deck.subtitle else []
        blocks = [Block(RULE), title, *subtitle, *author, *listing]
        raised = bool(items)
    elif layout is Layout.SECTION:
        blocks = [Block(NUMBER, f"{index + 1:02d}"), Block(RULE), title, *points]
        raised = several
    elif layout is Layout.QUOTE:
        quote = " ".join(items) or slide.notes or slide.title
        blocks = [Block(QUOTE_MARK, "\u201c"), Block(QUOTE, quote), Block(SOURCE, slide.title)]
    elif layout is Layout.CLOSING:
        blocks = [Block(RULE), title, *points, *author]
        raised = several
    elif layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
        blocks = [Block(IMAGE), title, Block(BULLETS, items=items)]
    elif layout is Layout.TWO_COLUMN:
        half = (len(items) + 1) // 2
        blocks = [Block(RULE), title, Block(COLUMNS, columns=(items[:half], items[half:]))]
    else:
        # A felsorolás üresen is szerepel: az előnézeten ide kattintva lehet beleírni.
        blocks = [Block(RULE), title, Block(BULLETS, items=items)]

    return SlidePlan(
        layout=layout,
        blocks=tuple(blocks),
        raised=raised,
        image_left=layout is Layout.IMAGE_LEFT,
        _by_role={block.role: block for block in blocks},
    )


# ---------------------------------------------------------------- függőleges folyam


@dataclass(frozen=True)
class Step:
    """Egy építőelem helye és betűje a képpontos megjelenítőkben.

    `at`: távolság a tartalom tetejétől; `gap`: távolság az előző elem aljától.
    Az `inset` ennyivel keskenyebb hasábot ad. Díszvonalnál a `size` a szélesség,
    a `height` a vastagság.
    """

    size: float = 0
    at: float | None = None
    gap: float = 0
    inset: float = 0
    color: str = "ink"
    bold: bool = False
    line_gap: float = 1.32
    height: float = 0


@dataclass(frozen=True)
class FlowStyle:
    top: float
    steps: Mapping[str, Step]
    raised_top: float | None = None


def flow(
    plan: SlidePlan,
    style: FlowStyle,
    draw: Callable[[Block, Step, float], float],
    *,
    base: float = 0,
    scale: float = 1,
) -> Iterator[tuple[Block, float, float]]:
    """Az elemek kirajzolása egymás alá; elemenként (elem, teteje, alja).

    A `draw` a tényleges rajzoló: megkapja az elemet, a stílusát és a tetejét, és
    visszaadja az alját. A díszvonal és a kép nem tolja lejjebb a szöveget. A
    stílus 1280×720-as rácsban értendő; a `base` és a `scale` ezt helyezi el.
    """
    raised = plan.raised and style.raised_top is not None
    origin = base + (style.raised_top if raised else style.top) * scale
    y = origin
    for block in plan.blocks:
        step = style.steps[block.role]
        top = origin + step.at * scale if step.at is not None else y + step.gap * scale
        bottom = draw(block, step, top)
        if block.role not in (RULE, IMAGE):
            y = bottom
        yield block, top, bottom


__all__ = [
    "AUTHOR",
    "BULLETS",
    "Block",
    "COLUMNS",
    "FlowStyle",
    "IMAGE",
    "LEDE",
    "NUMBER",
    "QUOTE",
    "QUOTE_MARK",
    "RULE",
    "SOURCE",
    "SUBTITLE",
    "SlidePlan",
    "Step",
    "TITLE",
    "flow",
    "plan_slide",
]
