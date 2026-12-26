# DiaStudio

Prezentáció- és diaszerkesztő stúdió asztali gépre: témából vagy vázlatból teljes
előadást készít helyi Ollama-modellel, vízjelmentes stock fotókat keres, a diákat
kézzel (akár közvetlenül az előnézeten) szerkeszti, és PPTX / HTML / PDF
formátumba exportál.

A felület három stúdió-témában (Világos, Sötét stúdió, Szerkesztői) működik, a
diák megjelenése pedig négytémás (világos, meleg, pala, sötét). A kettő
független: a felület témája nem változtatja meg a diasor dizájnját.

## Telepítés

```bash
python -m pip install -r requirements.txt
```

Opcionális, vektoros PDF-hez:

```bash
python -m pip install weasyprint
```

Windows-on a WeasyPrint GTK/Pango könyvtárakat igényel; ha nem indul el, a PDF
exportáló **automatikusan** a Pillow-alapú raszteres fallbackre vált (lásd lent).

## Beállítás

```bash
cp .env.example .env
```

Vagy indítsd el az alkalmazást, és a bal alsó **Beállítások** gombbal töltsd ki –
az ablak ugyanezt a `.env` fájlt írja, így a főképernyőn nem jelennek meg kulcsok.
A `Beállítások` ablakban állítható a felület témája is.

