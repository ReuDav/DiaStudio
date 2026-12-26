# DiaStudio

Diasorkészítő program tanároknak, Windowsra. Megadod a témát és az osztályt, a gépeden
futó AI vázlatot javasol, te jóváhagyod, és elkészülnek a diák. A szöveget és a
képeket szabadon átírhatod, a kész anyag PowerPoint-, PDF- vagy HTML-fájlba menthető,
tanári forgatókönyvvel, tanulói kivonattal és kérdéssorral együtt.

A szövegeid nem hagyják el a gépedet: az AI helyben fut. Internet csak a telepítéshez
és a képkereséshez kell.

## Telepítés

1. Telepítsd a [Pythont](https://www.python.org/downloads/) (3.11 vagy újabb).
2. Nyiss PowerShellt a program mappájában, és futtasd egymás után:

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Az AI beállítása

1. Telepítsd az [Ollama](https://ollama.com/download) programot, és indítsd el a Start
   menüből.
2. Töltsd le a modellt. Ez kb. 8 GB, és csak egyszer kell:

```powershell
ollama pull gemma3:12b
```

Más modellt a *Beállítások → AI-modell* mezőben adhatsz meg. Lassabb gépen a
`llama3.1:8b` gyorsabb, de gyengébb szöveget ír.

Videokártya nélkül egy dia 2–3 percig is készülhet. A program az indítás előtt jelzi a
várható időt, futás közben a hátralévőt, és közben tovább dolgozhatsz benne. AI nélkül
is használható: az 1. lépésben üres diasorral is kezdhetsz.

## Indítás

```powershell
.\.venv\Scripts\python.exe main.py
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

## Képek

A 3. lépés *Kép és szín* fülén három lehetőség van:

- **Kép keresése…** – bélyegképek közül választasz, magától semmi nem kerül a diára.
  Az AI minden diához javasol angol keresőszót, ezt átírhatod.
- **Saját kép…** – kép a gépedről; a képfájlt be is húzhatod az ablakba.
- **Kép nélkül** – a szöveg a teljes diát megkapja.

| Forrás | Kulcs | Tudnivaló |
| --- | --- | --- |
| Openverse | nem kell | naponta csak néhány ingyenes keresést enged (2026 decemberében 10-et) |
| Wikimedia Commons | nem kell | ha az Openverse kerete elfogyott vagy kevés a találat, innen jönnek a képek |
| Pexels | saját, ingyenes, nem kötelező | <https://www.pexels.com/api/>, a kulcsot a Beállításokban add meg |

Csak szabadon módosítható képek jelennek meg: közkincs, CC0, CC BY, CC BY-SA és
Pexels-licenc. A módosítást tiltó (ND) és a csak nem kereskedelmi (NC) képek
kimaradnak.

A választott kép átméretezve a gépre és a projektfájlba kerül, ezért a projekt és
minden export internet nélkül is teljes. Az internetes képek szerzője, forrása és
licence a PPTX, PDF és HTML végén egy *Képek forrása* dián szerepel. Saját képhez nem
készül ilyen.

Az Unsplash és a Pixabay kikerült a programból. A régi projektek képei és
forrásadatai megmaradnak.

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

A 4. lépés *Tananyag-csomag* gombja egy mappába írja mind az ötöt (diasor, tanári
forgatókönyv, tanulói kivonat, valamint a kérdésbank tanári és tanulói példánya). A tanári és a
tanulói anyag A4-es, nyomtatásra kész; PDF-hez a `weasyprint` kell, nélküle a
program HTML-t ír, amit böngészőből Ctrl+P-vel PDF-be nyomtathatsz.

## Gyorsbillentyűk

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

## Mentés és biztonság

- A projekt egyetlen `.diastudio.json` fájl, a képekkel együtt. Átviheted másik gépre.
- A program 30 másodpercenként magától ment, és indításkor felajánlja a félbehagyott
  munkát.
- A korábbi változattal mentett projektek megnyílnak. Újramentés után viszont a régi
  programváltozat nem ismeri fel az új adatokat (vázlat állapota, képek licence).

## Gyakori hibák

| Mit látsz? | Mit tegyél? |
| --- | --- |
| „AI: nem érhető el” | Indítsd el az Ollamát a Start menüből, majd ellenőrizd újra. |
| A modell nincs telepítve | Futtasd: `ollama pull gemma3:12b`, vagy írd be a Beállításokban azt a modellt, amelyik megvan (`ollama list`). |
| Nagyon lassú a generálás | Zárd be a többi nagy programot, kérj kevesebb diát, vagy válassz kisebb modellt. |
| Egy dia „Nem sikerült” | *A hiányzó … dia elkészítése AI-val* gombbal próbáld újra; a többi dia megmarad. |
| „Az Openverse mostani ingyenes keresései elfogytak” | Nincs teendő: a Wikimedia Commons találatait kapod. |
| Nincs képtalálat | Írj egyszerűbb angol szót (például *leaf*), vagy használj saját képet. |
| A fájl nem menthető | Zárd be a PowerPointban vagy a PDF-olvasóban, és próbáld újra. |
| A PDF szövege nem másolható | A vektoros PDF-hez a WeasyPrint is kell, lásd a [fejlesztői leírást](docs/fejlesztoknek.md). Nélküle képként kerülnek a diák a PDF-be. |
| Más hiba | A részletek a `logs/diastudio.log` fájlban vannak. |

## Tesztek

A felületi tesztek nem nyitnak ablakot, és nem kell hozzájuk internet vagy Ollama:

```powershell
.\.venv\Scripts\python.exe -m pytest (Get-ChildItem tests\test_ui*.py).FullName
```

Minden teszt:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Az utolsó sor a felületi teszteknél `43 passed`, az összesnél `589 passed, 1 skipped`.
A kihagyott teszt a WeasyPrint GTK-mappáját keresi, az nem hiba.

Kattintással végigpróbálható lista: [docs/ellenorzo-lista.md](docs/ellenorzo-lista.md).

A felépítés, a beállításfájl, az exe készítése és a modellmérés leírása:
[docs/fejlesztoknek.md](docs/fejlesztoknek.md).
