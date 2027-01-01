# coldfront

Wetterkarten für Südtirol aus den Messstationen des Landeswetterdienstes:
Temperatur, Niederschlag und Wind, Stunde für Stunde. Die Startseite zeigt
laufend die letzten 72 Stunden; einzelne Wetterlagen bleiben als Ereignisse
erhalten, zuerst die Kaltfront vom 20. bis 22. Oktober 2026.
Wie es weitergeht, steht in [`docs/plan-echtzeit.md`](docs/plan-echtzeit.md).

## Ablauf

```
scripts/fetch.py          rollendes Fenster der Rohdaten -> data/raw/  (inkrementell, nicht in Git)
scripts/fetch_clouds.py   Wolkentyp des Satelliten MTG (EUMETSAT) je Stunde -> data/raw/clouds/
scripts/build_hourly.py   Prüfung + Stundenwerte -> data/processed/hourly.json
scripts/render_maps.py    Interpolation + Karten -> web/public/maps/<set>/, web/src/data/…
scripts/freeze_day.py     abgeschlossene Tage und Monate -> Parquet auf dem Branch data
scripts/build_normals.py  Archiv -> Normalwerte je Station und Kalendertag (normals/ auf data)
scripts/build_archive.py  Archiv -> Tageskarten (90 Tage), Anomalien, Stationsverläufe, web/src/data/archive.json
scripts/build_year.py     Archiv -> Jahresrückblick je abgeschlossenem Jahr, web/src/data/years/
scripts/prepare_geo.py    Geländemodell + Landesgrenze -> data/geo/  (einmalig)
scripts/meteo/            API-Client, Zeitlogik, Plausibilitätsprüfung, Stundenaggregation,
                          Archivlayout (archive.py), Normalwerte und Einordnungen (climate.py)
data/events/<slug>/       eingefrorene Stundenwerte eines Ereignisses
web/                      Astro-Seite, gebaut nach web/dist/
```

Kartennamen und Schlüssel sind UTC-Stunden (`20261025T01Z`), damit die
doppelte Stunde bei der Umstellung auf Winterzeit zwei Karten bekommt.

Lokal:

```sh
python -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest tests
.venv/bin/python scripts/fetch.py
.venv/bin/python scripts/fetch_clouds.py   # optional, braucht die EUMETSAT-Zugangsdaten (unten)
.venv/bin/python scripts/build_hourly.py --hours 72
.venv/bin/python scripts/render_maps.py --hours 72
.venv/bin/python scripts/render_maps.py --hourly data/events/2026-10-kaltfront/hourly.json \
    --start 2026-10-20T12 --out web/public/maps/2026-10-kaltfront \
    --meta web/src/data/events/2026-10-kaltfront.json
cd web && npm ci && BASE=/ npx astro dev
```

Die Wolkenkarte braucht einen Zugang zum EUMETSAT Data Store (kostenlos,
Consumer Key und Secret unter „API key“ im Benutzerprofil) in den Umgebungsvariablen
bzw. Repository-Secrets `EUMETSAT_CONSUMER_KEY` und `EUMETSAT_CONSUMER_SECRET`.
Der Data Tailor schneidet den Wolkentyp auf Südtirol zu (etwa 70 kB statt 17 MB je
Bild); das sichtbare Bild bei Tag kommt ohne Anmeldung vom WMS von EUMETView, und
zwar erst eine Stunde nach der Aufnahme: Level-1-Daten von FCI sind laut EUMETSAT
Data Policy erst ab dieser Verzögerung frei (CC BY 4.0), der Wolkentyp sofort.
Ohne Zugang fehlt nur diese Ebene.

`prepare_geo.py` braucht die sechs Copernicus-DEM-Kacheln N46/N47 × E010–E012
(`https://copernicus-dem-30m.s3.amazonaws.com/`) und die Provinzgrenzen aus
`openpolis/geojson-italy`; das Ergebnis liegt bereits in `data/geo/`.

## Daten

