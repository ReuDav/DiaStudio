# DiaStudio – fejlesztői leírás

A használati útmutató a [README](../README.md).

## Felépítés

```
main.py                     belépési pont, felület-téma betöltése
slidestudio/
  config.py                 Settings (.env betöltés/mentés, határok, mappák)
  errors.py                 magyar hibaszövegek megoldási javaslattal, napló
  history.py                visszavonás/újra verem (Qt nélkül, tesztelhető)
  project.py                .diastudio.json mentés/betöltés beágyazott képekkel
  slide_plan.py             mi kerül a diára: a négy megjelenítő közös alapja
  slide_target.py           az AI-művelet céldiájának követése (Qt nélkül)
  quality.py                export előtti ellenőrzés: hiányosságok listája (Qt nélkül)
  credits.py                a „Képek forrása” dia az exportokhoz
  models/deck.py            Pydantic: Deck, Slide, Layout, ImageFit, normalizálás
  llm/
    json_repair.py          markdown-keret, extra szöveg, csonka JSON javítása
    ollama_client.py        /api/generate, hibák magyarul
    limits.py               diaszámhoz igazított időkeret és válaszhossz, várható idő
    parser.py               válasz → Deck, elrendezés-következtetés, diaszám
    stepwise.py             vázlat, majd diánkénti generálás JSON-sémával
    generator.py            diaszintű műveletek; teljes diasor a modellméréshez
  templates/themes.py       diatémák + diánkénti színfeloldás (slide_palette)
  images/
    providers.py            Openverse, Wikimedia Commons, Pexels
    licenses.py             mely licencű kép használható
    optimizer.py            Pillow: átméretezés, WEBP/JPEG/PNG, metaadat-mentesítés
    placeholder.py          tiszta helyi illusztráció
    service.py              keresés tartalékkal, letöltés, saját kép, helyi illusztráció
  exporters/
    html_exporter.py        önálló HTML (beágyazott képek, print CSS)
    handout_exporter.py     tanári forgatókönyv, tanulói kivonat, tananyag-csomag (A4)
    quiz_exporter.py        kérdésbank/dolgozat tanári és tanulói példányban (A4)
    pptx_exporter.py        python-pptx, 16:9, crop/contain képek, jegyzetek
    pdf_exporter.py         WeasyPrint, fallback: Pillow raszter PDF
  ui/
    uithemes.py             három stúdió-paletta + token-alapú QSS
    styles.py               kompatibilitási belépő (APP_STYLESHEET)
    widgets.py              vizuális elrendezés-választó, színmező, címkék
    preview.py              közös diarajzoló, zoom, helyben szerkesztés, miniatűr
    main_window.py          a főablak: diasor állapota, a négy lépés váltása, szerkesztő
    steps.py                lépéssáv és üres állapot
    topic_page.py           1. lépés: téma és beállítások
    outline_page.py         2. lépés: vázlat
    export_page.py          4. lépés: export
    ai_help.py              útmutató az AI beállításához
    controllers/            projekt-, mentés-, AI-, generálás- és exportvezérlő
    image_dialog.py         képkereső ablak
    presenter.py            teljes képernyős előadói nézet
    recent_projects.py      legutóbbi projektek listája tantárgy/évfolyam szűréssel
    quiz_picker.py          kérdésbank-áttekintő: szerkesztés és válogatás a dolgozathoz
    export_check.py         export előtti hiányosság-lista, ugrással a diára
    slide_ai.py             háttérszál a diaszintű AI-műveletekhez
    settings_dialog.py      AI, képkeresés, képméretek, témák
tests/                      pytest tesztek
```

## Megbízhatóság

**LLM JSON.** Az Ollama válasza lehet markdown code blockban, extra szöveggel,
csonka vagy laza szintaxissal. A `json_repair.loads_lenient` kódkerítést bont,
kiegyensúlyozott JSON-t keres, lezárja a csonka stringet/objektumot, eltávolítja
a trailing vesszőt, a kommenteket, a Python literálokat és az idézőjel nélküli
kulcsokat. Ezután a `parse_deck` Pydantic-modellel validál; ismert kulcs-aliasokat
(`cim`, `points`, `image`, `diak`, …) leképez, az ismeretlen mezőket eldobja.
A tipográfiai idézőjeleket („ ”) csak akkor cseréli, ha a válasz másképp nem
olvasható, mert a szövegen belül érvényesek.

