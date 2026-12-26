"""Önálló, minimalista HTML diasor exportáló (beágyazott képekkel).

Az eredmény egyetlen .html fájl: nincs külső CSS, kép vagy JS.
Böngészőben nyílnak a diák, nyílbillentyűkkel/space-szel lapozhatók,
és a böngésző Nyomtatás funkciójával 16:9-es PDF is készíthető.
"""

from __future__ import annotations

from pathlib import Path

from ..images.providers import attributed_url, provider_label
from ..models import Deck, Layout, Slide
from ..templates.themes import Theme, slide_palette
from .common import ExportResult, escape, image_data_uri, safe_filename

_LAYOUT_CLASS = {
    Layout.TITLE: "layout-title",
    Layout.SECTION: "layout-section",
    Layout.CONTENT: "layout-content",
    Layout.TWO_COLUMN: "layout-two-column",
    Layout.IMAGE_LEFT: "layout-image image-left",
    Layout.IMAGE_RIGHT: "layout-image image-right",
    Layout.QUOTE: "layout-quote",
    Layout.CLOSING: "layout-closing",
}


def build_document(
    deck: Deck,
    theme: Theme,
    *,
    print_mode: bool = False,
    deck_subtitle: str | None = None,
) -> str:
    total = len(deck.slides)
    slides_html = "\n".join(
        _render_slide(deck, slide, index, total, theme)
        for index, slide in enumerate(deck.slides, start=1)
    )
    print_class = " print-mode" if print_mode else ""
    return f"""<!DOCTYPE html>
<html lang="hu">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(deck.title)}</title>
<style>
:root {{
  --bg: {theme.background};
  --surface: {theme.surface};
  --ink: {theme.ink};
  --muted: {theme.muted};
  --accent: {theme.accent};
  --font: {theme.font_stack};
  --heading: {theme.heading_font_stack};
}}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; }}
body {{
  background: var(--surface);
  color: var(--ink);
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.deck {{ width: 100%; padding: 32px 24px 72px; }}
.slide {{
  display: none;
  position: relative;
  width: min(1240px, 100%);
  aspect-ratio: 16 / 9;
  margin: 0 auto;
  padding: clamp(28px, 5.2vw, 76px) clamp(28px, 6.6vw, 96px);
  background: var(--bg);
  border-radius: 4px;
  box-shadow: 0 1px 2px rgba(20, 24, 30, .05);
  overflow: hidden;
  flex-direction: column;
  justify-content: center;
}}
.slide.active {{ display: flex; }}
.slide::after {{
  content: counter(slide) " / {total}";
  position: absolute;
  right: clamp(20px, 4vw, 48px);
  bottom: clamp(16px, 2.6vw, 28px);
  font-size: clamp(10px, 1vw, 12px);
  color: var(--muted);
  letter-spacing: .04em;
}}
.deck {{ counter-reset: slide; }}
.slide {{ counter-increment: slide; }}
.eyebrow {{
  margin: 0 0 16px;
  font-size: clamp(11px, 1.1vw, 13px);
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--accent);
  font-weight: 600;
}}
h1, h2 {{
  margin: 0;
  font-family: var(--heading);
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.15;
}}
h1 {{ font-size: clamp(30px, 4.4vw, 58px); }}
h2 {{ font-size: clamp(24px, 3.2vw, 40px); max-width: 22ch; }}
.lede {{
  margin: 20px 0 0;
  font-size: clamp(15px, 1.7vw, 21px);
  color: var(--muted);
  max-width: 44ch;
  line-height: 1.5;
}}
.byline {{
  margin: 28px 0 0;
  font-size: clamp(11px, 1.1vw, 13px);
  color: var(--muted);
  letter-spacing: .04em;
}}
.rule {{
  width: 48px;
  height: 3px;
  background: var(--accent);
  margin: 0 0 28px;
}}
.center {{ justify-content: center; }}
.layout-title {{ text-align: left; }}
.layout-title .rule {{ width: 56px; margin-bottom: 32px; }}
.layout-section .rule {{ margin-bottom: 24px; }}
.layout-content h2, .layout-image h2 {{ margin-bottom: clamp(18px, 2.4vw, 30px); }}
.bullets {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: clamp(10px, 1.5vw, 18px);
  max-width: 40ch;
}}
.bullets li {{
  position: relative;
  padding-left: 22px;
  font-size: clamp(15px, 1.55vw, 20px);
  line-height: 1.5;
}}
.bullets li::before {{
  content: "";
  position: absolute;
  left: 0;
  top: .72em;
  width: 10px;
  height: 2px;
  background: var(--accent);
}}
.slide {{ color: var(--ink); }}
.columns {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: clamp(20px, 4vw, 56px);
  max-width: 64ch;
}}
.columns .bullets {{ max-width: none; }}
figure.fit-contain {{ background: var(--surface); }}
figure.fit-contain img {{ object-fit: contain; }}
.layout-image {{ justify-content: center; }}
.image-grid {{
  display: grid;
  grid-template-columns: 1.05fr .95fr;
  gap: clamp(28px, 4.4vw, 64px);
  align-items: center;
  width: 100%;
}}
.image-left .image-grid {{ grid-template-columns: .95fr 1.05fr; }}
.image-left figure {{ order: -1; }}
figure {{
  margin: 0;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  background: var(--surface);
  border-radius: 3px;
}}
figure img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.photo-credit {{
  position: absolute;
  left: clamp(18px, 4vw, 48px);
  bottom: clamp(14px, 2.4vw, 26px);
  margin: 0;
  max-width: 70%;
  font-size: clamp(9px, .85vw, 11px);
  letter-spacing: .02em;
  color: var(--muted);
}}
.photo-credit a {{ color: inherit; text-decoration: none; border-bottom: 1px solid currentColor; }}
.image-grid .bullets li {{ font-size: clamp(14px, 1.3vw, 17px); }}
.layout-quote blockquote {{ margin: 0; max-width: 36ch; }}
.layout-quote .mark {{ color: var(--accent); font-size: clamp(40px, 5vw, 60px); line-height: .6; margin-bottom: 12px; }}
.layout-quote p {{
  margin: 0;
  font-family: var(--heading);
  font-size: clamp(22px, 2.9vw, 34px);
  line-height: 1.35;
  letter-spacing: -0.01em;
}}
.layout-quote .source {{ margin-top: 20px; font-size: clamp(12px, 1.1vw, 14px); color: var(--muted); }}
.layout-closing {{ text-align: left; }}
h1 + .bullets, .lede + .bullets {{ margin-top: clamp(16px, 2vw, 26px); }}
.layout-title .bullets, .layout-section .bullets, .layout-closing .bullets {{
  max-width: 60ch;
  gap: clamp(6px, .9vw, 11px);
}}
.layout-title .bullets li, .layout-section .bullets li, .layout-closing .bullets li {{
  font-size: clamp(13px, 1.3vw, 17px);
}}
.notes {{ display: none; }}
.nav {{
  position: fixed;
  right: 24px;
  bottom: 20px;
  display: flex;
  align-items: center;
  gap: 4px;
  font-family: var(--font);
  font-size: 12px;
  color: var(--muted);
  background: var(--bg);
  border: 1px solid {theme.surface};
  border-radius: 999px;
  padding: 4px 6px;
  box-shadow: 0 1px 2px rgba(20, 24, 30, .04);
}}
.nav button {{
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 14px;
  line-height: 1;
  padding: 6px 10px;
  cursor: pointer;
  border-radius: 999px;
}}
.nav button:hover {{ color: var(--ink); }}
.nav span {{ padding: 0 6px; font-variant-numeric: tabular-nums; }}
@media print {{
  @page {{ size: 13.333in 7.5in; margin: 0; }}
  body {{ display: block; background: #fff; }}
  .deck {{ padding: 0; }}
  .slide {{
    display: flex !important;
    width: 13.333in;
    height: 7.5in;
    aspect-ratio: auto;
    margin: 0;
    padding: 64px 92px;
    border-radius: 0;
    box-shadow: none;
    break-after: page;
    page-break-after: always;
  }}
  .slide:last-child {{ break-after: auto; page-break-after: auto; }}
  .nav {{ display: none !important; }}
  h1 {{ font-size: 44px; }}
  h2 {{ font-size: 32px; }}
  .bullets li, .lede {{ font-size: 17px; }}
  .image-grid {{ gap: 48px; }}
}}
@media (max-width: 720px) {{
  .deck {{ padding: 12px 12px 64px; }}
  .slide {{ padding: 24px; aspect-ratio: auto; min-height: 62vh; }}
  .image-grid {{ grid-template-columns: 1fr; }}
  figure {{ display: none; }}
  .bullets {{ max-width: none; }}
}}
</style>
</head>
<body class="{print_class.strip()}">
<main class="deck">
{slides_html}
</main>
<nav class="nav" aria-label="Dia-lapozás">
  <button type="button" data-dir="-1" aria-label="Előző dia">&#8249;</button>
  <span id="counter">1 / {total}</span>
  <button type="button" data-dir="1" aria-label="Következő dia">&#8250;</button>
</nav>
<script>
(function () {{
  var slides = Array.prototype.slice.call(document.querySelectorAll('.slide'));
  var counter = document.getElementById('counter');
  var index = 0;
  function show(next) {{
    index = Math.max(0, Math.min(slides.length - 1, next));
    slides.forEach(function (slide, i) {{ slide.classList.toggle('active', i === index); }});
    if (counter) counter.textContent = (index + 1) + ' / ' + slides.length;
  }}
  document.addEventListener('keydown', function (event) {{
    if (event.key === 'ArrowRight' || event.key === 'PageDown' || event.key === ' ') {{
      event.preventDefault(); show(index + 1);
    }} else if (event.key === 'ArrowLeft' || event.key === 'PageUp') {{
      event.preventDefault(); show(index - 1);
    }} else if (event.key === 'Home') {{ show(0); }}
    else if (event.key === 'End') {{ show(slides.length - 1); }}
  }});
  document.querySelectorAll('.nav button').forEach(function (button) {{
    button.addEventListener('click', function () {{
      show(index + parseInt(button.getAttribute('data-dir'), 10));
    }});
  }});
  show(0);
}})();
</script>
</body>
</html>
"""


