"""Die Anzeige: Kopfzeile mit Uhr und Außentemperatur, darunter Kacheln, Diagramme und Wertelisten."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import template as T

BG = QColor("#0e1013")
TILE = QColor("#15181d")
EDGE = QColor("#23272e")
GRID = QColor("#262b33")
TEXT = QColor("#eef1f5")
DIM = QColor("#98a1ae")
ALERT = QColor("#ff5c5c")
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]


class Series:
    """Verlauf eines Ausdrucks in 10-Minuten-Schritten."""

    STEP = timedelta(minutes=10)

    def __init__(self, expr: str, hours: int):
        self.expr = expr
        self.hours = hours
        self.points: list[tuple[datetime, float]] = []

    def from_history(self, history: dict):
        ents = T.entities_in(self.expr)
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=self.hours)
        seq = {e: history.get(e, []) for e in ents}
        idx = {e: 0 for e in ents}
        cur: dict[str, str] = {}
        pts = []
        t = start
        while t <= end:
            for e in ents:
                s = seq[e]
                while idx[e] < len(s) and s[idx[e]][0] <= t:
                    cur[e] = s[idx[e]][1]
                    idx[e] += 1
            try:
                v = T.evaluate(self.expr, cur)
                if isinstance(v, (int, float)):
                    pts.append((t, float(v)))
            except (T.Missing, ValueError, ZeroDivisionError):
                pass
            t += self.STEP
        self.points = pts

    def live(self, states: dict):
        try:
            v = T.evaluate(self.expr, states)
        except (T.Missing, ValueError, ZeroDivisionError):
            return
        if not isinstance(v, (int, float)):
            return
        now = datetime.now(timezone.utc)
        if self.points and now - self.points[-1][0] < self.STEP:
            self.points[-1] = (self.points[-1][0], float(v))
        else:
            self.points.append((now, float(v)))
        cutoff = now - timedelta(hours=self.hours)
        self.points = [p for p in self.points if p[0] >= cutoff]


def nice_ticks(lo: float, hi: float, count: int = 4) -> list[float]:
    """Runde Achsenwerte, die lo und hi einschließen."""
    raw = max(hi - lo, 1e-9) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw * 0.999)
    first, last = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
    return [i * step for i in range(first, max(last, first + 1) + 1)]


class Dashboard(QWidget):
    HEAD = 46      # Maße bezogen auf 1024×768
    MARGIN = 14
    GAP = 8
    TITLE = 20

    def __init__(self, layout: dict):
        super().__init__()
        self.setWindowTitle("Haus-Anzeige")
        self.layout_cfg = layout
        self.states: dict[str, str] = {}
        self.attrs: dict[str, dict] = {}
        self.devices: list[tuple[str, str]] = []
        self.message = "Verbinde mit Home Assistant …"
        self.dim = 0.0
        self.shift = (0, 0)
        self.series: dict[tuple, Series] = {}
        for si, sec in enumerate(layout.get("section", [])):
            for ti, tile in enumerate(sec.get("tile", [])):
                if tile.get("spark"):
                    self.series[(si, "tile", ti)] = Series(tile["spark"], int(tile.get("spark_hours", 12)))
            for ci, chart in enumerate(sec.get("chart", [])):
                for li, line in enumerate(chart.get("lines", [])):
                    self.series[(si, "chart", ci, li)] = Series(line["expr"], int(chart.get("hours", 24)))
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        # Höchstens einmal pro Sekunde zeichnen, auch wenn sich viele Werte ändern
        self._dirty = True
        self._minute = -1
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self._tick)
        self.clock.start()

    def _tick(self):
        minute = datetime.now().minute
        if self._dirty or minute != self._minute:
            self._dirty, self._minute = False, minute
            self.update()

    # ------------------------------------------------------------- Daten
    def _chips(self) -> list[dict]:
        return [c if isinstance(c, dict) else {"text": c} for c in self.layout_cfg.get("header", {}).get("chips", [])]

    def entity_ids(self) -> set[str]:
        ids = T.entities_in_template(self.layout_cfg.get("header", {}).get("temperature", ""))
        for chip in self._chips():
            ids |= T.entities_in_template(chip.get("text", "")) | T.entities_in(chip.get("alert", ""))
        for sec in self.layout_cfg.get("section", []):
            for tile in sec.get("tile", []):
                for key in ("value", "sub", "badge"):
                    ids |= T.entities_in_template(tile.get(key, ""))
                for key in ("gauge", "alert"):
                    ids |= T.entities_in(tile.get(key, ""))
            for panel in sec.get("panel", []):
                for row in panel.get("rows", []):
                    ids |= T.entities_in_template(row[1])
                    if len(row) > 2:
                        ids |= T.entities_in(row[2])
        return ids | self.history_ids()

    def history_ids(self) -> set[str]:
        return {e for s in self.series.values() for e in T.entities_in(s.expr)}

    def history_hours(self) -> int:
        return max((s.hours for s in self.series.values()), default=12)

    def wants_devices(self) -> bool:
        return any(p.get("source") == "devices" for sec in self.layout_cfg.get("section", [])
                   for p in sec.get("panel", []))

    def set_states(self, states: dict, attrs: dict | None = None):
        self.states = dict(states)
        if attrs is not None:
            self.attrs = attrs
        for s in self.series.values():
            s.live(self.states)
        self._dirty = True

    def set_devices(self, devices: list):
        self.devices = list(devices)
        self._dirty = True

    def set_history(self, history: dict):
        for s in self.series.values():
            s.from_history(history)
            s.live(self.states)
        self.update()

    def set_message(self, text: str):
        self.message = text
        self.update()

    def device_loads(self) -> list[tuple[str, float]]:
        """Laufende Verbraucher (Name, Watt), größter zuerst."""
        out = []
        for name, eid in self.devices:
            try:
                watt = float(self.states.get(eid, ""))
            except ValueError:
                continue
            attrs = self.attrs.get(eid, {})
            if attrs.get("unit_of_measurement") == "kW":
                watt *= 1000
            if not math.isfinite(watt) or watt < 1:
                continue
            label = name or attrs.get("friendly_name") or eid
            for suffix in (" Leistung", " Power"):
                label = label.removesuffix(suffix)
            out.append((label, watt))
        return sorted(out, key=lambda d: -d[1])

    # ----------------------------------------------------------- Zeichnen
    def _font(self, px: float, weight=QFont.Normal) -> QFont:
        f = QFont(self.font())
        f.setPixelSize(max(8, round(px)))
        f.setWeight(weight)
        return f

    def _text(self, p: QPainter, rect: QRectF, text: str, color: QColor, font: QFont, align=Qt.AlignLeft):
        """Einzeilig, bei Platzmangel mit … gekürzt."""
        p.setPen(color)
        p.setFont(font)
        p.drawText(rect, align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width()) + 1))

    def _card(self, p: QPainter, rect: QRectF, unit: float, alert: bool = False):
        p.setPen(QPen(ALERT if alert else EDGE, (2 if alert else 1) * unit))
        p.setBrush(TILE)
        p.drawRoundedRect(rect, 10 * unit, 10 * unit)

    def _dot(self, p: QPainter, x: float, cy: float, color: QColor, unit: float):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(x + 4 * unit, cy), 4 * unit, 4 * unit)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BG)
        w, h = self.width(), self.height()
        unit = min(w / 1024, h / 768)            # Maßstab: 1024×768 als Bezug
        m, gap, title_h = self.MARGIN * unit, self.GAP * unit, self.TITLE * unit
        p.translate(*self.shift)
        self._header(p, QRectF(m, m * 0.5, w - 2 * m, self.HEAD * unit), unit)

        # Zeilen aufteilen: Höhen der Bereiche im Verhältnis auf den freien Platz verteilen
        placed, weight, titles, nrows_total = [], 0.0, 0, 0
        for si, sec in enumerate(self.layout_cfg.get("section", [])):
            cols = max(1, int(sec.get("columns", 3)))
            cells, c, r = [], 0, 0
            for kind in ("tile", "chart", "panel"):
                for i, item in enumerate(sec.get(kind, [])):
                    span = max(1, min(cols, int(item.get("span", 1))))
                    if c + span > cols:
                        c, r = 0, r + 1
                    cells.append((kind, i, item, r, c, span))
                    c += span
            if not cells:
                continue
            height = max(1.0, float(sec.get("height", 100)))
            placed.append((si, sec, cols, cells, r + 1, height))
            weight += height * (r + 1)
            nrows_total += r + 1
            titles += bool(sec.get("title"))
        top = m * 0.5 + self.HEAD * unit + gap * 0.5
        free = h - top - m - max(0, nrows_total - 1) * gap - titles * title_h
        y = top
        for si, sec, cols, cells, nrows, height in placed:
            if sec.get("title"):
                self._text(p, QRectF(m, y, w - 2 * m, title_h), sec["title"], DIM, self._font(12 * unit, QFont.DemiBold))
                y += title_h
            row_h = free * height / weight
            col_w = (w - 2 * m - (cols - 1) * gap) / cols
            for kind, i, item, r, c, span in cells:
                rect = QRectF(m + c * (col_w + gap), y + r * (row_h + gap), col_w * span + gap * (span - 1), row_h)
                if kind == "tile":
                    self._tile(p, rect, item, self.series.get((si, "tile", i)), unit)
                elif kind == "chart":
                    self._chart(p, rect, item, [self.series[(si, "chart", i, k)]
                                                for k in range(len(item.get("lines", [])))], unit)
                else:
                    self._panel(p, rect, item, unit)
            y += nrows * (row_h + gap)

        # Statuszeile
        if self.message:
            r = QRectF(0, h - 26 * unit, w, 26 * unit)
            p.fillRect(r, QColor(120, 40, 40, 235))
            self._text(p, r, self.message, TEXT, self._font(13 * unit), Qt.AlignHCenter)
        if self.dim > 0:
            p.resetTransform()
            p.fillRect(self.rect(), QColor(0, 0, 0, int(255 * self.dim)))
        p.end()

    def _header(self, p: QPainter, area: QRectF, unit: float):
        now = datetime.now()
        font = self._font(32 * unit, QFont.DemiBold)
        clock = now.strftime("%H:%M")
        self._text(p, area, clock, TEXT, font)
        x = area.left() + p.fontMetrics().horizontalAdvance(clock) + 14 * unit
        date = f"{WEEKDAYS[now.weekday()]}, {now.day}. {MONTHS[now.month - 1]}"
        self._text(p, QRectF(x, area.top(), area.width() * 0.4, area.height()), date, DIM, self._font(14 * unit))
        temp = T.render(self.layout_cfg.get("header", {}).get("temperature", ""), self.states)
        self._text(p, area, temp, TEXT, self._font(24 * unit, QFont.DemiBold), Qt.AlignRight)
        x = area.right() - p.fontMetrics().horizontalAdvance(temp) - 14 * unit
        font = self._font(12 * unit, QFont.Medium)
        for chip in reversed(self._chips()):
            alert = bool(chip.get("alert")) and T.condition(chip["alert"], self.states)
            text = T.render(chip.get("text", ""), self.states)
            if (chip.get("only_alert") and not alert) or not text or text == T.DASH:
                continue
            p.setFont(font)
            tw = p.fontMetrics().horizontalAdvance(text) + 20 * unit
            r = QRectF(x - tw, area.center().y() - 11 * unit, tw, 22 * unit)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#7a2626") if alert else EDGE)
            p.drawRoundedRect(r, 11 * unit, 11 * unit)
            self._text(p, r, text, TEXT if alert else DIM, font, Qt.AlignHCenter)
            x -= tw + 6 * unit

    def _tile(self, p: QPainter, rect: QRectF, tile: dict, series: Series | None, unit: float):
        accent = QColor(tile.get("color", "#338ced"))
        alert = bool(tile.get("alert")) and T.condition(tile["alert"], self.states)
        self._card(p, rect, unit, alert)
        k = min(unit, rect.height() / 96)        # Inhalt passt sich niedrigen Kacheln an
        inner = rect.adjusted(11 * unit, 8 * k, -11 * unit, -9 * k)

        right = inner.right()
        badge = T.render(tile.get("badge", ""), self.states).strip()
        if badge and badge != T.DASH:
            font = self._font(10.5 * k, QFont.DemiBold)
            p.setFont(font)
            bw = p.fontMetrics().horizontalAdvance(badge) + 12 * unit
            br = QRectF(right - bw, inner.top(), bw, 16 * k)
            bg = QColor(accent)
            bg.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(br, 8 * k, 8 * k)
            self._text(p, br, badge, TEXT, font, Qt.AlignHCenter)
            right = br.left() - 4 * unit
        self._dot(p, inner.left(), inner.top() + 8 * k, ALERT if alert else accent, k)
        tx = inner.left() + 13 * k
        self._text(p, QRectF(tx, inner.top(), right - tx, 16 * k), tile.get("title", ""), DIM,
                   self._font(12 * k, QFont.Medium))

        value = T.render(tile.get("value", ""), self.states)
        number, _, unit_txt = value.rpartition(" ") if " " in value and not value.split(" ")[-1][:1].isdigit() else (value, "", "")
        font = self._font(25 * k, QFont.DemiBold)
        line = QRectF(inner.left(), inner.top() + 18 * k, inner.width(), 30 * k)
        self._text(p, line, number, ALERT if alert else TEXT, font)
        if unit_txt:
            nx = p.fontMetrics().horizontalAdvance(number) + 5 * k
            self._text(p, line.adjusted(nx, 5 * k, 0, 0), unit_txt, DIM, self._font(14 * k))
        sub = T.render(tile.get("sub", ""), self.states)
        self._text(p, QRectF(inner.left(), inner.top() + 48 * k, inner.width(), 15 * k), sub, DIM, self._font(11 * k))

        foot = QRectF(inner.left(), inner.top() + 66 * k, inner.width(), inner.bottom() - inner.top() - 66 * k)
        if tile.get("gauge"):
            try:
                g = max(0.0, min(100.0, float(T.evaluate(tile["gauge"], self.states))))
            except (T.Missing, ValueError, TypeError, ZeroDivisionError):
                g = 0.0
            self._bar(p, QRectF(foot.left(), foot.bottom() - 7 * k, foot.width(), 6 * k), g / 100,
                      ALERT if alert else accent)
        elif series and foot.height() > 6 * unit:
            pts = series.points
            if len(pts) > 1:
                vals = [v for _, v in pts]
                lo, hi = min(vals + [0.0]), max(vals + [0.0])
                self._line(p, foot, series, accent, lo, hi if hi - lo > 1e-9 else lo + 1, 1.5 * unit, fill=True)

    def _bar(self, p: QPainter, bar: QRectF, share: float, color: QColor):
        radius = bar.height() / 2
        track = QColor(color)
        track.setAlpha(50)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(bar, radius, radius)
        if share > 0:
            p.setBrush(color)
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(bar.height(), bar.width() * share), bar.height()),
                              radius, radius)

    def _panel_title(self, p: QPainter, inner: QRectF, item: dict, unit: float, width: float | None = None):
        x = inner.left()
        if item.get("color"):
            self._dot(p, x, inner.top() + 9 * unit, QColor(item["color"]), unit)
            x += 14 * unit
        self._text(p, QRectF(x, inner.top(), (width or inner.width()) - (x - inner.left()), 18 * unit),
                   item.get("title", ""), TEXT, self._font(13 * unit, QFont.DemiBold))

    def _panel(self, p: QPainter, rect: QRectF, panel: dict, unit: float):
        self._card(p, rect, unit)
        inner = rect.adjusted(11 * unit, 8 * unit, -11 * unit, -6 * unit)
        self._panel_title(p, inner, panel, unit)
        body = inner.adjusted(0, 22 * unit, 0, 0)
        devices = panel.get("source") == "devices"
        if devices:
            slots = max(1, int(panel.get("limit", 8)))
            loads = self.device_loads()[:slots]
            rows = [(name, T.fmt_power(watt), False) for name, watt in loads]
            if not rows:
                self._text(p, QRectF(body.left(), body.top(), body.width(), 20 * unit),
                           "Keine Geräte im Energie-Dashboard" if not self.devices else "Zurzeit läuft nichts",
                           DIM, self._font(12 * unit))
                return
        else:
            rows = [(r[0], T.render(r[1], self.states), len(r) > 2 and T.condition(r[2], self.states))
                    for r in panel.get("rows", [])]
            slots = max(1, len(rows))
        step = min(26 * unit, body.height() / slots)
        font, bold = self._font(min(12.5 * unit, step * 0.72)), self._font(min(12.5 * unit, step * 0.72), QFont.DemiBold)
        for i, (label, value, alert) in enumerate(rows):
            line = QRectF(body.left(), body.top() + i * step, body.width(), step)
            if alert:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#7a2626"))
                p.drawRoundedRect(line.adjusted(-5 * unit, 1, 5 * unit, -1), 4 * unit, 4 * unit)
            elif i and not devices:
                p.setPen(QPen(GRID, max(1.0, 0.8 * unit)))
                p.drawLine(line.topLeft(), line.topRight())
            p.setFont(bold)
            vw = p.fontMetrics().horizontalAdvance(value)
            text = line.adjusted(0, 0, 0, -5 * unit) if devices else line
            self._text(p, text, value, TEXT, bold, Qt.AlignRight)
            self._text(p, text.adjusted(0, 0, -vw - 8 * unit, 0), label, TEXT if alert else DIM, font)
            if devices:
                self._bar(p, QRectF(line.left(), line.bottom() - 4.5 * unit, line.width(), 3 * unit),
                          loads[i][1] / loads[0][1], QColor(panel.get("color", "#338ced")))

    def _chart(self, p: QPainter, rect: QRectF, chart: dict, series: list[Series], unit: float):
        self._card(p, rect, unit)
        inner = rect.adjusted(11 * unit, 8 * unit, -11 * unit, -6 * unit)
        lines = chart.get("lines", [])
        flt, suffix = chart.get("format", "num:0"), chart.get("unit", "")

        # Legende rechts oben mit aktuellem Wert
        x = inner.right()
        font = self._font(11.5 * unit, QFont.Medium)
        for line in reversed(lines):
            now = T.render("{" + line["expr"] + "|" + flt + "}", self.states)
            text = f"{line.get('name', '')} {now}" + (f" {suffix}" if suffix and now != T.DASH else "")
            p.setFont(font)
            tw = p.fontMetrics().horizontalAdvance(text) + 2
            self._text(p, QRectF(x - tw, inner.top(), tw, 18 * unit), text, DIM, font)
            x -= tw + 13 * unit
            self._dot(p, x, inner.top() + 9 * unit, QColor(line.get("color", "#338ced")), unit)
            x -= 12 * unit
        self._panel_title(p, inner, chart, unit, width=x - inner.left())

        vals = [v for s in series for _, v in s.points]
        body = inner.adjusted(0, 26 * unit, 0, -15 * unit)
        axis = self._font(10.5 * unit)
        if not vals:
            self._text(p, body, "Noch kein Verlauf", DIM, axis, Qt.AlignHCenter)
            return
        ticks = nice_ticks(min(vals + [0.0]), max(vals + [0.0]))
        lo, hi = ticks[0], ticks[-1]
        labels = [T.apply_filter(v, flt) + (f" {suffix}" if suffix else "") for v in ticks]
        p.setFont(axis)
        lw = max(p.fontMetrics().horizontalAdvance(t) for t in labels) + 8 * unit
        plot = body.adjusted(lw, 0, 0, 0)
        for v, label in zip(ticks, labels):
            yy = plot.bottom() - plot.height() * (v - lo) / (hi - lo)
            p.setPen(QPen(DIM if v == 0 and lo < 0 else GRID, max(1.0, 0.8 * unit)))
            p.drawLine(QPointF(plot.left(), yy), QPointF(plot.right(), yy))
            self._text(p, QRectF(body.left(), yy - 8 * unit, lw - 8 * unit, 16 * unit), label, DIM, axis, Qt.AlignRight)

        # Zeitachse: volle 6 Stunden (bei kurzen Verläufen feiner)
        hours = series[0].hours
        every = 6 if hours > 12 else 3 if hours > 6 else 1
        end = datetime.now().astimezone()
        t = end.replace(minute=0, second=0, microsecond=0)
        while (end - t).total_seconds() < hours * 3600:
            if t.hour % every == 0:
                cx = plot.right() - plot.width() * (end - t).total_seconds() / (hours * 3600)
                left = min(max(cx - 25 * unit, plot.left()), plot.right() - 50 * unit)
                self._text(p, QRectF(left, plot.bottom() + 2 * unit, 50 * unit, 14 * unit), t.strftime("%H:%M"), DIM, axis,
                           Qt.AlignHCenter)
            t -= timedelta(hours=1)
        for line, s in zip(lines, series):
            self._line(p, plot, s, QColor(line.get("color", "#338ced")), lo, hi, 2 * unit)

    def _line(self, p: QPainter, area: QRectF, s: Series, color: QColor, lo: float, hi: float, width: float,
              fill: bool = False):
        now = datetime.now(timezone.utc)
        span = s.hours * 3600

        def pt(t, v):
            x = area.right() - area.width() * min(1.0, max(0.0, (now - t).total_seconds() / span))
            return QPointF(x, area.bottom() - area.height() * (v - lo) / (hi - lo))

        # Lücken im Verlauf nicht überbrücken
        runs: list[list[QPointF]] = []
        last = None
        for t, v in s.points:
            if last is None or t - last > s.STEP * 2.5:
                runs.append([])
            runs[-1].append(pt(t, v))
            last = t
        zero = area.bottom() - area.height() * (0 - lo) / (hi - lo)
        for run in runs:
            path = QPainterPath(run[0])
            for q in run[1:]:
                path.lineTo(q)
            if fill:
                shape = QPainterPath(path)
                shape.lineTo(QPointF(run[-1].x(), zero))
                shape.lineTo(QPointF(run[0].x(), zero))
                shape.closeSubpath()
                tint = QColor(color)
                tint.setAlpha(45)
                p.setPen(Qt.NoPen)
                p.setBrush(tint)
                p.drawPath(shape)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