Die API liefert 10-Minuten-Werte bis mindestens 2015 zurück; sie ist das
Archiv der Rohdaten. Gespeichert wird nur, was wir daraus machen:

- **Rollendes Fenster:** Rohdaten der letzten 96 Stunden und die Karten liegen
  im Actions-Cache. Geht er verloren, holt der nächste Lauf das Fenster neu.
- **Archiv:** Der Branch `data` hält die Stunden- und Tageswerte seit Januar 2015,
  zusammen etwa 14 MB pro Jahr:
  - `hourly/JJJJ/MM/JJJJ-MM-TT.parquet` (Station, Zeit, Größe, Wert, Zahl verworfener
    Rohwerte) und `daily/JJJJ/JJJJ-MM-TT.parquet` (Extreme, Summen, Mittel je Station):
    ein Tag, so wie der tägliche Lauf ihn schreibt;
  - `hourly/JJJJ-MM.parquet` und `daily/JJJJ-MM.parquet`: ein ganzer Monat. Ist ein Monat
    vorbei, fasst der tägliche Lauf seine Tagesdateien darin zusammen; das Nachladen
    schreibt gleich Monatsdateien. Gibt es für einen Tag beide, gilt die Tagesdatei.
    Bei einem Monat Tageswerten ist die Monatsdatei 7× kleiner und 10× schneller gelesen
    (29 statt 205 kB), bei den Stundenwerten 3× schneller;
  - `stations.json`, `normals/` (Normalwerte) und `events.json` (Ereignisse des ganzen Archivs).

  Gelesen wird über `scripts/meteo/archive.py`; mit DuckDB z. B.
  `SELECT * FROM 'hourly/**/*.parquet' WHERE var = 'LT'` (dabei Tage, die in beiden
  Formen vorliegen, nur einmal zählen). Stationen, die es heute nicht mehr gibt, fehlen:
  Die API nennt nur die aktuellen.
- **Normalwerte:** je Station und Kalendertag aus allen Tagen ±15 Tage in den
  abgeschlossenen Jahren (jetzt 2015–2025): Mittel, Tiefst- und Höchstwert der Temperatur
  mit 10. und 90. Perzentil, Häufigkeit von Tagen ab 1 mm, mittlerer Niederschlag und
  90. Perzentil der nassen Tage. Eine Station braucht 5 Jahre mit Messungen, unter 8 gelten
  ihre Normalwerte als unsicher. Die Datei ändert sich nur, wenn ein Jahr voll ist.
- **Ereignisse:** `data/events/<slug>/hourly.json` und `event.json` liegen in
  `main`; die Karten werden beim Bau daraus gerendert.

## Workflows

- `update.yml` läuft zweimal pro Stunde (`:17`, `:47`): holt neue Messwerte,
  rechnet die letzten drei Stunden neu (späte Meldungen), rendert Ereignisse
  nur bei Änderungen, baut die Seite und veröffentlicht sie auf GitHub Pages.
  Weil GitHub geplante Läufe hier nur alle paar Stunden startet, stößt jeder
  Lauf den nächsten selbst an (Job `next`: wartet bis `:17` oder `:47`, dann
  `workflow_dispatch`); der Zeitplan startet die Kette nur neu, wenn sie
  gerissen ist. Anhalten: laufenden Workflow abbrechen oder die
  Repository-Variable `SELF_TIMER` auf `off` setzen. Schlagen Läufe fehl,
  öffnet er ein Issue und schließt es beim nächsten Erfolg. Die Startzeiten der letzten
  Läufe (`gh run list`) ergeben die Angabe „Aktualisierung“ unter der Methode: Läufe in
  24 Stunden, mittlerer Abstand, längste Pause.
