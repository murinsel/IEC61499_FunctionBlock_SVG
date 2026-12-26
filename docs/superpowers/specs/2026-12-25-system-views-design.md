# Spezifikation: Systemansichten aus `.sys`-Dateien

Stand: 2026-12-25. Design freigegeben, Umsetzung offen.

## 1. Ziel

Aus einer IEC-61499-Systemdatei (`.sys`) entstehen drei Arten von SVGs im Stil der 4diac IDE (helles Theme):

| Ansicht | Inhalt | Anzahl |
|---|---|---|
| `app` | Netzwerk einer Application mit Mapping-Balken | eine je Application |
| `resource` | Netzwerk einer Resource: Typ-FBs, lokale FBs, gemappte FBs | eine je Resource |
| `sysconf` | Devices, Resources, Segmente, Links | eine je System |

Python und JavaScript erhalten denselben Funktionsumfang; Ausnahme ist `--batch` (nur Python).

### Nicht enthalten

- Aufgeklappte Sub-Apps und Gruppen. Untypisierte Sub-Apps erscheinen zugeklappt.
- Dunkles Theme.
- Graue Default-Werte an offenen Eingängen.
- Resources, die ein Device-Typ mitbringt (Firmware-Resources).

## 2. Schrift und Maßstab

Der SVG-Zeichner benutzt **absichtlich eine andere Schrift als die IDE**: TGL 0-17 (gerade) und TGL 0-16 (kursiv). Das ist eine Gestaltungsentscheidung und keine Abweichung, die zu korrigieren wäre.

- Alle neuen Elemente verwenden die vorhandenen Konstanten `FONT_FAMILY`, `FONT_FAMILY_ITALIC`, `FONT_SIZE` und die vorhandene Textmessung.
- Höhen und Breiten werden aus TGL-Maßen berechnet (Zeilenhöhe `LH` = 17 px), nie aus IDE-Screenshots übernommen. Aus der IDE stammen nur schriftunabhängige Werte: Abstände, Ränder, Linienstärken, Farben.
- Canvas-Koordinaten werden wie bisher mit `SCALE = 0.15` umgerechnet. Die Referenz-IDE zeichnet wegen ihrer Schrift (Zeilenhöhe 14) mit 0,14.
- Weiße Blockfüllung und bestehende Farben bleiben.

Beim Abgleich mit der IDE zählen deshalb Struktur, Reihenfolge, Farben und Canvas-Positionen (nach Umrechnung mit 0,15/0,14), nicht aber die Größe der Zeichenfläche (Abschnitt 4). Textbreiten, Blockbreiten und Zeilenhöhen werden nicht verglichen.

## 3. Aufbau

```
.sys → SystemParser → SystemModel ─┬→ build_app_model ──────┐
                                   ├→ build_resource_model ─┴→ render_network_model → SVG
                                   └→ SystemConfigRenderer ──────────────────────────→ SVG
```

**Neu:** `iec61499_system_to_svg.py` und `.js` mit Parser, den beiden Übersetzern, `SystemConfigRenderer` und CLI, dazu `test_iec61499_system_to_svg.html`. Die JS-Datei lädt den Netzwerk-Konverter in Node per `require`, im Browser per vorherigem `<script>`. Sie ist in eine Funktion gekapselt, damit keine globalen Namen kollidieren.

**Geändert:** `iec61499_network_to_svg.py` und `.js`.

- `render_network_model(model, ...)` wird aus `convert_network_to_svg` herausgelöst (Typauflösung, Layout, Rendern).
- `FBInstance` erhält `display_name`, `mapping_color`, `is_type_fb` und `port_links` (Portname → Liste von Zielen).
- Der Renderer zeichnet Balken, Schloss und Link-Symbole, wenn diese Felder gesetzt sind.
- `_parse_system` entfällt. Eine `.sys`-Eingabe führt zu einer Fehlermeldung, die das neue Skript nennt.
- Die Netzwerk-Testseite nimmt keine `.sys`-Dateien mehr an.