def _render_slide(deck: Deck, slide: Slide, index: int, total: int, theme: Theme) -> str:
    layout_class = _LAYOUT_CLASS.get(slide.layout, "layout-content")
    body = _render_body(deck, slide, index, total)
    notes = f'\n  <aside class="notes">{escape(slide.notes)}</aside>' if slide.notes else ""
    style = _slide_style(slide, theme)
    style_attr = f' style="{style}"' if style else ""
    return (
        f'<section class="slide {layout_class}"{style_attr} aria-label="Dia {index} / {total}">\n'
        f"  {body}{notes}\n"
        f"</section>"
    )


def _slide_style(slide: Slide, theme: Theme) -> str:
    """Diánkénti háttér/akcentszín CSS-változóként (a téma a többi színt adja)."""
    if not slide.background and not slide.accent:
        return ""
    palette = slide_palette(theme, slide)
    parts: list[str] = []
    if slide.background:
        parts.extend(
            [
                f"--bg:{palette.background}",
                f"--surface:{palette.surface}",
                f"--ink:{palette.ink}",
                f"--muted:{palette.muted}",
            ]
        )
    if slide.accent:
        parts.append(f"--accent:{palette.accent}")
    return ";".join(parts)


def _render_body(deck: Deck, slide: Slide, index: int, total: int) -> str:
    title = escape(slide.title)
    bullets = slide.bullets
    bullet_html = "".join(f"<li>{escape(b)}</li>" for b in bullets)

    if slide.layout is Layout.TITLE:
        eyebrow = escape(deck.title) if deck.title and deck.title != slide.title else ""
        return (
            '<div class="rule"></div>'
            f"{f'<p class=\"eyebrow\">{eyebrow}</p>' if eyebrow else ''}"
            f"<h1>{title}</h1>"
            f"{f'<p class=\"lede\">{escape(deck.subtitle)}</p>' if deck.subtitle else ''}"
            f"{f'<ul class=\"bullets\">{bullet_html}</ul>' if bullet_html else ''}"
            f"{f'<p class=\"byline\">{escape(deck.author)}</p>' if deck.author else ''}"
        )

    if slide.layout is Layout.SECTION:
        return (
            f'<p class="eyebrow">{index:02d}</p>'
            f"<h1>{title}</h1>"
            f"{f'<ul class=\"bullets\">{bullet_html}</ul>' if bullet_html else ''}"
        )

    if slide.layout is Layout.QUOTE:
        quote_text = " ".join(bullets) if bullets else (slide.notes or "")
        return (
            '<blockquote>'
            '<div class="mark">&ldquo;</div>'
            f"<p>{escape(quote_text) or title}</p>"
            f"<div class=\"source\">{title}</div>"
            "</blockquote>"
        )

    if slide.layout is Layout.CLOSING:
        # Egy pont alcímként áll, több pont felsorolásként – egyik sem veszhet el.
        points = (
            f'<ul class="bullets">{bullet_html}</ul>'
            if len(bullets) > 1
            else f'<p class="lede">{escape(bullets[0])}</p>'
            if bullets
            else ""
        )
        return (
            '<div class="rule"></div>'
            f"<h1>{title}</h1>"
            f"{points}"
            f"{f'<p class=\"byline\">{escape(deck.author)}</p>' if deck.author else ''}"
        )

    if slide.layout is Layout.TWO_COLUMN:
        half = (len(bullets) + 1) // 2
        left = "".join(f"<li>{escape(b)}</li>" for b in bullets[:half])
        right = "".join(f"<li>{escape(b)}</li>" for b in bullets[half:])
        return (
            '<div class="rule"></div>'
            f"<h2>{title}</h2>"
            '<div class="columns">'
            f'<ul class="bullets">{left}</ul>'
            f'<ul class="bullets">{right}</ul>'
            "</div>"
        )

    if slide.layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
        # Unsplash-előírás: a fotót a szolgáltató CDN-jéről kell beilleszteni
        # (hotlink); a helyi, optimalizált másolat csak tartalék, ha nincs URL.
        source_url = (slide.image_url or "").strip()
        image = escape(source_url) if source_url else image_data_uri(slide.image_path)
        fit_class = "fit-contain" if str(slide.image_fit) == "contain" else "fit-cover"
        figure = (
            f'<figure class="{fit_class}"><img src="{image}" '
            f'alt="{escape(slide.image_query or slide.title)}"></figure>'
            if image
            else '<figure aria-hidden="true"></figure>'
        )
        return (
            '<div class="image-grid">'
            f"<div><h2>{title}</h2>"
            f"{f'<ul class=\"bullets\">{bullet_html}</ul>' if bullet_html else ''}</div>"
            f"{figure}"
            "</div>"
            f"{_photo_caption(slide)}"
        )

    return (
        '<div class="rule"></div>'
        f"<h2>{title}</h2>"
        f"{f'<ul class=\"bullets\">{bullet_html}</ul>' if bullet_html else ''}"
    )