- `freeze.yml` archiviert täglich um 01:23 UTC auf `data`, und zwar alle Tage
  seit dem neuesten archivierten bis gestern (höchstens 30). Weil GitHub
  geplante Läufe hier oft stundenlang verzögert oder auslässt, holt so der
  nächste Lauf nach, was fehlt. Danach fasst er beendete Monate zusammen und rechnet
  Normalwerte und Ereignisse über das ganze Archiv neu. Manuell: ein Tag (`date`) oder
  das Nachladen ab `from` (bis `to` oder gestern): Monat für Monat, vom neuesten zum
  ältesten, eine Anfrage pro Station, Sensor und Monat, Push alle sechs Monate. Nach
  `budget` Minuten (Standard 270) beginnt der Job keinen Monat mehr; mit `chain` startet er
  dann den nächsten Job. Was schon da ist, wird übersprungen, ein Abbruch kostet also
  höchstens die Monate seit dem letzten Push. 2015 bis Juli 2026 dauerten mit
  gzip-komprimierten Antworten 3,7 Stunden. Mit `recheck` wendet der Lauf die Prüfung von
  Böen, Schneehöhe samt aperem Zustand und Temperatur (siehe Methode) auf das ganze Archiv an,
  ohne die API erneut abzufragen (`scripts/recheck.py`). Was eine Prüfung auf 0 cm gesetzt hat, holt
  die nächste nicht zurück; mit `restore` beginnt der recheck bei den Stunden- und Tageswerten eines
  früheren Stands von `data` (Commit), neuere Tage bleiben. Täglich prüft er Böen, Schneehöhe und
  Temperatur der Tage des laufenden Monats gemeinsam, denn die Temperaturprüfung braucht mehr als den
  einen neuen Tag.

## Archiv und Stationen

`build_archive.py` liest den Branch `data` und baut daraus

- `/archiv/`: die letzten 90 Tage als Kalender, jede mit eigener Seite:
  Karten der höchsten und tiefsten Temperatur, der Niederschlagssumme und des
  Tagesmittels gegenüber normal, wärmste, kälteste, nasseste Station, stärkste Böe,
  meiste Sonne; Abweichung im Landesmittel und Einordnung gegenüber allen Jahren;
- `/stationen/`: alle Wetterstationen auf einer Karte und als Tabelle (mit den Jahren
  hinter ihren Normalwerten), jede mit eigener Seite: Verläufe der letzten 7 Tage
  (Archiv plus laufendes Fenster), Windrose, Tageswerte der letzten 30 Tage mit
  Normalband, Niederschlag gegenüber normal und bemerkenswerte Tage.
- `/stationen/kenntage/`: Tropennächte, Hitze-, Frost- und Eistage je Station und Jahr.

**Kenntage** (`climate.KENNTAGE`), nach Deutschem Wetterdienst und MeteoSchweiz aus Tiefst- und
Höchstwert des Ortstages (0–24 Uhr): Tropennacht (Tiefstwert ≥ 20 °C), Hitzetag (Höchstwert ≥ 30 °C),
Frosttag (Tiefstwert < 0 °C), Eistag (Höchstwert < 0 °C). Eine Tropennacht zählt so zu dem Tag, an dem
der Tiefstwert lag. Ein Jahr zählt nur mit mindestens 80 % der Tage, das Mittel (Bezugszeitraum der
Normalwerte) braucht fünf solche Jahre; das laufende Jahr wird mit dem Mittel bis zum selben Kalendertag
verglichen. Gerechnet wird im Kartenlauf aus den Tageswerten, die `build_archive.py` ohnehin liest (etwa
0,1 s). Die Stationsseite zeigt das laufende Jahr und ein Diagramm je Art, der Archivtag nennt die
Stationen („Tropennacht in Salurn und Bozen“, „Eistag an 23 Stationen“), die Startseite ab 9 Uhr die
Tropennacht der letzten Nacht (seit Mitternacht nicht unter 20 °C) und Hitzetage des laufenden Tages.

Der Kartenlauf holt vom Branch `data` nur Tageswerte, Normalwerte, Ereignisse und die
Stundenwerte der letzten Monate (Sparse-Checkout, etwa 1 s) und bleibt so gleich schnell,
wie lang das Archiv auch wird.