Für `.fbt` und `.sub` gilt: Ragt keine Linie über den Rahmen hinaus, muss die Ausgabe **byte-identisch** bleiben. Ragt eine oben oder unten hinaus, wird auch hier der Rahmen samt Seitenleisten erweitert. Eine Messung über 59 vorhandene Dateien ergab keinen solchen Fall.

Vergleichsstand sind die Konverter **nach** zwei gewünschten Korrekturen am Blockbild:

- Das Typkürzel (`Si`, `B`, `C`, …) steht als Ganzes mittig im Symbol. Es wird über seine linke Kante platziert, weil macOS zentrierten Text um 1 px nach rechts versetzt.
- Blöcke ohne Daten- und Adapterports, etwa `E_RESTART`, erhalten einen 10 px höheren Unterteil. Der Farbbalken passt dort genauso hinein wie bei anderen Blöcken.

### SystemModel

- `System`: Name, Kommentar, Applications, Devices, Segmente, Links, Mappings
- `Application`: Name, Kommentar, Netzwerk
- `Device`: Name, Typ, x, y, Farbe, Parameter, Resources
- `Resource`: Name, Typ, Kommentar, Netzwerk
- `Segment`: Name, Typ, x, y, Breite (`dx1`), Farbe
- `Link`: Segmentname, Devicename (`CommResource`)
- `Mapping`: `From` = `App.FB`; `To` = `Device.Resource`, weitere Bestandteile werden ignoriert

Farben stehen als `"R,G,B"` im Attribut `Color`. Fehlt es oder ist es ungültig, gilt `#A0A0A0`.

## 4. App-Ansicht

- Instanzen und Verbindungen stammen aus dem `SubAppNetwork` genau einer Application. Seitenleisten gibt es nicht.
- Gemappte FBs und Sub-Apps erhalten unten im Block einen 7 px hohen Balken über die volle Blockbreite in der Farbe des Devices. Der Block wird um 7 px höher; Port-Positionen ändern sich nicht. Nicht gemappte Instanzen bleiben unverändert.
- Nennt das Mapping-Ziel ein Segment statt eines Devices, gilt die Segmentfarbe.
- Untypisierte Sub-Apps beziehen ihre Schnittstelle aus der eigenen `SubAppInterfaceList`.

### Rahmen und Kopfzeile (App und Resource)

- **Nichts ragt über die Zeichenfläche hinaus.** Hier weichen wir bewusst von der IDE ab: Sie lässt Linien oben und unten überstehen, ohne die Fläche zu erweitern.
- Der Rahmen umschließt auf allen vier Seiten alle Blöcke, Instanznamen, Parameterwerte, Link-Symbole und Verbindungslinien, mit mindestens 20 px Abstand. Oben zählt der Abstand ab der Unterkante der Kopfzeile, damit keine Linie durch sie läuft.
- Berechnet wird zuerst der Rahmen wie bisher (vertikaler Abstand 117 px zu den Blöcken, Mindestgröße). Reicht er auf einer Seite nicht, wird nur diese Seite erweitert. Blöcke und Linien werden dabei nicht verschoben.
- Die Linien müssen dafür vor dem Rahmen geroutet werden.
- Ein zu langer Text der Kopfzeile wird mit `…` gekürzt.
- Die Kopfzeile zeigt den Pfad, bei vorhandenem Kommentar gefolgt von ` - Kommentar`: `System.App` bzw. `System.Device.Resource`.

## 5. Resource-Ansicht

### Instanzen

1. FBs aus dem Resource-Typ (`.res`), etwa `START`: mit Schloss-Symbol links vom Namen, ohne Balken.
2. Lokale FBs aus dem `FBNetwork` der Resource: ohne Balken.
3. Alle auf die Resource gemappten FBs und Sub-Apps: Position, Typ und Parameter aus der App, Balken in Device-Farbe.

Namen können mehrfach vorkommen, etwa ein lokaler `CMD_HANDLER` neben einem gemappten. Gemappte Instanzen tragen deshalb intern den Schlüssel `App/FB`; `/` ist in IEC-Bezeichnern nicht erlaubt. Angezeigt und gemessen wird immer `display_name`.

