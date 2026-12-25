# Spezifikation: ECC-Konverter

Stand: 2026-12-25. Design freigegeben, Umsetzung offen.

## 1. Ziel

Aus einem Basic Function Block (`.fbt`) entsteht ein SVG seines Execution Control Chart (ECC) im Stil der 4diac IDE (helles Theme). Python und JavaScript liefern dieselbe Zeichnung; Ausnahme im Funktionsumfang ist `--batch` (nur Python).

Python braucht nur die Standardbibliothek (optional Pillow), JavaScript unter Node nur `jsdom`.

### Nicht enthalten

- Quelltext der Algorithmen.
- Kommentare von Zuständen und Übergängen. Die IDE zeigt sie nur als Tooltip.
- Dunkles Theme.
- Automatisches Verschieben von Zuständen oder Bedingungen, die sich überdecken.
- Beispielbilder in der README.

## 2. Aufbau

```
.fbt → parse_ecc → Ecc (Zustände, Übergänge) → TransitionRouter → EccRenderer → SVG
```

| Datei | Aufgabe |
|---|---|
| `iec61499_ecc_to_svg.py` / `.js` | lesen, Linien berechnen, zeichnen, Kommandozeile |
| `test_iec61499_ecc_to_svg.html` | Testseite für den Browser |
| `tests/test_ecc.py`, `tests/fixtures/EccDemo.fbt` | Prüfungen für beide Sprachen |

Schrift, Textmessung, SVG-Kopf, Einstellungen und Versionsnummer kommen aus dem Netzwerk-Konverter. Dieser bleibt unverändert.

## 3. Einlesen

- Der erste `ECState` ist der Startzustand, wie in der IDE.
- Bedingungen und Ausgangsereignisse werden so gezeigt, wie sie in der Datei stehen. Adapter-Ereignisse (`Cmd.REQ`) brauchen deshalb keine Sonderbehandlung.
- Hat ein Zustand mehrere ausgehende Übergänge, bekommen sie in Dateireihenfolge die Nummern 1, 2, 3 … Ein einzelner Übergang bekommt keine Nummer.
- Verweist ein Übergang auf einen fehlenden Zustand, wird er mit einer Warnung ausgelassen.
- Ohne ECC oder ohne Zustände gibt es den Fehler `<Name> has no ECC`.

## 4. Darstellung

Schrift ist TGL 0-17, **absichtlich anders als in der IDE**. Positionen werden mit 0,15 umgerechnet. Die Zeilenhöhe `LH` beträgt 17 px bei Schriftgröße 12 und wächst mit der Schriftgröße.

### Zustände

- Die Position aus der Datei ist die linke obere Ecke des Namensfelds.
- Namensfeld: Textbreite + 12 px breit, `LH` + 6 px hoch, Schlagschatten.
- Aktionen stehen rechts daneben, eine Zeile je Aktion: links der Algorithmus, rechts das Ausgangsereignis. Leere Felder bleiben sichtbar. Alle Zeilen haben gleich breite Spalten, 1 px Abstand und links einen 4 px breiten Streifen, der 2 px unter das Namensfeld reicht.

| Element | Fläche | Text |
|---|---|---|
| Zustand | `#4678BE` | `#FFFFFF` |
| Startzustand | `#D7E1EB`, 4 px Rahmen `#4678BE` | `#32323C` |
| Streifen und Zwischenräume | `#5F91D2` | |
| Algorithmus | `#D7E1EB` | `#32323C` |
| Ausgangsereignis | `#D7EBC3` | `#2D3C23` |
| Übergang, Pfeil, Nummernkreis | `#AFB9C8` | `#32323C` |
| Bedingung | Weiß, Deckkraft 0,82 | `#465064` |

### Übergänge

Regeln aus `ECCTransitionRouter`, `ECStateConnectionAnchor` und `EdgeDirection` der IDE:

- Die Linie besteht aus zwei kubischen Bezierkurven, die sich im gespeicherten Punkt des Übergangs treffen. Dort steht mittig die Bedingung.
- Sie beginnt und endet an der Kante des Namensfelds, die in Richtung des gespeicherten Punkts liegt. Hat der Zustand Aktionen, wird statt der rechten Kante die obere oder untere benutzt.
- Mehrere Enden an einer Kante verteilen sich gleichmäßig, sortiert nach der Lage ihrer gespeicherten Punkte.
- Die Linie verlässt die Kante rechtwinklig. Länge der Anfasser: 0,3 × Abstand, höchstens 150 px; bei Schleifen 1,1 × Abstand, höchstens 150 px.
- Schleifen führen von der oberen zur unteren Kante oder umgekehrt.
- Linienbreite: 2 px. Pfeilspitze: 7 px lang, 8 px breit.

### Nummern: bewusste Abweichung von der IDE

Die IDE zeichnet die Nummernkreise direkt auf die Kante. Dort überdecken sie einander und den Zustandsnamen. Hier rutscht jeder Kreis (Radius 7 px) auf seiner Linie so weit nach außen, bis er Zustände, Bedingungen, Pfeile und andere Nummern nicht mehr berührt. Gibt es bis zur Bedingung keine freie Stelle, zählt nur noch, dass er keinen Zustand verdeckt und möglichst weit von den anderen Nummern entfernt ist.

### Zeichenfläche

Weißer Hintergrund ohne Rahmen und Kopfzeile, 20 px Rand um alle Zustände, Linien, Bedingungen und Nummern.

## 5. Bedienung

```bash
python3 iec61499_ecc_to_svg.py input.fbt -o output.svg
python3 iec61499_ecc_to_svg.py /pfad --batch -o /ziel
node iec61499_ecc_to_svg.js input.fbt -o output.svg
```

- Weitere Optionen: `--stdout`, `--no-shadow`, `--settings`, `--font`, `--font-size`, `--version`.
- Ohne `-o` entsteht `<Name>.ecc.svg` neben der Eingabe.
- `--batch` behält die Unterordner bei, findet auch `.FBT` und überspringt Bausteine ohne ECC ohne Meldung.
- Fehler gehen nach stderr und führen zu Exit-Code 1. Im Ordnerbetrieb laufen die übrigen Dateien weiter.
- Browser: `convertEccToSvg(xml, { showShadow, settings })`.

## 6. Prüfung

- Dieselben Prüfungen laufen für Python und JavaScript: Positionen, Startzustand, Aktionen, Adapter-Ereignisse, Kurven, Kanten, Schleifen, Nummern, Zeichenfläche, Fehlerfälle.
- Die Zeichnung beider Sprachen ist bei fester Zeichenbreite byte-identisch. Koordinaten werden dafür in beiden Sprachen gleich auf zwei Stellen gerundet.
- Alle Standardbausteine mit ECC werden einmal lokal in beiden Sprachen verglichen.
- Abgleich mit der laufenden IDE an `E_CTUD`, `E_STOPWATCH` (Schleife) und `E_DEMUX`. Verglichen werden Farben, Kanten, Reihenfolge und Kurvenform, nicht Textbreiten und Nummernplätze. Liegt ein gespeicherter Punkt fast auf der Diagonale des Namensfelds, kann die Linie wegen der anderen Schriftmaße an der Nachbarkante enden (in `E_DEMUX` bei `State_4` → `START` und `State` → `State_4`, in `E_STOPWATCH` bei `Trig` → `STOP`). Mit den Schriftmaßen der IDE gerechnet, stimmen die Kanten aller 28 Übergänge überein.