**Anomalien und Einordnung** (`scripts/meteo/climate.py`):
- Anomaliekarte: Tagesmittel jeder Station minus ihr normales Tagesmittel, ohne
  Höhentrend interpoliert (der steckt schon im Normalwert). Für heute zeigt der
  Kartenbetrachter unter Temperatur „Gegenüber normal“: das Mittel der letzten
  24 Stunden je Station gegen ihr normales Tagesmittel, Stunde für Stunde. 24 Stunden
  enthalten immer einen ganzen Tagesgang und sind so jederzeit vergleichbar.
- Landeswerte mitteln über die Stationen mit Normalwerten. Die absolute Landestemperatur
  ist deren mittlerer Normalwert plus ihre mittlere Abweichung, damit Jahre mit weniger
  Stationen nicht wärmer oder kälter erscheinen.
- „wärmster 25. Oktober seit 2015“: Rang des Tagesmittels unter demselben Kalendertag
  aller Jahre (genannt werden die drei wärmsten und kältesten, ab 5 Jahren).
  „wärmster/kältester/nassester Tag seit …“: der letzte frühere Tag mit mindestens so
  hohem Höchstwert (bzw. so tiefem Tiefstwert, so viel Niederschlag), wenn er mehr als
  45 Tage (Niederschlag) bzw. ein Jahr (Temperatur; im Herbst wäre sonst fast jeder
  Kälteeinbruch „der kälteste Tag seit Mai“) zurückliegt; Niederschlag ab 3 mm im
  Landesmittel, 10 mm an einer Station.

Ein angeklickter Stations-Tooltip im Kartenbetrachter verlinkt auf die Stationsseite.

## Jahresrückblick

`build_year.py` baut für jedes abgeschlossene Jahr ab 2026 eine Seite (`/jahr/2026/`, `/it/anno/2026/`);
die Seite für ein neues Jahr entsteht von selbst, sobald dessen 31. Dezember archiviert ist. Sie zeigt jeden Tag
gegen Normalbereich und bisherige Spanne, Monate und Jahre im Vergleich, Karten, Spitzenwerte, Kenntage
und Ereignisse.

- **Rang:** unter den Jahren bis zum gezeigten, spätere Jahre ändern ihn nicht. Jahr oder Monat zählen mit
  Landeswerten an mindestens 90 % der Tage.
- **Temperatur:** Mittel der Tagesabweichungen der Stationen von ihrem Normalwert, wie bei den Archivtagen.
- **Niederschlag:** je Tag das Verhältnis der meldenden Stationen zu ihren eigenen Normalwerten, mal dem
  Normalwert des ganzen Netzes. So verschiebt ein verändertes Messnetz die Summe nicht; sie weicht deshalb
  leicht vom einfachen Stationsmittel der Archivtage ab.
- **Schneehöhe:** der höchste Abendwert statt des Tageshöchstwerts, denn manche Sensoren zeigen für
  Stunden zu viel (Pfelders Grünboden am 19. November 2026: von 0 auf 171 cm in drei Stunden).
- **Karten:** Stationen mit Werten an mindestens 90 % der Tage, beim Niederschlag 97 %. Sie liegen im
  Actions-Cache und werden nur neu gezeichnet, wenn sich die Zahlen dahinter ändern.

## Live-Karte

Im Live-Modus (Standard beim Öffnen der Startseite) holt der Browser die neuesten
10-Minuten-Werte von der Schnittstelle des Landeswetterdienstes und rechnet die
Temperatur-, Feuchte- und Niederschlagsfläche selbst (`web/src/lib/livefield.ts`,
gezeichnet von `livemap.ts`): Höhentrend mit Knick und Kriging der Reste wie in
`fields.py`, beim Niederschlag Kriging allein; auf dem 100-m-Raster der gerenderten
Karten. Live-Niederschlag ist die Intensität des letzten 10-Minuten-Werts (× 6, mm/h).
Die Live-Temperatur bekommt Isothermen wie die gerenderten Karten (alle 4 Grad, 0 Grad
kräftig); über der Live-Fläche zeigt der Mauszeiger, auf dem Handy ein Tippen, den Wert
und die Höhe an jeder Stelle. Das Gelände lädt schon, während die Schnittstelle
antwortet; bis die Fläche steht, bleibt die gerenderte Karte der letzten Stunde stehen.
`render_maps.py --live` legt dafür Gelände (`geo.png`: Höhe in Rot und Grün,
Landesfläche in Blau), Umriss und Orte (`overlay.png`) und die Spanne der
Reliefschattierung (`live.json`) neben die Karten. `tests/test_live_parity.py` prüft,
dass Browser und Python dieselben Werte und dieselbe Schattierung liefern. Eine offene
Seite lädt die Live-Werte alle 5 Minuten und neue Karten alle 15 Minuten nach.