### Verbindungen

1. Verbindungen aus dem Resource-Typ.
2. Verbindungen aus dem `FBNetwork` der Resource. Endpunkte der Form `App.FB.Port` werden auf `App/FB.Port` umgeschrieben.
3. App-Verbindungen, deren beide Enden auf diese Resource gemappt sind, samt `dx1`, `dx2` und `dy`.

Sind beide Enden gemappt, aber auf verschiedene Resources, entfällt die Linie und am hiesigen Port steht ein Link-Symbol. Ist ein Ende nicht gemappt, entfällt die Verbindung ersatzlos.

### Link-Symbol

- 16 × 16 px, als Vektorgrafik gezeichnet, ohne eingebettete IDE-Bilder.
- Eingang: linke Kante 20 px links vom Block. Ausgang: 1 px rechts vom Block. Vertikal auf Port-Mitte.
- `<title>` nennt je Zeile ein Ziel: `Device.Resource.FB.Port`.
- Ein Symbol je Port, auch bei mehreren Zielen. Es darf zusätzlich zu einer lokalen Verbindung am selben Port stehen.

## 6. System-Konfiguration

`LH` = 17 px. Rahmen und Kopfzeile (`System`) wie in Abschnitt 4.

### Segment

- Position aus x/y, Breite `dx1 × SCALE`, Höhe `LH + 12`, Eckenradius 6, Füllung in Segmentfarbe, Schatten wie bei FBs.
- Mittig: Name fett, ` : `, Typ kursiv. Typnamen erscheinen überall ohne Namespace.

### Device

Die Position aus x/y ist die linke obere Ecke **des Namens**, der Kasten beginnt `LH` darunter.

| Abschnitt | Höhe | Inhalt |
|---|---|---|
| Name | `LH` | fett, zentriert, über dem Kasten |
| Typ | `LH + 10`, dann 1 px Trennlinie | kursiv, zentriert in der oberen Zeile |
| Parameter | `LH` je Eintrag, dann 1 px Trennlinie | Port-Dreieck und Name, Wert links außerhalb |
| Resources | `LH + 4` je Eintrag | Name, ` : `, Typ kursiv; 5 px Rand |

- Breite: das Maximum aller Abschnitte. Eckenradius 3, Füllung in Device-Farbe, Schatten wie bei FBs.
- Trennlinien: Device-Farbe mit HSL-Helligkeit × 0,6, das Gegenstück zu `_lighter_color`.
- Parameter: Reihenfolge und Typ aus dem Device-Typ (`.dev`), danach weitere aus der `.sys`. Werte erscheinen wie in der Datei, also ohne ergänztes Typ-Präfix (so auch in der IDE, geändert am 2026-12-26), und werden wie bei FBs gekürzt; ohne gesetzten Wert bleibt die Beschriftung leer.

### Link

- 3 px breite Linie in Segmentfarbe.
- Der Endpunkt liegt dort, wo die Gerade von der Mitte des Devices (Kasten samt Name) zur Mitte des Segments den Rand des Devices schneidet.
- Der Start liegt senkrecht darüber oder darunter an der zugewandten Kante des Segments.
- Liegt der Endpunkt seitlich außerhalb des Segments, beginnt die Linie an dessen Seitenkante auf halber Höhe und knickt einmal rechtwinklig ab.

## 7. Bedienung

```bash
python3 iec61499_system_to_svg.py Demo.sys -o out/ --type-lib /pfad/zur/lib
python3 iec61499_system_to_svg.py Demo.sys --view resource --name PLC.RES1 -o res1.svg
python3 iec61499_system_to_svg.py /pfad --batch -o out/
node iec61499_system_to_svg.js Demo.sys -o out/ --type-lib /pfad/zur/lib
```

- `--view app|resource|sysconf|all`, Standard `all`.
- `--name` filtert exakt nach `App` oder `Device.Resource`. Ohne Treffer: Fehler mit Liste der verfügbaren Namen.
- `-o` ist ein Verzeichnis, Standard ist das der Eingabedatei. Endet es auf `.svg`, muss genau eine Ansicht ausgewählt sein. Dasselbe gilt für `--stdout`.
- `--type-lib`, `--no-shadow`, `--grid` und `--settings` wie beim Netzwerk-Konverter.

