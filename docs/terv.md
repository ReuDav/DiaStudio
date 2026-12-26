# DiaStudio – jóváhagyott fejlesztési terv

Ez a fájl rögzíti a jóváhagyott tervet, hogy a következő munkamenetben is
meglegyen. Az állapotot minden fázis végén frissíteni kell.

## Állapot

| Fázis | Tartalom | Állapot |
| --- | --- | --- |
| 2a | Adatvesztést és rossz generálást okozó hibák | kész |
| 2b | A főablak szétbontása viselkedésváltozás nélkül | kész |
| 3 | Négylépéses felület | kész |
| 4 | Generálás: vázlat-jóváhagyás, összes dia és egyesével | kész |
| 5 | Képkeresés Unsplash/Pixabay helyett | kész |
| 6 | Tesztek, README, végső ellenőrzés | kész (a kézi próba hátravan) |

## Korábbi döntések

- Alapértelmezett modell: `gemma3:12b`. A modellválasztás a beállításokban marad,
  és generálás előtt a felület jelzi a várható időt.
- Az Unsplash és a Pixabay kikerül; a régi projektek képei és forrásadatai
  megmaradnak és hibátlanul megnyílnak.
- Az ND (módosítást tiltó) licencű képeket ki kell szűrni.
- Mindhárom felület-téma és mind a négy diatéma marad.

## 2b fázis – A főablak szétbontása viselkedésváltozás nélkül

- A `main_window.py` (2048 sor) bontása projekt-, AI-, export- és
  mentésvezérlőre. A felület viselkedése, kinézete és a projektformátum nem
  változik.
- A diák rajzolásának négy megvalósítása (előnézet, HTML, PDF, PPTX) közös alapra
  kerüljön, amennyire a formátumok engedik, hogy egy javítást ne kelljen négy
  helyen megcsinálni.
- A meglévő teszteknek változtatás nélkül át kell menniük; ha egy tesztet
  módosítani kell, jelezni kell, miért.

## 3. fázis – Négylépéses felület

- Munkafolyamat lépésekben: 1) Téma és beállítások, 2) Vázlat, 3) Diák
  szerkesztése, 4) Export. A felhasználó mindig lássa, hol tart és mi a következő
  lépés.
- Szerkesztő: bal oldalt dia-lista bélyegképekkel és sorszámmal, középen nagy
  16:9 előnézet, jobb oldalt csak az aktuális dia mezői.
- Minden gombnak legyen magyar felirata, az ikon mellé szöveg is. Szakzsargon
  tilos a felületen („Fit”, „cover”, „CDN”, „hotlink”, „ollama pull” helyett
  közérthető magyar feliratok és útmutató).
- Nagy, jól kattintható gombok, olvasható betűméret, üres állapotok kezelése (ha
  még nincs dia, a felület mondja meg az első lépést).
- Mindhárom felület-téma és mind a négy diatéma maradjon meg.
- Hibaüzenetek magyarul, megoldási javaslattal; nyers kivétel a felületen tilos.

## 4. fázis – Generálás: vázlat-jóváhagyás, bulk és egyesével

- Generálás előtt a tanár jóváhagyja a vázlatot (dia-címek + típusok,
  szerkeszthetően), csak utána készül a tartalom.
- Diánkénti generálás az Ollama `format` mezőjében JSON-sémával kikényszerített
  formátummal. Séma: dia-cím, dia-típus, pontok listája, előadói jegyzet, angol
  képkereső kulcsszó.
- Prompt-szabályok: magyar tartalom a megadott korosztály szintjén; diánként
  legfeljebb 4–5 pont, pontonként legfeljebb ~12 szó; a részletek az előadói
  jegyzetbe; rövid, konkrét címek, nem sablonok; a diák épüljenek egymásra, legyen
  ellenőrző/kérdés dia és záró összefoglalás; ne ismételje ugyanazt több dián; ne
  találjon ki tényeket.
- Bulk generálás: egy gombbal az összes dia a jóváhagyott vázlat alapján,
  diánkénti előrehaladás-jelzéssel („3/10 dia kész”), megszakíthatóan. Egy dia
  hibája ne állítsa le a többit; a hibás dia jelölve legyen újrapróbálásra.
- Egyesével generálás: minden dián külön „Újragenerálás” gomb, csak azt a diát
  írja újra; kézi szerkesztés esetén kérdezzen rá a felülírásra. Új dia beszúrása
  AI-val a környező diák kontextusában. Vázlatpontok külön is újragenerálhatók.
- Streamelés: a válasz megjelenése közben is látszódjon az előrehaladás; a felület
  soha ne fagyjon le.

## 5. fázis – Képkeresés Unsplash/Pixabay helyett

- Többforrásos keresés sorrendben, automatikus tartalékkal: 1) Openverse (kulcs
  nélkül), 2) Wikimedia Commons (kulcs nélkül), 3) Pexels saját ingyenes
  API-kulccsal (beállításokban megadható, kulcs nélkül kihagyva).
- Az Unsplash és a Pixabay kikerül; a régi projektek képei és forrásadatai
  megmaradnak és megnyílnak.
- ND (módosítást tiltó) licencű képek kiszűrése.
- A kereső kulcsszót az AI adja angolul diánként, a tanár átírhatja és
  újrakereshet. Több jelölt kép bélyegképként, a tanár választ kattintással; első
  találat automatikus bekerülése tilos.
- A kiválasztott kép letöltődik és helyben tárolódik a projekt mellett
  (gyorsítótár), export és újranyitás offline is működjön. A HTML-export is a
  helyi képet használja, ne internetről töltsön.
- Minden képnél tárolódik a forrás és a licenc; exportkor (PPTX, PDF, HTML)
  forráslista kerül az utolsó diára vagy az előadói jegyzetbe, ahol a licenc
  megköveteli.
- Saját kép beszúrása fájlból (drag & drop is), és „kép nélkül” opció diánként.
- Találat hiányában érthető üzenet és javaslat a kulcsszó módosítására.
- Projektformátum-migráció, ha a formátum változik; régi projektek továbbra is
  megnyithatók.

## 6. fázis – Tesztek, README, végső ellenőrzés

- Teljes tesztkészlet zöld, beleértve a felületi teszteket; a futtatásukhoz pontos
  PowerShell-parancs és várható eredmény.
- README magyarul: telepítés, Ollama beállítás és modell letöltése, képforrások és
  opcionális Pexels-kulcs, indítás, gyakori hibák.
- Végső kézi ellenőrző lista kattintással végigpróbálni.

## Általános feltételek minden fázisra

- Minden hibajavításhoz regressziós teszt, ami javítás előtt elbukik, utána átmegy.
- Adatvesztést okozó hibát azonnal jelezni kell, nem maradhat későbbi fázisra.
- Fázisonként külön commit, és a fázis végén push a GitHubra.
- Minden fázis végén rövid magyar jelentés, a pontos PowerShell-paranccsal és
  azzal, mit kell látni.
- A felület és a kommentek magyarul, a kód azonosítói angolul. Windows 11,
  PowerShell.
- A terv eredetileg fázisonkénti jóváhagyást írt elő; 2026-12-26-án a megrendelő
  azt kérte, hogy a 2b–6. fázis kérdezés nélkül, egymás után készüljön el.
