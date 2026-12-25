# Spezifikation: Dunkles Design

Stand: 2026-12-26. Umgesetzt und mit dem dunklen Design der IDE verglichen.

## 1. Ziel

Alle Ansichten (Einzelblock, Netzwerk, Anwendung, Ressource, Systemkonfiguration, ECC) lassen sich hell oder dunkel zeichnen, in Python und JavaScript mit denselben Farben.

| `--theme` | Ergebnis |
|---|---|
| `light` | Standard. Das Bild ändert sich nicht |
| `dark` | immer dunkel |
| `auto` | ein SVG, das der Hell/Dunkel-Einstellung des Betrachters folgt. Programme ohne Unterstützung dafür zeigen es hell |

### Nicht enthalten

- Eigene Farben über die Kommandozeile oder die INI-Datei.
- Umfärben der Farben aus `.sys`-Dateien.
- Änderungen an den drei Bildern der README.

## 2. Aufbau

Die Umfärbung arbeitet auf dem fertigen SVG, wie `--embed-font`. Jede helle Farbe hat einen festen dunklen Gegenwert. Die Zeichenlogik bleibt unverändert.

| Datei | Aufgabe |
|---|---|
| `iec61499_theme.py` / `.js` | Farbtabelle `DARK` und `apply_theme` / `applyTheme` |
| alle Konverter | Option `--theme`, Kennzeichnung fester Farben |
| Testseiten | Auswahl des Designs |
| `tests/test_theme.py` | Prüfungen für beide Sprachen |

Einzelblock- und Netzwerk-Konverter laden das Modul nur bei `dark` und `auto`. Ohne diese Option funktionieren sie weiter als einzelne Datei.

### Feste Farben

`data-theme="fixed"` kennzeichnet Elemente, deren Farbe in beiden Designs gleich bleibt:

- Farben aus der Datei: Geräte, Segmente, Verbindungslinien der Systemkonfiguration, Zuordnungsbalken,
- alles, was auf einer solchen Farbe steht: Namen, Trennlinien, Anschlussdreiecke in Geräten,
- Buchstaben in den Typ-Symbolen und Nummern im ECC. Ihr Untergrund bleibt hell.

Das Attribut steht auch im hellen SVG. Es ist nicht sichtbar.

### `auto`

Die hellen Farben bleiben als Attribute stehen. Ein `<style>` mit `@media (prefers-color-scheme: dark)` überschreibt sie. Die Regeln gelten nur innerhalb des SVGs (`.auto-theme`), damit sie auf Webseiten nichts anderes umfärben.

### Hintergrund

Der Einzelblock hat hell keinen Hintergrund. Dunkel bekommt jedes SVG einen, sonst wäre die helle Schrift auf einer weißen Seite unlesbar.

## 3. Farben

Grundlage sind die CSS-Dateien des dunklen Designs der 4diac IDE (`dark_fordiac_connections.css`, `dark_ecc_colors.css`, `dark_if_colors.css`).

| Rolle | Farbe | Herkunft |
|---|---|---|
| Hintergrund, Kopfzeile | `#25262B` | IDE (`PageCommentBackgroundColor`) |
| Block | `#262E38` | IDE |
| Schrift | `#CDDCEB` | IDE (`TypeNameColor`) |
| Seitenleisten | `#2D4155` | IDE |
| With-Linien, With-Kästchen | `#647364`, `#829182` | IDE |
| ECC | Werte aus `dark_ecc_colors.css` | IDE |
| Umrandung | `#8C959F` | eigene Wahl |
| Raster | `#454A52` | eigene Wahl |

### Anschlüsse und Verbindungen: bewusste Abweichung von der IDE

Die Farben der IDE leuchten neben den grauen Umrandungen zu stark. Hier behalten sie ihren Farbton, sind aber etwa gleich hell und weniger gesättigt (OKLCH: Helligkeit 0,68, Buntheit höchstens 0,095). `INT` ist dunkler (0,58) und allgemeine Daten sind heller (0,73), sonst wären beide gleich blau.

| Typ | hell | IDE dunkel | hier dunkel |
|---|---|---|---|
| Ereignis | `#63B31F` | `#B5E26A` (*) | `#89A362` |
| BOOL | `#A3B08F` | `#C7D3B0` | `#929E7C` |
| Bit | `#82A3A9` | `#87A7AC` | `#7F9FA4` |
| INT | `#18519E` | `#3366CC` | `#5B7AB3` |
| REAL | `#DBB418` | `#FFD218` | `#AD9750` |
| STRING | `#BD8663` | `#C8966E` | `#BE8C65` |
| Daten | `#3366FF` | `#6699FF` | `#88A8E4` |
| Adapter | `#845DAF` | `#845DAF` | `#A589C8` |

(*) Dieser Wert steht in der CSS-Datei der IDE, wirkt dort aber nicht: Ein überzähliges Anführungszeichen in der Zeile verhindert es. Die IDE zeichnet Ereignisse auch dunkel im hellen Grün `#63B31F`.

Der innere Streifen von Doppellinien hat die Farbe des Hintergrunds.

## 4. Gleiche Farben in beiden Sprachen

Die helle Innenfarbe von Doppellinien wird berechnet. Python schneidet dabei ab, JavaScript rundet, etwa `#CCD8FF` und `#CCD9FF`. Python rundet künftig ebenfalls. Das ist die einzige Änderung an der hellen Ausgabe (höchstens 1 von 255 Stufen).

## 5. Prüfung

- Jede Farbe jeder Ansicht hat einen dunklen Gegenwert, ist fest oder gehört zu einem Symbol. Eine neue Farbe ohne Eintrag lässt den Test fehlschlagen.
- `dark` ändert nur Farben. Feste Farben und Farben aus der Datei bleiben.
- `auto` enthält unverändert die hellen Farben und für jede davon die dunkle Regel.
- Python und JavaScript liefern für dasselbe SVG dasselbe Ergebnis und berechnen dieselben Innenfarben.
- Die Prüfsummen der Netzwerkansichten bleiben gültig, wenn man die Kennzeichnung ausblendet.
- Sichtprüfung in WebKit: `auto` sieht in dunkler Umgebung aus wie `dark` und in heller wie `light`.

## 6. Vergleich mit der IDE

Verglichen am 2026-12-26 im dunklen Design: Einzelblock und ECC von `E_STOPWATCH`, dazu ein Einzelblock mit vielen Datentypen und ein Anwendungsnetzwerk. Seitenleisten und Systemkonfiguration wurden nicht verglichen.

- **ECC:** Zustände, Algorithmen, Ereignisse und Übergänge haben dieselben Farben. Die Nummern sind hier dunkel statt hell, damit sie auf dem grauen Kreis lesbar sind.
- **Blöcke:** gleiche Füllung.
- **Hintergrund:** in der IDE etwas dunkler (etwa `#202024`).
- **Schrift:** Anschlussnamen und Kommentare sind in der IDE neutral grau, nur der Typname ist bläulich hell. Hier haben alle Texte die hellere Farbe des Typnamens.
- **Doppellinien:** in der IDE innen heller, hier innen dunkel, damit sie nicht leuchten.