A várakozási idő és a válasz hossza a diák számához igazodik (`llm/limits.py`).
A felesleges diákat a program levágja, a hiányt viszont nem pótolja töltelékkel:
félbeszakadt vagy hiányos válasznál hibaüzenet jelenik meg, és a generálás
újrapróbálható, vagy az elkészült diák megtarthatók.
Egy hibás válasz után a generátor egyszer újrapróbál szigorúbb utasítással. A
diaszintű műveletek ugyanezt a javító réteget használják, és hibás/üres válaszra
érthető magyar hibaüzenetet adnak.

**Generálás.** A `stepwise.py` előbb vázlatot kér, majd diánként a tartalmat. A
válasz alakját az Ollama `format` mezőjében átadott JSON-séma kényszeríti ki. A
diakérések eleje azonos, így az Ollamának nem kell újra feldolgoznia a már kész
diákat. A kérések daemon szálon futnak; megszakításkor a kapcsolat bontása állítja le a
modellt.

**Képek.** Egy keresés legfeljebb két kifejezést próbál (magyar szónál az angol
megfelelővel kezdve), és a következő forráshoz csak akkor fordul, ha kevés a találat.
Az ismeretlen licencű kép kimarad. A letöltött kép Pillow-val átméreteződik, rejtett
adatok (EXIF, GPS) nélkül. Képes diára kép híján export előtt helyi illusztráció kerül.

**A tanár szövege.** Az AI-válaszok tisztítása (pontszám, hossz, sorszám) csak a
modell válaszára fut le. Mentéskor, visszavonáskor és exportkor a szöveg betű
szerint megmarad (`Deck.from_stored`).

**Projekt.** A `.diastudio.json` a diasort, a megjelenési beállításokat és a
felhasznált képeket tartalmazza. API-kulcs soha nem kerül bele. Betöltéskor a
képek a `projects/<projektnév>/` mappába íródnak ki; sérült képhivatkozás esetén
a dia kép nélkül nyílik meg, figyelmeztetéssel.

**PDF.** A `pdf_exporter` először a `weasyprint`-et használja (vektoros szöveg,
16:9 oldalak, beágyazott képek). Ha a csomag hiányzik vagy a GTK-függőség miatt
nem indul, minden dia 1280×720 px-es képként renderelődik Pillow-val, és egy
többoldalas PDF-be kerül (150 DPI). Ezt az `ExportResult.engine` és a felugró
üzenet is jelzi; a szöveg ilyenkor nem másolható, de a fájl mindig elkészül.

## Beállításfájl

A *Beállítások* ablak a `.env` fájlt írja (minta: `.env.example`).