## Ereignisse

`detect_events.py` prüft jede Stunde des Archivs und des laufenden Fensters am ganzen
Messnetz:
- Temperatursturz: Das Mittel der letzten 24 Stunden liegt im Median der Stationen ≥ 5 K
  unter dem der 24 Stunden davor.
- Niederschlag: ≥ 20 mm in 24 h im Mittel der Stationen.
- Sturm: Böen über dem 99,5. Perzentil der eigenen Station (mindestens 17,2 m/s) an
  ≥ 5 Stationen; Stationen mit weniger als einem Jahr Messungen zählen ab 20,8 m/s.
  Gezählt wird getrennt nach Gipfeln und Kämmen, Hängen (meist 1900–2800 m) und Tälern
  (Exposition wie bei den Windpfeilen). Zählen mindestens 3 Talstationen, heißt das
  Ereignis „Sturm bis in die Täler“, sonst „Sturm auf den Bergen“; 2015–2026 je etwa
  4 im Jahr.
- Neuschnee: ≥ 30 cm in 24 h an ≥ 3 Stationen; nicht über einen Sprung von mehr als
  30 cm in einer Stunde hinweg, der schneller ist als jeder Schneefall.
- Hitze: ≥ 32 °C an ≥ 15 Stationen.

Markierte Stunden, die weniger als einen Tag auseinanderliegen, bilden ein Ereignis
(mindestens zwei Stunden). Über das ganze Archiv läuft die Erkennung einmal täglich in
`freeze.yml` (`events.json` auf `data`, mit den Böen-Perzentilen je Station); der
Kartenlauf durchsucht nur die letzten 120 Tage und übernimmt die älteren Ereignisse.
Ergebnis in `web/src/data/detected.json`; die Seite `/ereignisse/` listet sie mit Kennzahlen
und Links auf Kartenbetrachter, Archivtage und ausgewählte Ereignisse, Archiv und Startseite
markieren sie.

Die ersten Schwellen (Böen ≥ 20,8 m/s an 3 Stationen, Stundenwert 6 K unter dem Vortag,
20 cm Neuschnee) waren auf Juli bis Oktober 2026 abgestimmt. Über 2015–2025 schlugen sie etwa
22-mal (Sturm), 16-mal (Temperatursturz) und 12-mal (Neuschnee) im Jahr an: Die Gipfelstationen
über 2800 m haben solche Böen an den meisten Wintertagen, ein Gewitter kühlt einzelne Nachmittage
ebenso stark ab, und 20 cm fallen an drei hohen Stationen in fast jeder Schneewoche. Mit den
jetzigen Regeln sind es im Jahr etwa 7 Stürme, 8 Temperaturstürze, 6 Neuschneelagen,
10 Starkniederschläge und 2 Hitzewellen, zusammen rund 22 Ereignisse (268 von 2015 bis Oktober
2026), darunter alle der ersten 90 Archivtage und Vaia im Oktober 2018.

## Sprachen

Die Seite ist zweisprachig: Deutsch an der Wurzel, Italienisch unter `/it/`
(`/it/eventi/`, `/it/archivio/`, `/it/stazioni/`, `/it/anno/`). Jede Seite verlinkt oben rechts
auf ihre Fassung in der anderen Sprache und nennt beide per `hreflang`.

- Routen und kleine Helfer in `web/src/lib/i18n.ts`; die Seiten selbst liegen als
  Ansichten mit `lang`-Eigenschaft in `web/src/views/`, die Dateien unter
  `web/src/pages/` und `web/src/pages/it/` reichen nur die Sprache durch.
