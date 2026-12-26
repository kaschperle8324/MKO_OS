# mko-dashboard – Haus-Anzeige auf dem zweiten Bildschirm

Version 0.2.0 · Teil von MKO OS · Lizenz GPL-3.0

Die Haus-Anzeige zeigt die Werte von Heizung und PV-Anlage live aus Home
Assistant als Vollbild auf dem 4:3-Bildschirm. Sie liegt **hinter allen
Fenstern**, wirkt also wie ein lebendes Hintergrundbild: Ein Fenster, das du
auf diesen Bildschirm ziehst, liegt darüber. Ein- und ausschalten kannst du sie
jederzeit.

## Was angezeigt wird

**Kacheln oben:** PV-Erzeugung, Hausverbrauch, Netz, Batterie, Wärmepumpe und Strompreis, jeweils mit aktuellem Wert,
Tageswert und kleinem Verlauf.

**Diagramme:** Leistung (PV, Haus, Netz) und Temperaturen (Vorlauf, Warmwasser, Außen) der letzten 24 Stunden.

**Wertelisten:**

| Liste | Inhalt |
|---|---|
| PV-Anlage | Dach mit beiden Strings, Terrasse, Prognose heute und morgen, Gesamtertrag |
| Batterie | geladen und entladen, geplante Netzladung, Spannung, Temperatur, Zellen, Gesundheit |
| Netz und Kosten | Bezug, Einspeisung und Kosten für Tag, Monat und Jahr, Durchschnittspreis |
| Haushalt | Autarkie, Phasen, Notstrom-Ausgang, Netzfrequenz, Monats- und Jahresverbrauch |
| Wärmepumpe | Verdichterleistung, Starts, Heizstab, Luft- und Heißgastemperatur, Laufzeiten |
| Heizkreis und Warmwasser | Raum, Vorlauf, Rücklauf, Warmwasser, Heizkurve, Anlagendruck (rot unter 1,2 bar) |
| Heizenergie | Strom, Wärme und Arbeitszahl für Tag und Monat |
| Größte Verbraucher | Geräte aus dem Energie-Dashboard von Home Assistant, nach Leistung sortiert |

In der Kopfzeile stehen Uhrzeit, Datum, Außentemperatur, Betriebsart der Heizung und der Netzstatus. Störungen von
Wechselrichter oder Batterie erscheinen dort rot.

Die Werte kommen per WebSocket von Home Assistant und werden
höchstens einmal pro Sekunde neu gezeichnet. Reißt die Verbindung ab, erscheint ein Hinweis, und die Anzeige
verbindet sich selbst neu.

## Ein- und ausschalten

- Klick auf das Symbol im Systemabschnitt der Taskleiste
- Super+Umschalt+H
- `mko-dashboard on` / `off` / `toggle`

Ob die Anzeige an oder aus ist, bleibt auch nach einem Neustart erhalten. Bei nur einem angeschlossenen Bildschirm belegt sie ihn nicht von selbst; dann im Menü „Bildschirm“ gezielt auswählen. Im
Menü des Symbols kannst du außerdem den Bildschirm wählen (Standard: der
Bildschirm mit 4:3-Seitenverhältnis), die Anzeige in den Vordergrund holen und
die Kacheln bearbeiten.

## Einrichtung

```sh
sudo apt install ./mko-dashboard_0.2.0_all.deb
```

Beim ersten Start fragt die Anzeige nach der Adresse von Home Assistant und nach
einem langlebigen Zugangstoken. Das Token erstellst du in Home Assistant unter
Profil → Sicherheit → Langlebige Zugangstoken. Es wird im KDE-Schlüsselbund
gespeichert. Danach startet die Anzeige bei jeder Anmeldung von selbst.

## Kacheln anpassen

Menü des Symbols → „Werte und Kacheln bearbeiten …“ öffnet
`~/.config/mko-os/dashboard-layout.toml`. Nach dem Speichern übernimmt die
Anzeige die Änderungen sofort. Es gibt Kacheln (`tile`), Diagramme (`chart`) und
Wertelisten (`panel`); ihr Aufbau steht am Anfang der Datei. In den Texten stehen Platzhalter mit Entitäten und Grundrechenarten:

```toml
[[section.tile]]
title = "PV-Erzeugung"
value = "{sensor.pv_power + sensor.pv_anlage_terrasse_gesamtleistung|power}"
sub   = "Heute {sensor.pv_anlagen_tages_gesamt_produktion|num:1} kWh"
spark = "sensor.pv_power + sensor.pv_anlage_terrasse_gesamtleistung"
color = "#f6c344"
```

| Filter | Wirkung |
|---|---|
| `power` / `abspower` | Watt automatisch als W oder kW (mit oder ohne Vorzeichen) |
| `num:1` | Zahl mit Nachkommastellen |
| `sign:A:B` | Text je nach Vorzeichen |
| `flow:A:B` | Text und Leistung zusammen |
| `map:X=Y,…` | Zustände übersetzen |

Die Datei entsteht erst beim Bearbeiten. Solange es sie nicht gibt, gilt die mitgelieferte Anzeige, die mit Updates
aktuell bleibt. Zurück zur mitgelieferten Anzeige: Datei löschen und neu anmelden.

Zusätzliche Felder einer Kachel:

| Feld | Wirkung |
|---|---|
| `badge` | Etikett rechts oben |
| `gauge` | Balken von 0 bis 100 |
| `alert` | Bedingung, bei der die Kachel rot wird |
| `spark_hours` | Länge des Verlaufs in Stunden |
| `span` | Breite der Kachel in Spalten |

Hinweis: `sensor.stromleser_e320_power_in_ha` meldet in Home Assistant die
Einheit „kW“, liefert aber Watt. Die Anzeige rechnet deshalb direkt mit Watt.

## Einstellungen

`~/.config/mko-os/dashboard.toml`

```toml
url = "http://homeassistant.local:8123"
verify_tls = true
screen = "auto"        # oder Name aus `mko-dashboard screens`, z. B. "DP-2"
on_top = false         # true: über allen Fenstern statt dahinter
night = ""             # z. B. "23:00-06:00": nachts abgedunkelt
night_dim = 85         # Prozent
pixel_shift = true     # alle 5 Minuten 1–2 Pixel verschieben (schont den Bildschirm)
```

## Entwicklung

```sh
python3 tests/mock_ha.py 8123 &      # Home-Assistant-Nachbau
QT_QPA_PLATFORM=offscreen python3 tests/ui_check.py
packaging/build-deb.sh
```

## Änderungen

- **0.2.0** – Kompaktere, modernere Anzeige: kleine Kacheln, Diagramme über 24 Stunden und Wertelisten mit allen Werten
  zu PV, Strom und Heizung; größte Verbraucher aus dem Energie-Dashboard. Eine Layout-Datei aus 0.1.0 wird einmalig als
  `dashboard-layout.alt.toml` gesichert und durch die neue Anzeige ersetzt.
- **0.1.0** – Erste Fassung: Live-Anzeige von Heizung und PV-Anlage, automatische Wahl des 4:3-Bildschirms,
  Ebene hinter allen Fenstern, Ein-/Ausschalter, anpassbare Kacheln, Nachtabdunklung.