Dateinamen: `<System>.app.<App>.svg`, `<System>.res.<Device>.<Resource>.svg`, `<System>.sysconf.svg`.

Programmschnittstelle: `convert_system_to_svgs(...)` / `convertSystemToSvgs(...)` liefert eine geordnete Liste aus Ansicht, Name und SVG-Text. Die Testseite nutzt sie für ein Auswahlfeld.

## 8. Fehlerfälle

| Fall | Verhalten |
|---|---|
| Wurzelelement ist nicht `System` | Fehler, Exit-Code 1 |
| FB-Typ fehlt | Ports aus Verbindungen ableiten, wie bisher |
| `.res` fehlt | Warnung; wird `START` in Verbindungen benutzt, `E_RESTART` bei (100, 0) mit COLD, WARM, STOP annehmen |
| `.dev` fehlt | Warnung; Parameter nur aus der `.sys`, Typ `WSTRING` |
| Mapping nennt unbekannte Instanz oder Ziel | Warnung, Mapping ignorieren |
| Link nennt unbekanntes Device oder Segment | Warnung, Link ignorieren |
| Verbindungsende nicht auflösbar | Warnung, Verbindung auslassen |
| Resource ohne Inhalt | leeres Diagramm mit Rahmen und Kopfzeile |
| Batch: eine Datei schlägt fehl | melden, weitermachen, am Ende Exit-Code 1 |

Warnungen gehen nach stderr. `.res` und `.dev` erhalten einen eigenen Suchindex; bei mehreren Treffern entscheidet `packageName`, danach die höchste Version.

## 9. Tests

Das Repository hat bisher keine automatischen Tests. Neu ist `tests/` mit `unittest` aus der Standardbibliothek; JS-Tests werden per Node gestartet und übersprungen, wenn `jsdom` fehlt.

Die Testdaten werden eigens geschrieben: ein kleines System mit zwei Applications, gleichnamigen FBs, zwei Devices, drei Resources, einer Verbindung über Resource-Grenzen und einer untypisierten Sub-App, dazu eine Mini-Typbibliothek. **Projektdateien Dritter kommen nicht ins Repository.**

Geprüft wird:

1. **Regression:** `.fbt`- und `.sub`-Ausgabe ohne überstehende Linien vor und nach der Änderung byte-identisch, in beiden Sprachen.
2. **App:** ein SVG je Application, Balken nur an gemappten Instanzen, richtige Farbe.
   **Zeichenfläche:** je ein Fall mit Linien weit über, unter, links und rechts von den Blöcken (großes `dy`, `dx1`, `dx2`). Kein Element liegt außerhalb des Rahmens oder in der Kopfzeile.
3. **Resource:** Menge der Instanzen und Verbindungen, gleichnamige FBs getrennt, Schloss an `START`, Link-Symbole samt Zielen.
4. **System-Konfiguration:** Maße nach Abschnitt 6, Link-Endpunkte, Knick bei seitlicher Lage.
5. **Schrift:** Jedes `<text>` verwendet eine der beiden TGL-Schriftfamilien.
6. **Fehlerfälle** aus Abschnitt 8.
7. **Python gegen JS:** gleiche Ansichten, Elemente, Texte und Farben. Koordinaten dürfen abweichen, soweit sie von der Textmessung abhängen.

Dazu kommt ein Sichtvergleich mit der IDE an lokal vorhandenen Systemen nach den Regeln aus Abschnitt 2. Die Link-Symbole wurden bisher nur im IDE-Quellcode geprüft, nicht am Bildschirm.

## 10. Reihenfolge

1. Testgerüst und Regressionsreferenzen
2. `render_network_model` herauslösen, Parser und Datenmodell
3. App-Ansicht
4. Resource-Ansicht
5. System-Konfiguration
6. Testseite, README und CLAUDE.md

Jeder Schritt wird in Python und JavaScript abgeschlossen, bevor der nächste beginnt.