- Texte des Kartenbetrachters im Wörterbuch in `web/src/lib/viewer.ts` und `MapViewer.astro`.
- Stationsnamen liefert die API in beiden Sprachen (`name_it`); die Karten selbst
  tragen beide Ortsnamen (BOZEN / Bolzano) und gelten so für beide Fassungen.
- Ereignisse: `title_it` und `summary_it` in `event.json`.

## Methode

- **Temperatur:** pro Stunde Höhentrend aus den Stationen (lineare Regression,
  bei Inversionen mit Knick, dazu ein zweiter Knick zwischen 2000 und 2800 m,
  wenn er die Gipfelstationen klar besser trifft), übertragen auf das
  100-m-Geländemodell, plus Ordinary Kriging der Residuen (exponentielles
  Variogramm, 30 km Reichweite).
- **Nebel und Hochnebel:** nur bei Tag, an den Stationen mit Sonnenscheinsensor.
  Eine Station liegt im Nebel, wenn sie zwei Stunden in Folge keine Sonne hat,
  obwohl die Sonne laut Geländemodell über ihrem Horizont steht, die Luft
  gesättigt ist (ab 95 %) und es nicht regnet, während eine mindestens 150 m
  höhere Station im Umkreis von 25 km Sonne und trockenere Luft hat und nicht
  kälter ist, als die normale Temperaturabnahme erlaubt. Die Obergrenze liegt
  zwischen der höchsten Station im Nebel und der niedrigsten sonnigen darüber.
- **Nullgradgrenze:** Gerade durch die Stationen über 2000 m (unter einer
  Talinversion), nur wenn sie darunter kreuzt durch alle über 800 m. Zu flache
  Geraden (unter 0,3 K/100 m) und Werte über 5500 m ergeben keinen Wert; über
  der höchsten Station auf 100 m gerundet.
- **Niederschlag:** Ordinary Kriging ohne Höhenbezug, Stundensummen und Summe
  über den Zeitraum. Unter 0,2 mm/h bleibt die Karte leer.
- **Wind:** keine Interpolation; Pfeile gleicher Länge an den Stationen,
  vektorielles Stundenmittel, Stärke als Farbe und Strichstärke in
  Beaufort-Klassen (`scripts/meteo/wind.py`). Stationen werden aus dem
  Geländemodell als Gipfel/Kamm, Hang oder Tal eingeordnet; Gipfelpfeile haben
  eine offene Spitze. Böen ab 17 m/s stehen als Zahl daneben, „F“ markiert
  Föhnverdacht (Nordwind, Böen, trockene Luft). Auf der Seite ist Wind eine
  SVG-Ebene über `base.webp`.

## Kartenbetrachter

Startseite und Ereignisse haben einen Betrachter (`web/src/lib/viewer.ts`) mit
einem Regler über alle Stunden, Wiedergabe, Pfeiltasten und Tooltips an den
Stationen. Reiter und Ebenen:

| Reiter | Ebenen | Karte |
|---|---|---|
| Temperatur | Stunde · Änderung in 24 h · Tiefst- und Höchstwert des Tages | Fläche |
| Niederschlag | Stunde · 24 Stunden (gleitend) · ganzer Zeitraum | Fläche |
| Feuchte | relative Feuchte (Taupunkt mit Höhentrend, mit dem Temperaturfeld verrechnet) | Fläche |
| Luftdruck | Änderung in 3 Stunden | Fläche |
| Wind | Pfeile, Böen, Föhnverdacht | nur Stationen |
| Schnee | Schneehöhe, Änderung in 24 h im Tooltip | nur Stationen |
| Sonne | Sonnenschein in der Stunde, Globalstrahlung im Tooltip | nur Stationen |