| Változó | Jelentés |
| --- | --- |
| `OLLAMA_URL` | Ollama szerver, alapértelmezés `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Alapértelmezés: `gemma3:12b`; gyorsabb, de gyengébb: `llama3.1:8b` |
| `OLLAMA_TIMEOUT` | Legalább ennyi másodpercet vár egy válaszra; több diánál a program magától tovább vár |
| `PEXELS_API_KEY` | https://www.pexels.com/api/ |
| `UNSPLASH_ACCESS_KEY` | https://unsplash.com/developers |
| `PIXABAY_API_KEY` | https://pixabay.com/api/docs/ |
| `UNSPLASH_HOURLY_LIMIT` | Az Unsplash óránkénti keretének felső korlátja; az érvényes értéket a program a válaszfejlécből veszi át (demo: 50, production: 1000) |
| `IMAGE_PROVIDER_ORDER` | Keresési sorrend, pl. `pexels,unsplash,pixabay` |
| `IMAGE_MAX_WIDTH`, `IMAGE_MAX_HEIGHT` | Kép átméretezés felső korlátja (px) |
| `IMAGE_QUALITY`, `IMAGE_FORMAT` | `webp` / `jpeg` / `png`, 40–95 |
| `THEME` | `minimal-light`, `minimal-sand`, `minimal-slate`, `minimal-ink` |
| `UI_THEME` | `studio-light`, `studio-dark`, `studio-editorial` |
| `LANGUAGE` | A generált diák nyelve (`hu`, `en`, …) |

Bármelyik kép API-kulcs elég. Kulcs nélkül a kereső egyértelmű útmutatást ad, a
generálás pedig helyi, témahű placeholdert használ – az export így sem törik el.

Modell letöltése:

```bash
ollama pull gemma3:12b
```

## Indítás

```bash
python main.py
```

### Windows exe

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

## Diasor készítése AI-val

1. **Téma és beállítások:** írd be a témát és a közönséget, majd *Vázlat készítése
   AI-val*.
2. **Vázlat:** nézd át a dia-címeket, a típusokat és a „Miről szóljon?” leírást. Írd
   át, töröld vagy rendezd át, ami nem jó. Diaszöveg csak ezután készül:
   *Összes dia elkészítése AI-val*.
3. **Diák szerkesztése:** a diák egymás után készülnek el („3/10 dia kész”). Közben
   szerkeszthetsz, és a *Megszakítás* gombbal bármikor megállhatsz: a kész diák
   megmaradnak, a többit később folytathatod, mentés után is.

Ha egy dia nem sikerül, a többi attól még elkészül, a hibásat pedig a vázlat
pirossal jelöli, és újra megpróbálható. Az *Újragenerálás* csak az aktuális diát
írja újra, az *Új vázlatpontok AI-val* csak a pontjait; kézzel szerkesztett diánál
előbb rákérdez. A *＋ Új dia AI-val* a szomszédos diákhoz illő diát szúr be. Az AI
tévedhet: a tényeket óra előtt ellenőrizd.

## Felület

```
┌───────────────────────────────────────────────────────────────────────────┐
│ DIASTUDIO   [diasor címe………………]   ↶ ↷   Felület [Világos ▾]  Előadás  Projekt ▾ │
├────────────┬──────────────────────────────────┬───────────────────────────┤
│ DIÁK  8 dia│ Dia  3 / 8              AI ▾     │ ‹ 3 / 8 ›  …… Fit 50 75 100│
│ ┌────────┐ │ ┌─ Tartalom ─ Megjelenés ─ Jegyzet ┐ │  ┌───────────────────┐  │
│ │ miniatűr│ │ │ CÍM                             │ │  │                   │  │
│ │ 01 …    │ │ │ [……………………………………]              │ │  │   élő dia-előnézet│  │
│ │ 02 …    │ │ │ VÁZLATPONTOK                    │ │  │   (dupla katt →   │  │
│ │ 03 …    │ │ │ [……………………………………]              │ │  │    helyben szerk.)│  │
│ └────────┘ │ │ ELRENDEZÉS (vizuális választó)   │ │  └───────────────────┘  │
│ + Dia      │ └──────────────────────────────────┘ │                         │
│ Duplikálás │                                      │                         │
├────────────┴──────────────────────────────────────┴─────────────────────────┤
│ [Diasor generálása] [Beállítások]  ● Ollama   állapot…   Export [PPTX][HTML][PDF] │
└─────────────────────────────────────────────────────────────────────────────┘
```

- **Filmstrip (bal):** kompakt dia-miniatűrök, húzd-és-ejtsd sorrendezés,
  `+ Dia`, duplikálás, törlés, jobb klikkes menü, összecsukható sáv.
- **Szerkesztő (közép):** fülek – *Tartalom* (cím, vázlatpontok, vizuális
  elrendezés-választó), *Megjelenés & kép* (kulcsszó, kereső, illesztés,
  dia-téma, akcent- és háttérszín), *Jegyzet* (előadói jegyzet + AI-javaslat).
- **Előnézet (jobb):** nagy, éles dia, `Fit` / `50%` / `75%` / `100%`
  nagyítással és görgetéssel, dia-léptetéssel; dupla kattintásra a cím vagy a
  pontok helyben szerkeszthetők.
- **Fejléc:** diasor címe, visszavonás/újra, felület-téma, előadói nézet,
  projektmenü (új / megnyitás / mentés / mentés másként).
- **Állapotsor:** Ollama-állapotjelző, folyamatjelző, és az **Export ▾** menü:
  PPTX / PDF / HTML diasor, tanári forgatókönyv, tanulói kivonat, kérdésbank
  (tanári vagy tanulói példány), illetve egy lépésben a teljes tananyag-csomag.

### Gyorsbillentyűk

| Billentyű | Művelet |
| --- | --- |
| `Ctrl+Z` / `Ctrl+Y` | visszavonás / újra |
| `Ctrl+N` | új dia |
| `Delete` | dia törlése (ha nem szövegmezőben áll a kurzor) |
| `Ctrl+S` / `Ctrl+Shift+S` | projekt mentése / mentés másként |
| `Ctrl+O` | projekt megnyitása |
| `Ctrl+Shift+O` | legutóbbi projektek listája (tantárgy/évfolyam szűréssel) |
| `Ctrl+Shift+P` | teljes képernyős előadói nézet |
| `←` / `→` | dia-léptetés az előnézeten és az előadói nézetben |
| `Esc` | előadói nézet bezárása / helyben szerkesztés lezárása |

## Új funkciók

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

## Tananyag egy tanárnak

Egy diasorból három termék készül, ugyanabból a tartalomból:

| Export | Mit tartalmaz |
| --- | --- |
| Diasor (PPTX / PDF / HTML) | a vetített diák |
| Tanári forgatókönyv | diánként az előadói jegyzet, az időkeret, valamint az ellenőrző kérdések a válaszokkal |
| Tanulói kivonat | a vázlatpontok és a kérdések válasz nélkül, jegyzetelésre szánt hellyel |
| Kérdésbank – tanári példány | a bejelölt kérdések és válaszok, folyamatos számozással, dolgozat formában |
| Kérdésbank – tanulói példány | ugyanazok a bejelölt kérdések válaszkulcs nélkül, név/osztály/dátum fejléccel és kitöltendő vonalakkal |

Mindkét kérdésbank-példány előtt egy áttekintő lista jelenik meg a diasor összes
kérdésével: ott szerkeszthető a kérdés és a válasz, és ott dől el, mely kérdések
kerüljenek a dolgozatba. A válogatás a projektfájlba mentődik.

Az **Export ▾ → Tananyag-csomag** egy mappába írja mind az ötöt (diasor, tanári
forgatókönyv, tanulói kivonat, valamint a kérdésbank tanári és tanulói példánya). A tanári és a
tanulói anyag A4-es, nyomtatásra kész; PDF-hez a `weasyprint` kell, nélküle a
program HTML-t ír, amit böngészőből Ctrl+P-vel PDF-be nyomtathatsz.

## Vízjelmentes stock fotók

A kereső kizárólag hivatalos, licencelt API-kat használ – **nincs scraping és
nincs vízjelezett előnézet**:

- **Pexels** – `PEXELS_API_KEY`
- **Unsplash** – `UNSPLASH_ACCESS_KEY`
- **Pixabay** – `PIXABAY_API_KEY`

**Unsplash kéréskeret.** A fejlesztői (demo) kulcs óránként 50 kérést enged,
a jóváhagyott (production) kulcs 1000-et. A program nem kérdezi meg kézzel:
minden válaszból kiolvassa az `X-Ratelimit-Limit` fejlécet, és ahhoz igazítja a
keretet – így jóváhagyás után magától 1000-rel számol, demo kulcsnál pedig 50-nel
marad (HTTP 429 után a keret a pillanatnyi felhasználásnál megáll). A számlálás
az `assets/images/api_usage.json` fájlban van, így újraindítás után sem léphető túl.
Egy keresés szolgáltatónként legfeljebb két kulcsszó-változatot kérdez le, a
találatok 30 percig gyorsítótárból jönnek, képfelhasználáskor pedig megtörténik
az Unsplash előírta letöltés-jelzés. Keretkimerüléskor a program nem hibázik el,
hanem a már letöltött képekkel és a helyi placeholderrel dolgozik tovább – a
keret legkésőbb egy óra múlva újra feltöltődik.

**Unsplash production (1000 kérés/óra).** Az emeléshez az Unsplash API-előírásait
kell teljesíteni, ezért a DiaStudio:

- a dia a szolgáltató CDN-jén lévő **eredeti URL-t** tárolja (`image_url`), és a
  HTML-export ezt tölti be (hotlink), nem a helyi másolatot;
- a dián **linkelt attribúció** szerepel (fotós profilja + Unsplash, mindkettő
  `?utm_source=dia_studio&utm_medium=referral` paraméterrel);
- a kiválasztáskor meghívja a `links.download_location` végpontot;
- a helyi, optimalizált másolat csak a PPTX/PDF exporthoz és az offline
  előnézethez kell (ezek a formátumok nem tudnak URL-t beágyazni).

A `Kép kulcsszó` mező mellett a **Keresés** gomb nyitja a találati rácsot:
miniatűrök, tájolás (fekvő / álló / négyzet), forrás és fotós a kiválasztásnál,
egy kattintásos beillesztés. A keresés a beírt kifejezést, annak egyszerűsített
változatát és a beépített magyar→angol szótár szerinti fordítását is kipróbálja
– a párbeszéd kiírja, milyen változatokkal keresett.

A kiválasztott kép letöltés után Pillow-val optimalizálódik (átméretezés,
metaadat-mentesítés, WEBP/JPEG/PNG) a helyi cache-be, ezért a PPTX/HTML/PDF
export nem függ a hálózattól. A fotós/forrás adat a dia `image_credit` mezőjébe
és az `assets/images/credits.json` fájlba kerül. Kép csere a keresővel, törlés a
**Törlés** gombbal; illesztés `cover` (körbevág) vagy `contain` (aránytartó).

## Architektúra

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
  models/deck.py            Pydantic: Deck, Slide, Layout, ImageFit, normalizálás
  llm/
    json_repair.py          markdown-keret, extra szöveg, csonka JSON javítása
    ollama_client.py        /api/generate, hibák magyarul
    limits.py               diaszámhoz igazított időkeret és válaszhossz, várható idő
    parser.py               válasz → Deck, elrendezés-következtetés, diaszám
    generator.py            teljes diasor + diaszintű műveletek (SlideAssistant)
  templates/themes.py       diatémák + diánkénti színfeloldás (slide_palette)
  images/
    providers.py            Pexels / Unsplash / Pixabay (tájolás, előnézeti URL)
    optimizer.py            Pillow: átméretezés, WEBP/JPEG/PNG, metaadat-mentesítés
    placeholder.py          tiszta helyi illusztráció
    service.py              keresés, cache, letöltés, credits.json, placeholder
  exporters/
    html_exporter.py        önálló HTML (hotlink/base64 kép, attribúció, print CSS)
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
    controllers/            projekt-, mentés-, AI- és exportvezérlő
    image_dialog.py         vízjelmentes képkereső rács letöltéssel
    presenter.py            teljes képernyős előadói nézet
    recent_projects.py      legutóbbi projektek listája tantárgy/évfolyam szűréssel
    quiz_picker.py          kérdésbank-áttekintő: szerkesztés és válogatás a dolgozathoz
    export_check.py         export előtti hiányosság-lista, ugrással a diára
    slide_ai.py             háttérszál a diaszintű AI-műveletekhez
    settings_dialog.py      Ollama, API-kulcsok, képméretek, témák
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

**Képek.** A keresés az elérhető forrásokat a beállított sorrendben próbálja,
majd kulcsszó-változatokkal: eredeti → egyszerűsített (stopszavak nélkül) →
magyar–angol szótár szerinti fordítás → általános semleges kifejezés. A letöltött
kép Pillow-val átméreteződik, EXIF/GPS/ICC nélkül, WEBP/JPEG/PNG formátumban
mentődik. Ha egy kép nem tölthető le (hálózat, limit, hibás válasz), a
`create_placeholder` tiszta, témahű illusztrációt készít az
`assets/placeholders/` mappába – így az export sosem törik el. A forrás- és
szerzőinformációk az `assets/images/credits.json` fájlba gyűlnek.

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

## Tesztek

```bash
python -m pytest
```

### Valódi modellmérés és regressziós készlet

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

## Megjegyzések

- A generálás, a diaszintű AI és az export háttérszálon fut, a felület közben
  nem fagy le; a folyamatjelző az állapotsorban látszik.
- Az exportált képek alapból crop-to-fill módon illeszkednek (nem torzulnak),
  `contain` módban pedig aránytartóan, a dia hátterén.
- A `.env`, az `assets/images/`, az `assets/placeholders/`, a `projects/` és az
  `exports/` mappa a `.gitignore`-ban van, mert kulcsot és generált tartalmat
  tartalmazhat.
