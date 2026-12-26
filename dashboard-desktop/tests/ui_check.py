"""Rendert die Anzeige gegen den HA-Nachbau (tests/mock_ha.py), prüft Werte und Layout, speichert Bildschirmfotos.

python3 tests/mock_ha.py 8123 &
QT_QPA_PLATFORM=offscreen python3 tests/ui_check.py [Zielordner]
"""

import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()   # eigene Einstellungen nicht anfassen

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

sys.path.insert(0, ".")
from mko_dashboard import config as C  # noqa: E402
from mko_dashboard import template as T  # noqa: E402
from mko_dashboard.ha import HAClient, power_entity  # noqa: E402
from mko_dashboard.view import Dashboard, nice_ticks  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp")
errors = []


def check(ok, text):
    print(("ok     " if ok else "FEHLER ") + text)
    if not ok:
        errors.append(text)


# Umstieg von 0.1.0: kopierte alte Vorgabe wird gesichert, die neue Anzeige gilt; eigene neue Dateien bleiben
C.CONFIG_DIR.mkdir(parents=True)
C.LAYOUT_FILE.write_text('[[section]]\ntitle = "Alt"\n', encoding="utf-8")
layout = C.load_layout()
check(layout.get("version") == 2 and not C.LAYOUT_FILE.exists(), "altes Layout wird durch die neue Vorgabe ersetzt")
check("Alt" in C.LAYOUT_BACKUP.read_text(encoding="utf-8"), "altes Layout ist gesichert")
C.LAYOUT_FILE.write_text('version = 2\n[[section]]\ntitle = "Eigen"\n', encoding="utf-8")
check(C.load_layout()["section"][0]["title"] == "Eigen", "eigenes Layout in Version 2 bleibt")
C.LAYOUT_FILE.unlink()

check(nice_ticks(-2400, 3900) == [-4000, -2000, 0, 2000, 4000], "runde Achsenwerte")
check(power_entity("sensor.heizung_total_active_energy") == "sensor.heizung_total_active_power"
      and power_entity("sensor.zaehler") == "", "Leistung zum Energiezähler")

app = QApplication([])
view = Dashboard(layout)
client = HAClient("http://127.0.0.1:8123", "testtoken", view.entity_ids(), history_ids=view.history_ids(),
                  history_hours=view.history_hours(), want_devices=view.wants_devices())
client.changed.connect(lambda: view.set_states(client.states, client.attrs))
client.devices_ready.connect(view.set_devices)
client.history_ready.connect(view.set_history)
client.connection.connect(lambda ok, t: view.set_message(t))
client.open()


def shot(name, w, h):
    view.resize(w, h)
    check(view.grab().save(str(OUT / name)), f"{name} gespeichert")


def set_state(eid, state):
    req = urllib.request.Request("http://127.0.0.1:8123/test/set", data=json.dumps({"entity_id": eid, "state": state}).encode(),
                                 headers={"Authorization": "Bearer testtoken", "Content-Type": "application/json"})
    urllib.request.urlopen(req).read()


def guarded(fn):
    def run():
        try:
            fn()
        except Exception as exc:
            errors.append(repr(exc))
            app.quit()
    return run


def normal():
    check(client.connected, "verbunden")
    missing = view.entity_ids() - set(client.states)
    check(not missing, f"alle Werte vorhanden {sorted(missing)}")
    check(all(len(s.points) > 50 for s in view.series.values()), "Verläufe geladen")
    texts = [r[1] for sec in layout["section"] for p in sec.get("panel", []) for r in p.get("rows", [])]
    texts += [t[k] for sec in layout["section"] for t in sec.get("tile", []) for k in ("value", "sub")]
    bad = [t for t in texts if set(T.render(t, client.states)) & {T.DASH, "?", "{"} and "zeitfenster" not in t]
    check(not bad, f"alle Platzhalter lösen auf {bad}")
    loads = view.device_loads()
    check([n for n, _ in loads][:1] == ["Heizung"] and "Waschmaschine" not in dict(loads)
          and "Steckdose Buero Mit Langem Namen" in dict(loads) and 15 < dict(loads)["Netzwerk"] < 50,
          f"Verbraucher sortiert, benannt, in Watt {loads}")
    shot("dash_1024x768.png", 1024, 768)
    shot("dash_1280x1024.png", 1280, 1024)
    shot("dash_1600x1200.png", 1600, 1200)
    shot("dash_1920x1080.png", 1920, 1080)
    # Warnungen testen: Druck niedrig, Störung am Wechselrichter, Netz Einspeisung
    set_state("sensor.heizung_system_water_pressure", "0.9")
    set_state("sensor.error_codes", "12")
    set_state("sensor.stromleser_e320_power_in_ha", "-2400")
    QTimer.singleShot(1000, guarded(warning))


def warning():
    check(T.condition("sensor.heizung_system_water_pressure < 1.2", client.states), "Druckwarnung aktiv")
    check(T.render("{sensor.stromleser_e320_power_in_ha|sign:Bezug:Einspeisung}", client.states) == "Einspeisung",
          "Einspeisung erkannt")
    shot("dash_warnung.png", 1280, 1024)
    app.quit()


QTimer.singleShot(3500, guarded(normal))
app.exec()
sys.exit(1 if errors else 0)