| Változó | Jelentés |
| --- | --- |
| `OLLAMA_URL` | Ollama szerver, alapértelmezés `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Alapértelmezés: `gemma3:12b`; gyorsabb, de gyengébb: `llama3.1:8b` |
| `OLLAMA_TIMEOUT` | Legalább ennyi másodpercet vár egy válaszra; több diánál a program magától tovább vár |
| `PEXELS_API_KEY` | Nem kötelező; https://www.pexels.com/api/ |
| `IMAGE_MAX_WIDTH`, `IMAGE_MAX_HEIGHT` | Kép átméretezés felső korlátja (px) |
| `IMAGE_QUALITY`, `IMAGE_FORMAT` | `webp` / `jpeg` / `png`, 40–95 |
| `THEME` | `minimal-light`, `minimal-sand`, `minimal-slate`, `minimal-ink` |
| `UI_THEME` | `studio-light`, `studio-dark`, `studio-editorial` |
| `LANGUAGE` | A generált diák nyelve (`hu`, `en`, …) |

Opcionális, vektoros PDF: `python -m pip install weasyprint`. Windowson GTK/Pango
könyvtárak is kellenek hozzá; nélkülük raszteres PDF készül.

## Windows exe

```bash
python -m pip install pyinstaller
python -m PyInstaller DiaStudio.spec
```

A kész `dist/DiaStudio.exe` önálló: a `.env`, a `projects/` és az `exports/` az
exe mellett jön létre, így a beállítások és a munkák megmaradnak.

A csomagolt build exportjai ablak nélkül is ellenőrizhetők:

```bash
.\dist\DiaStudio.exe --export-selftest
```

Ez PPTX, PDF és HTML mintát exportál (alapból `exports/selftest/`), és a
`selftest.txt` jelentésben OK/HIBA sorokban írja le az eredményt; a kilépési
kód hiba esetén 1. A jelentés a PDF-nél megmondja, melyik motor készítette:
`weasyprint` = vektoros, másolható szöveg, `pillow` = raszteres tartalék.

A vektoros PDF-hez a WeasyPrint Pango/cairo könyvtárait igényli. A build ezeket
MSYS2 UCRT64-ból (`C:/msys64/ucrt64`, felülírás: `DIASTUDIO_GTK_DIR`) csomagolja
az exe-be, de nem a gép pillanatnyi állapota szerint: a `gtk_dlls.txt` rögzített
lista (fájlnév és méret) adja a csomagolt DLL-készletet, így minden gépen ugyanaz
a termék készül. Ha a GTK-mappa hiányzik, vagy készlete eltér a listától (hiányzó,
ismeretlen vagy más méretű DLL), a build egyértelmű magyar hibával leáll.

Raszteres PDF-fallbackkel készülő (vektoros PDF nélküli) exe szándékos
építéséhez:

```bash
DIASTUDIO_ALLOW_RASTER_BUILD=1 python -m PyInstaller DiaStudio.spec
```

A rögzített lista ellenőrzése és – MSYS2-frissítés utáni, tudatos – újraírása:

```bash
python gtk_bundle.py                     # ellenőrzés, hiba esetén 1-es kilépés
python gtk_bundle.py --write-manifest    # a gép készletéből újraírja a listát
```

## Funkciók részletesen

- **Vizuális elrendezés-választó:** nyitó dia, fejezet, vázlatpontok, két hasáb,
  kép balra, kép jobbra, idézet, záró dia – mindegyik saját, sematikus ábrával.
- **Két hasáb elrendezés** a szerkesztőben és mindhárom exporterben.
- **Diánkénti színek:** külön akcentszín és háttérszín; a szövegszín a háttér
  világosságához igazodik, így sötét és világos egyedi háttér is olvasható.
- **Célzott AI-műveletek:** csak az aktuális dia újragenerálása, tömörítése,
  bővítése, átfogalmazása, illetve előadói jegyzet javaslata.
- **Helyben szerkesztés:** a címre vagy a pontokra dupla kattintva a dia fölött
  jelenik meg a szerkesztő; a módosítás azonnal látszik a miniatűrön is.
- **Visszavonás/újra:** teljes diasor-pillanatképek (100 lépés), a szöveges
  gépelést 1,2 másodperces csoportosítással fogja össze.
- **Projektmentés/betöltés:** önálló `.diastudio.json`, a diasorral, a
  megjelenési beállításokkal és a felhasznált képekkel együtt (base64).
- **Legutóbbi projektek:** a Projekt menüből a `projects` mappa mentett
  projektjei, a legutóbb módosított elöl; tantárgy és évfolyam szerint szűrhető.
  A szűrő a projekt közönség mezőjéből bontja ki az évfolyamot („9. évfolyam”)
  és a tantárgyat („biológia”), a lista a képek beolvasása nélkül készül.
- **Előadói nézet:** teljes képernyőn aktuális dia + következő dia + jegyzet, valódi
  visszaszámlálóval: a diához rendelt idő, az egész órára hátralévő idő, a
  tervhez viszonyított csúszás (pl. „CSÚSZÁS +3 perc”, a lezárt diák és a futó
  dia terv feletti idejéből), és piros jelzés, ha a diával vagy az órával
  túlléptünk (a számláló másodpercenként, nem blokkoló módon frissül).
- **Elrendezés:** a filmstrip és a szerkesztő összecsukható/kitágítható, az
  előnézet nagyítása görgethető.
- **Tanóra-kontextus a generáláshoz:** évfolyam/tantárgy, óra hossza és cél
  (bemutatás, gyakorlás, ismétlés) – az AI ehhez igazítja a szintet, a
  példákat és a jegyzetet.
- **Diánkénti időkeret:** a program az óra hosszát elrendezés szerint osztja a
  diákra; az előadói nézet visszaszámlálója és a tananyag-export is ezt használja.
  Az óra hossza a szerkesztőben közvetlenül állítható (Ctrl+Z-vel visszavonható),
  mellette élő „Terv: X / Y perc” összesítés jelzi a túllépést. A becsült perc
  diánként is felülírható – a maradék idő a többi dia közt oszlik el, 0 esetén
  pedig automatikus marad a becslés.
- **Ellenőrző kérdések:** diánként legfeljebb 4 kérdés válaszokkal, AI-javaslattal
  vagy kézzel; a tanulói kivonatba kérdés, a tanári jegyzetbe kérdés és válasz kerül.
- **Tananyag-export:** a diák mellé A4-es, nyomtatható tanári forgatókönyv
  (jegyzet, időkeret, kérdések) és tanulói kivonat készül.
- **Export előtti ellenőrzés:** mentés/nyomtatás előtt egy lista mutatja a
  hiányosságokat (üres dia, kép nélküli képes elrendezés, válasz nélküli kérdés,
  jegyzet nélküli dia, túllépett időkeret) típus szerint csoportosítva,
  darabszámmal és összesítő sorral; kattintásra a szerkesztő a megfelelő
  diára ugrik, az exportot pedig nem blokkolja – „Mégis exportálom”. Válasz nélküli
  kérdésnél a „Válaszok pótlása…” gomb a kérdésbank-választót nyitja meg, a
  hiányos válaszú kérdésekre szűrve, ahol a válasz helyben kitölthető; az
  időkeret-sorra kattintva a szerkesztő az óra hossza mezőre ugrik.
- **Kérdésbank/dolgozat:** a diánkénti ellenőrző kérdésekből külön dolgozat
  készül – tanári példány a válaszokkal, tanulói példány válaszkulcs nélkül,
  kitöltendő vonalakkal, folyamatos kérdésszámozással. Export előtt egy
  áttekintő lista mutatja a teljes diasor kérdéseit: itt szerkeszthetők, és
  bejelölhető, melyek kerüljenek a dolgozatba – a válogatás a projektben marad.
- **Automatikus mentés:** 30 másodpercenként, csak tényleges változás esetén,
  háttérszálon (a képek egyszer kódolva, gyorsítótárból); indításkor
  felajánlja a félbehagyott munka visszaállítását.

## Valódi modellmérés és regressziós készlet

A generálás valós modellekkel is mérhető: a `tools/ollama_benchmark.py` a
beépített tanórai eseteken (biológia 9., történelem 7., matematika 8., földrajz 7.,
magyar irodalom 10., kémia 8.) négy modellel (llama3.1:8b, OpenEuroLLM-Hungarian,
qwen2.5:7b, gemma3:12b) végigfuttatja a teljes láncot – prompt, Ollama, javító
réteg, Pydantic, diaszám- és címdia-korrekció –, méri a parse-sikert, a diaszámot, az elrendezéseket,
a pontok/szavak hosszát, a jegyzeteket és a képkulcsszavakat, majd a nyers
válaszokat a `tests/fixtures/ollama/` mappába rögzíti.

```bash
python tools/ollama_benchmark.py                       # minden eset, minden modell
python tools/ollama_benchmark.py --models llama3.1:8b  # egy modell
python tools/ollama_benchmark.py --only fotoszintezis  # egy eset
python tools/ollama_benchmark.py --timeout 3600        # lassú, CPU-s modellhez
python tools/ollama_benchmark.py --resume              # a meglévő futások kihagyása
python tools/ollama_benchmark.py --report-only         # jelentés a rögzítettekből
python tools/ollama_benchmark.py --reevaluate          # a rögzített válaszok újrafeldolgozása
```

A mérés előtt töltsd le mind a négy modellt, különben az alapértelmezett
futás hiányzó modellként áll meg (`[HIBA] … nincs telepítve`, és hibakóddal lép ki):

```bash
ollama pull llama3.1:8b
ollama pull jobautomation/OpenEuroLLM-Hungarian:latest
ollama pull qwen2.5:7b
ollama pull gemma3:12b
```

A `gemma3:12b` 8,2 GB, ezért a letöltés tovább tart. Letöltés után az
`ollama list` kiírja a négy modellt; ha valamelyik hiányzik, a fenti
`ollama pull` paranccsal pótolható, majd a mérés `--resume` kapcsolóval
folytatható.

Esetenként alapból két futás készül, az idézőjeles `walesi-bardok` esetnél három
(`--runs` mindent felülír). Így a jelentés valódi parse-arányt mutat (pl. `1/2`),
az időt pedig átlag ± szórás és min–max formában. Egy futás csak akkor kerül újra sorra, ha a prompt vagy a modell
digestje megváltozott; ezt a `--resume` biztosítja.

A `--timeout` egy válasz várakozási ideje másodpercben, alapértéke 1800 s.
A mért futások CPU-n: a 7–8B modellek 118–612 s, a 12B gemma3:12b 264–731 s.
Ha a futás időtúllépéssel szakad meg (`ok: false`, „nem válaszolt …
másodpercen belül”), emeld meg az értéket. A teljes készlet (4 modell × 6 eset,
esetenként 2 futás és a walesi-bardok 3. futása, összesen 52 futás) CPU-n
mintegy 4 és fél órát vesz igénybe; megszakítás után a `--resume` a hiányzó
futásokkal folytatja.

A jelentés a `docs/ollama-meres.md` fájlba kerül. A rögzített kimenetekből a
`tests/test_ollama_fixtures.py` **Ollama nélkül** ellenőrzi, hogy a prompt nem
csúszott el (SHA-256), a nyers válasz ugyanarra a diasorra vezet, és az eredmény
tanórai használatra kész (pontos diaszám, címdia elöl, max. 6 pont, jegyzet és
képkulcsszó a diák többségén). A sikertelen futás is rögzítésre kerül
(`ok: false` és a hibaüzenet) – ilyenkor a teszt a hibaüzenetet ellenőrzi, a
diasort nem. A jelentés megadja a hiba fajtáját is – időtúllépés, JSON-hiba,
hiányos válasz, kapcsolódási vagy egyéb hiba –, és mellé azt, mit kell javítani.

A `walesi-bardok` eset korábbi hét „JSON-hibája” nem modellkorlát volt: mind az
52 rögzített válasz érvényes JSON. A javító réteg cserélte a magyar „ ”
idézőjeleket `"` jelre, és ezzel elrontotta a jó választ. A javítás után a
rögzített válaszokat a `--reevaluate` újraértékelte. Egyetlen sikertelen futás
maradt: a `llama3.1:8b` az egyik kémiaórára 5 helyett 4 diát adott.

Modellváltás vagy szándékos prompt-módosítás után a mérést újra kell
futtatni, hogy a készlet az új állapotot tükrözze.

A tesztek lefedik a Pydantic-modelleket (aliasok, diánkénti színek, illesztés),
a JSON-javítást és diaszám-korrekciót, a diaszintű AI-válasz feldolgozását, a
képoptimalizálást/placeholder-fallbacket, a többforrásos kereső tájolását, a
visszavonás vermet, a projektmentés/betöltés körét, valamint HTML, PPTX és PDF
export füsttesztjét (két hasábbal, egyedi színekkel, hiányzó képfájllal is).