Die 24-Stunden-Größen brauchen einen Tag Vorlauf; deshalb baut der Workflow
96 Stunden Stundenwerte und zeigt 72. Gespeist wird der Betrachter aus
`maps/<set>/viewer.json` (Stationswerte je Stunde und Tag) und den Kartenbildern.
„Live“ holt die neuesten 10-Minuten-Werte für Temperatur und Wind im Browser
direkt von der API. Der Zustand steht in der URL, z. B.
`?v=wind&t=20261022T09Z#karte`; die Vorschaubilder darunter öffnen ihre Stunde
im Betrachter.
- **Prüfung:** Rohwerte außerhalb physikalischer Grenzen, einzelne Ausreißer
  und über viele Stunden eingefrorene Werte fallen heraus (`scripts/meteo/qc.py`).
  Leicht negative Schneehöhen auf aperem Boden gelten als 0 cm. Böen werden zusätzlich
  an den Stundenwerten geprüft: Sie fallen heraus über 75 m/s, über dem Dreifachen des
  Stundenmittels plus 25 m/s, oder ab 35 m/s, wenn sie mehr als doppelt so stark sind wie
  die dritthöchste Böe der Stunde im Netz. Im Archiv seit 2015 traf das 211 Stunden, alle
  Messfehler (z. B. 95 m/s bei 0,4 m/s Mittelwind, oder Campill Kreuzkofeljoch, das im
  Winter 2021/22 wochenlang 80–95 m/s meldete); die stärkste verbliebene Böe sind 53 m/s
  auf der Schöntaufspitze im Februar 2020.
  Die Schneehöhe wird ebenso an den Stundenwerten geprüft. Heraus fallen Werte über 600 cm
  und Ausreißer: bis zu drei Stunden, die um mindestens 20 cm über oder unter den Stunden
  davor und danach liegen. Neuschnee bleibt liegen und setzt sich langsam; er kommt und geht
  nicht binnen Stunden (Seiser Alm Zallinger während Vaia: 0, 0, 0, 123, 0, 0, 0 cm bei
  Regen). Ein Anstieg um mehr als 30 cm in einer Stunde bei +3 °C oder wärmer gilt als
  Fehler, bis die Werte auf die alte Höhe zurückfallen, denn bei Plusgraden entsteht keine
  Schneedecke so schnell (Seiser Alm: 218 cm im Juli bei +12 °C). Bei Frost bleibt ein
  solcher Sprung stehen, weil sich nicht sagen lässt, welche Seite stimmt: Ein Sensor, der
  nach einem Ausfall wieder misst, springt genauso. Im Archiv traf das 2786 Stunden. Kein
  Neuschnee-Ereignis fiel weg, die größte Menge bleibt 111 cm in 24 Stunden an der
  Teufelsegg im November 2019.
  Einige Sensoren auf Almwiesen um 2000 m messen im Sommer das Gras: 10–60 cm, die bei Wärme
  wachsen (Schnals Finail: 37 cm im Median von Juli und August). Deshalb führt jede Station
  einen Zustand „aper“. Aper wird sie, wenn 48 Stunden lang alle Werte höchstens 5 cm zeigen,
  oder höchstens 10 cm bei einem Mittel von +3 °C oder mehr (manche Sensoren zeigen auf aperem
  Boden 6–10 cm, etwa einen Stein). Solange sie aper ist, gilt jeder Wert als 0 cm. Schnee
  zählt erst wieder, wenn drei Stunden in Folge mindestens 5 cm über dem höchsten Wert der
  24 Stunden davor liegen und es in der ersten davon höchstens +2 °C hat; Gras wächst nicht um
  5 cm in wenigen Stunden und nicht in der Kälte. Die 24 Stunden enden 6 Stunden vorher und
  nicht nach der letzten Stunde über +2 °C, damit auch Schnee, der langsam fällt, heraussticht;
  ab den Stunden davor, die schon darüber liegen und kalt sind, zählt der Schneefall. Schnee,
  der auf hohes Gras fällt, drückt es nieder und wächst oft nicht darüber hinaus (Proveis
  Samerberg im September 2024: die Werte fallen von 20–40 cm Gras auf glatte 14 cm). Er zählt
  ebenso, wenn sechs Stunden bei höchstens +2 °C und mindestens 5 cm sich im Median um höchstens
  0,5 cm je Stunde ändern, nachdem die 24 Stunden davor um mindestens 2 cm sprangen: Eine
  Schneedecke liegt still (im Winter 0,2–0,4 cm je Stunde), Gras nicht (1–4 cm). Schnee, der
  auf aperen Boden fiel, ist wieder weg, wenn die Werte 24 Stunden lang bei einem Mittel von
  +7 °C oder mehr um mindestens 2 cm springen und nicht unter die 24 Stunden davor sinken, wie
  es schmelzender Schnee täte; danach ist die Station wieder aper. Im Archiv wurden so 704 294
  Stundenwerte zu 0 cm, 145 749 davon zeigten 10 cm oder mehr. Der Anteil der Juli- und
  Augustwerte mit mindestens 10 cm sank an den zehn Wiesenstationen von 48 auf 0,2 %. Kein
  Neuschnee-Ereignis fiel weg; zwei kamen hinzu (12. September 2024 und 15. Mai 2026), weil die
  Zunahme nun ab 0 cm zählt statt ab dem Gras. Nicht erfasst bleibt Schnee auf Gras, der weder
  über die Halme wächst noch still liegt (Schnals Finail am 8. September 2019, bis 31 cm).
  Die Temperatur wird an den Stundenwerten gegen den Höhentrend derselben Stunde geprüft (wie
  in den Karten, mit Knick). Heraus fallen einzelne Stunden mehr als 15 K über oder unter dem
  Trend; Strecken von mindestens 24 Stunden mehr als 8 K oder 72 Stunden mehr als 6 K darüber,
  samt den Stunden davor und danach, solange es mehr als 5 K sind; 24 Stunden mehr als 12 K
  darunter; und 24 Stunden, in denen sich der Wert um höchstens 0,2 K bewegt, außer um 0 °C,
  wo schmelzender Schnee die Luft hält. Echte Abweichungen bleiben darunter: Kaltluftseen
  liegen bis zu 12 K unter dem Trend, für höchstens 12 Stunden am Stück (Pfitsch St. Jakob im
  Januar 2017: −18 °C, Vals −5 °C), ein durchbrechender Föhn hebt Schlanders binnen einer
  Stunde um 12 K. Im Archiv traf das 6789 Stunden an 27 Stationen, vor allem Signalgipfel
  Wilder Freiger (−40 °C im Juni 2020), Prettau Lengspitze auf 3105 m (20 bis 37 °C im Sommer
  2022, 32 Tropennächte), Sarnthein (im Herbst 2015 bis 10 K über den Nachbarn) und Pfunders
  Dannelspitz. Der höchste Tageshöchstwert im Archiv ist danach 39,6 °C in St. Martin in
  Passeier am 27. Juni 2019 statt 42,4 °C auf dem Zaufenkofel, der tiefste Tiefstwert −31,9 °C an
  der Grawand im Februar 2018 statt −45 °C. Nicht erfasst ist die Überhitzung schlecht
  belüfteter Hütten in der Mittagssonne (Sarnthein 39,2 °C am 9. August 2015 bei 32,9 °C in
  Bozen, Rittner Horn im Frühjahr 2019): Sie gleicht einem durchbrechenden Föhn.

## Daten und Lizenzen

- Messdaten: Landeswetterdienst Südtirol, Open Data (CC0),
  `https://geoservices.buergernetz.bz.it/services/meteo/v1/`.
  Die frühere Adresse `daten.buergernetz.bz.it/services/meteo/v1` ist abgeschaltet.
- Geländemodell: Copernicus DEM GLO-30, © DLR e.V. 2010–2014 und © Airbus
  Defence and Space GmbH 2014–2018, bereitgestellt im Rahmen des Copernicus-Programms.
- Landesgrenze: ISTAT über openpolis/geojson-italy, CC BY 4.0.
- Schriften: Newsreader und IBM Plex Sans Condensed, SIL Open Font License (`assets/fonts/`).