def _photo_caption(slide: Slide) -> str:
    """Linkelt fotó-attribúció a dia alján (fotós + forrás, utm linkekkel)."""
    author = (slide.image_author or "").strip()
    source = (slide.image_source or "").strip().lower()
    if not author and not source and not slide.image_page_url:
        return ""
    name = escape(author) if author else "Unknown photographer"
    profile = attributed_url(slide.image_author_url) if slide.image_author_url else ""
    name_html = f'<a href="{escape(profile)}">{name}</a>' if profile else name
    if source == "unsplash":
        home = escape(attributed_url("https://unsplash.com/"))
        credit = f'Photo by {name_html} on <a href="{home}">Unsplash</a>'
    else:
        label = provider_label(source) if source else ""
        page = (slide.image_page_url or "").strip()
        label_html = (
            f'<a href="{escape(page)}">{escape(label)}</a>'
            if label and page
            else escape(label)
        )
        credit = f"Photo by {name_html}" + (f" on {label_html}" if label_html else "")
    return f'<p class="photo-credit">{credit}</p>'


def export_html(
    deck: Deck,
    destination: str | Path,
    theme: Theme,
    *,
    print_mode: bool = False,
) -> ExportResult:
    destination = Path(destination)
    if destination.suffix.lower() not in (".html", ".htm"):
        destination = destination.with_suffix(".html")
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = build_document(deck, theme, print_mode=print_mode)
    destination.write_text(document, encoding="utf-8")
    return ExportResult(path=destination, engine="html")


__all__ = ["build_document", "export_html", "safe_filename"]
