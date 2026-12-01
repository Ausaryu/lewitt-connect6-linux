"""Widgets dessinés (Cairo) reproduisant le style visuel de Control Center :
potards noirs à couronne graduée, faders à curseur blanc, vu-mètres vert/orange/rouge, courbe d'EQ.
Tout est dessiné en vectoriel : aucune image de LEWITT n'est utilisée."""

from __future__ import annotations

import cmath
import math

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk, Pango  # noqa: E402

LIME = (0x96 / 255, 0xBE / 255, 0x0D / 255)
RED = (1.0, 0x0D / 255, 0x01 / 255)
ORANGE = (1.0, 0.6, 0.0)
GREY_TXT = (0x82 / 255,) * 3
TRACK_BG = (0x36 / 255, 0x34 / 255, 0x34 / 255)


class LinearGradient:
    def __init__(self, x0, y0, x1, y1):
        self.p, self.stops = (x0, y0, x1, y1), []

    def add_color_stop_rgb(self, off, r, g, b):
        self.stops.append((off, (r, g, b, 1.0)))


class RadialGradient(LinearGradient):
    def __init__(self, cx0, cy0, r0, cx1, cy1, r1):
        self.p, self.stops = (cx1, cy1, r1), []


_RGBA_CACHE: dict = {}


def _rgba(c):
    col = _RGBA_CACHE.get(c)
    if col is None:
        col = Gdk.RGBA()
        col.red, col.green, col.blue, col.alpha = c
        _RGBA_CACHE[c] = col
    return col


def _stops(stops):
    out = []
    for off, c in stops:
        st = Gsk.ColorStop()
        st.offset, st.color = off, _rgba(c)
        out.append(st)
    return out


class Painter:
    """Sous-ensemble de l'API Cairo, rendu par GSK (aucune dépendance à gi-cairo)."""

    def __init__(self, widget, snapshot):
        self.w, self.sn = widget, snapshot
        self.src = (1, 1, 1, 1)
        self.lw = 1.0
        self.cap = Gsk.LineCap.BUTT
        self.pb = Gsk.PathBuilder.new()
        self.has_pt = False
        self.font_size, self.bold = 9, False

    # -- état
    def set_source_rgb(self, r, g, b):
        self.src = (r, g, b, 1.0)

    def set_source_rgba(self, r, g, b, a):
        self.src = (r, g, b, a)

    def set_source(self, grad):
        self.src = grad

    def set_line_width(self, w):
        self.lw = w

    def set_line_cap(self, c):
        self.cap = Gsk.LineCap.ROUND if c == 1 else Gsk.LineCap.BUTT

    # -- chemins
    def move_to(self, x, y):
        self.pb.move_to(x, y)
        self.has_pt = True

    def line_to(self, x, y):
        if not self.has_pt:
            return self.move_to(x, y)
        self.pb.line_to(x, y)

    def new_sub_path(self):
        self.has_pt = False

    def close_path(self):
        self.pb.close()
        self.has_pt = False

    def rectangle(self, x, y, w, h):
        r = Graphene.Rect().init(x, y, w, h)
        self.pb.add_rect(r)
        self.has_pt = False

    def arc(self, cx, cy, r, a1, a2):
        if a2 < a1:
            a2 += 2 * math.pi
        n = max(4, int((a2 - a1) / (math.pi / 24)))
        for i in range(n + 1):
            a = a1 + (a2 - a1) * i / n
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if i == 0:
                self.line_to(x, y) if self.has_pt else self.move_to(x, y)
            else:
                self.line_to(x, y)

    def _take(self, keep):
        path = self.pb.to_path()
        if not keep:
            self.pb = Gsk.PathBuilder.new()
            self.has_pt = False
        else:
            self.pb = Gsk.PathBuilder.new()
            self.pb.add_path(path)
        return path

    def _paint_bounds(self, path):
        ok, b = path.get_bounds()
        return b if ok else Graphene.Rect().init(0, 0, 0, 0)

    def fill(self, keep=False):
        path = self._take(keep)
        if isinstance(self.src, LinearGradient):
            b = self._paint_bounds(path)
            self.sn.push_fill(path, Gsk.FillRule.WINDING)
            if isinstance(self.src, RadialGradient):
                cx, cy, r = self.src.p
                c = Graphene.Point().init(cx, cy)
                big = Graphene.Rect().init(cx - r * 2, cy - r * 2, r * 4, r * 4)
                self.sn.append_radial_gradient(big, c, r, r, 0, 1, _stops(self.src.stops))
            else:
                x0, y0, x1, y1 = self.src.p
                self.sn.append_linear_gradient(b, Graphene.Point().init(x0, y0), Graphene.Point().init(x1, y1),
                                               _stops(self.src.stops))
            self.sn.pop()
        else:
            self.sn.append_fill(path, Gsk.FillRule.WINDING, _rgba(self.src))

    def fill_preserve(self):
        self.fill(keep=True)

    def stroke(self, keep=False):
        path = self._take(keep)
        st = Gsk.Stroke.new(self.lw)
        st.set_line_cap(self.cap)
        col = self.src if not isinstance(self.src, LinearGradient) else (1, 1, 1, 1)
        self.sn.append_stroke(path, st, _rgba(col))

    def stroke_preserve(self):
        self.stroke(keep=True)

    # -- texte (Pango)
    def text(self, x, y, s, size=9, rgb=GREY_TXT, align="center", bold=False):
        lay = self.w.create_pango_layout(s)
        fd = Pango.FontDescription.from_string(f"Sans {'Bold ' if bold else ''}{size * 0.75:.1f}")
        lay.set_font_description(fd)
        _ink, logical = lay.get_pixel_extents()
        base = lay.get_baseline() / Pango.SCALE
        if align == "center":
            x -= logical.width / 2
        elif align == "right":
            x -= logical.width
        self.sn.save()
        self.sn.translate(Graphene.Point().init(x, y - base))
        self.sn.append_layout(lay, _rgba((*rgb, 1.0)))
        self.sn.restore()


class _Canvas(Gtk.Widget):
    """Widget dessiné via GSK ; les sous-classes implémentent _draw(painter, w, h)."""

    def __init__(self):
        super().__init__()

    def set_content_width(self, w):
        self.set_size_request(w, self.get_size_request()[1])

    def set_content_height(self, h):
        self.set_size_request(self.get_size_request()[0], h)

    def do_snapshot(self, snapshot):
        self._draw(None, Painter(self, snapshot), self.get_width(), self.get_height())


def _text(cr, x, y, s, size=9, rgb=GREY_TXT, align="center", bold=False):
    cr.text(x, y, s, size, rgb, align, bold)


class _Control(_Canvas):
    """Base : valeur bornée, glisser vertical, molette, double-clic = valeur par défaut."""

    def __init__(self, lo, hi, value, step, default, sensitivity):
        super().__init__()
        self.lo, self.hi, self.step = lo, hi, step
        self.log = False  # échelle logarithmique (fréquences)
        self.default = lo if default is None else default
        self.value = value
        self.sensitivity = sensitivity
        self.on_change = None
        self._start = 0.0
        self._target = value
        self._tick = None
        self.dragging = False
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag)
        drag.connect("drag-end", lambda *_: setattr(self, "dragging", False))
        self.add_controller(drag)
        sc = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        sc.connect("scroll", lambda c, dx, dy: (self._scroll(dy), True)[1])
        self.add_controller(sc)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda g, n, x, y: n == 2 and self.set_value(self.default, True))
        self.add_controller(click)

    def norm(self, v):
        """Position 0..1 de la valeur v sur la course du contrôle."""
        if self.log:
            n = math.log(max(v, self.lo) / self.lo) / math.log(self.hi / self.lo)
        else:
            n = (v - self.lo) / (self.hi - self.lo)
        return min(1.0, max(0.0, n))

    def denorm(self, n):
        n = min(1.0, max(0.0, n))
        return self.lo * (self.hi / self.lo) ** n if self.log else self.lo + n * (self.hi - self.lo)

    def _scroll(self, dy):
        if self.log:
            self.set_value(self.denorm(self.norm(self.value) - dy / 60), True)
        else:
            self.set_value(self.value - dy * self.step, True)

    def _drag_begin(self, g, x, y):
        self.dragging = True
        self._stop_anim()
        self._start = self.value

    def _stop_anim(self):
        if self._tick is not None:
            self.remove_tick_callback(self._tick)
            self._tick = None

    def animate_to(self, v):
        """Suit une valeur venant du matériel en glissant en douceur (comme Control Center)."""
        if self.dragging:
            return
        self._target = min(self.hi, max(self.lo, v))
        if self._tick is None and self._target != self.value:
            if not self.get_mapped():
                self.value = self._target
                self.queue_draw()
                return
            self._tick = self.add_tick_callback(self._anim)

    def _anim(self, widget, clock):
        n, nt = self.norm(self.value), self.norm(self._target)
        if abs(nt - n) < 0.002:
            self.value, self._tick = self._target, None
            self.queue_draw()
            return False
        self.value = self.denorm(n + (nt - n) * 0.35)
        self.queue_draw()
        return True

    def _drag(self, g, dx, dy):
        self.set_value(self.denorm(self.norm(self._start) - dy / self.sensitivity), True)

    def set_value(self, v, user=False):
        v = min(self.hi, max(self.lo, round(round(v / self.step) * self.step, 6)))
        self._stop_anim()
        self._target = v
        if v == self.value and user:
            return
        self.value = v
        self.queue_draw()
        if user and self.on_change:
            self.on_change(v)

    def get_value(self):
        return self.value


class Knob(_Control):
    """Potard noir à couronne de graduations, arc de valeur vert citron."""

    def __init__(self, lo, hi, value=0.0, size=64, lab_lo="", lab_hi="", fmt="{:.1f} dB", step=0.5,
                 default=None, center_value=False, arc=False):
        super().__init__(lo, hi, value, step, default, 220)
        self.size, self.lab_lo, self.lab_hi, self.fmt = size, lab_lo, lab_hi, fmt
        self.center_value, self.arc = center_value, arc
        self.set_content_width(size + 16)
        self.set_content_height(size + (16 if center_value else 26))

    def _draw(self, area, cr, w, h):
        cx, cy = w / 2, self.size / 2 + 4
        r = self.size * 0.33
        a0, sweep = 0.75 * math.pi, 1.5 * math.pi
        frac = self.norm(self.value)
        if self.arc:  # anneau vert citron (bouton Maximizer)
            cr.set_source_rgb(0.12, 0.12, 0.12)
            cr.set_line_width(5)
            cr.arc(cx, cy, r * 1.12, a0, a0 + sweep)
            cr.stroke()
            if frac > 0:
                cr.set_source_rgb(*LIME)
                cr.arc(cx, cy, r * 1.12, a0, a0 + sweep * frac)
                cr.stroke()
        cr.set_line_width(1.2)
        for i in range(25):
            a = a0 + sweep * i / 24
            on = i / 24 <= frac + 1e-9
            cr.set_source_rgb(*(LIME if on else GREY_TXT))
            if self.arc:
                cr.set_source_rgb(*GREY_TXT)
            r1, r2 = r * (1.32 if self.arc else 1.22), r * ((1.52 if i % 6 == 0 else 1.44) if self.arc else
                                                         (1.42 if i % 6 == 0 else 1.34))
            cr.move_to(cx + r1 * math.cos(a), cy + r1 * math.sin(a))
            cr.line_to(cx + r2 * math.cos(a), cy + r2 * math.sin(a))
            cr.stroke()
        g = RadialGradient(cx - r * 0.3, cy - r * 0.4, r * 0.1, cx, cy, r)
        g.add_color_stop_rgb(0, 0.30, 0.30, 0.29)
        g.add_color_stop_rgb(1, 0.05, 0.05, 0.05)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source(g)
        cr.fill_preserve()
        cr.set_source_rgb(0, 0, 0)
        cr.set_line_width(2)
        cr.stroke()
        a = a0 + sweep * frac
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(2.2)
        cr.set_line_cap(1)
        cr.move_to(cx + r * 0.35 * math.cos(a), cy + r * 0.35 * math.sin(a))
        cr.line_to(cx + r * 0.88 * math.cos(a), cy + r * 0.88 * math.sin(a))
        cr.stroke()
        by = cy + r * 1.5 + 6
        if self.lab_lo:
            _text(cr, cx - r * 1.05, by, self.lab_lo, 9)
        if self.lab_hi:
            _text(cr, cx + r * 1.05, by, self.lab_hi, 9)
        if self.center_value:
            _text(cr, cx + r * 0.08, cy + 4, self.fmt.format(self.value), 10, (1, 1, 1))
        else:
            _text(cr, cx, h - 3, self.fmt.format(self.value), 9, (0.9, 0.9, 0.9))


class Fader(_Control):
    """Fader vertical : rail noir, échelle en dB, curseur blanc."""

    MARKS = (12, 6, 0, -6, -12, -24, -36, -48, -60)

    def __init__(self, lo=-60.0, hi=12.0, value=0.0, height=280, scale=False):
        super().__init__(lo, hi, value, 0.5, 0.0, height - 30)
        self.scale = scale
        self.set_content_width(46 if scale else 26)
        self.set_content_height(height)
        self.set_vexpand(True)
        click = Gtk.GestureClick()
        click.connect("pressed", self._jump)
        self.add_controller(click)

    def _y(self, v, h):
        top, bot = 12, h - 12
        return bot - self.norm(v) * (bot - top)

    def _jump(self, g, n, x, y):
        if n != 1:
            return
        h = self.get_height()
        cap = self._y(self.value, h)
        if abs(y - cap) > 10:
            top, bot = 12, h - 12
            self.set_value(self.lo + (bot - y) / (bot - top) * (self.hi - self.lo), True)

    def _draw(self, area, cr, w, h):
        x = w - 16 if self.scale else w / 2
        for m in self.MARKS if self.scale else ():
            if self.lo <= m <= self.hi:
                y = self._y(m, h)
                _text(cr, x - 12, y + 3, f"{m:+d}" if m > 0 else str(m), 7.5, align="right")
                cr.set_source_rgb(*GREY_TXT)
                cr.set_line_width(1)
                cr.move_to(x - 9, y)
                cr.line_to(x - 6, y)
                cr.stroke()
        cr.set_source_rgb(0, 0, 0)
        cr.rectangle(x - 1.5, 12, 3, h - 24)
        cr.fill()
        y = self._y(self.value, h)
        cr.set_source_rgb(0.94, 0.94, 0.94)
        _round(cr, x - 10, y - 4, 20, 8, 1.5)
        cr.fill()


class MeterScale(_Canvas):
    """Graduations 0 … -60 dB d'un vu-mètre (statique : redessinées seulement au redimensionnement)."""

    def __init__(self, height=280):
        super().__init__()
        self.set_content_width(22)
        self.set_content_height(height)
        self.set_vexpand(True)

    def _draw(self, area, cr, w, h):
        top, bot = 12, h - 12
        for m in range(0, -61, -6):
            y = bot - (m + 60) / 60 * (bot - top)
            _text(cr, w - 6, y + 3, str(m), 7, align="right")
            cr.set_source_rgb(*GREY_TXT)
            cr.set_line_width(1)
            cr.move_to(w - 4, y)
            cr.line_to(w - 1, y)
            cr.stroke()


class Meter(_Canvas):
    """Vu-mètre mono/stéréo, -60..0 dB, maintien de crête."""

    def __init__(self, channels=1, height=280):
        super().__init__()
        self.n = channels
        self.vals = [-128.0] * channels
        self.peaks = [-128.0] * channels
        self.hold = [0] * channels
        self._drawn = None
        self.set_content_width(7 * channels + 2)
        self.set_content_height(height)
        self.set_vexpand(True)

    def set_levels(self, *db):
        for i, v in enumerate(db[: self.n]):
            # descente douce, montée instantanée
            self.vals[i] = v if v > self.vals[i] else max(v, self.vals[i] - 1.5)
            if v >= self.peaks[i]:
                self.peaks[i], self.hold[i] = v, 25
            elif self.hold[i] > 0:
                self.hold[i] -= 1
            else:
                self.peaks[i] = max(v, self.peaks[i] - 0.8)
        # ne redessiner que si l'affichage change (≈ 1/4 de pixel) : rien à faire dans le silence
        key = tuple(round(max(-61.0, x) * 2) for x in self.vals + self.peaks)
        if key != self._drawn:
            self._drawn = key
            self.queue_draw()

    def _draw(self, area, cr, w, h):
        top, bot = 12, h - 12
        for i in range(self.n):
            x = 1 + i * 7
            cr.set_source_rgb(*TRACK_BG)
            cr.rectangle(x, top, 5, bot - top)
            cr.fill()
            frac = max(0.0, min(1.0, (self.vals[i] + 60) / 60))
            if frac > 0:
                g = LinearGradient(0, bot, 0, top)
                g.add_color_stop_rgb(0, *LIME)
                g.add_color_stop_rgb(0.80, *LIME)
                g.add_color_stop_rgb(0.90, *ORANGE)
                g.add_color_stop_rgb(1.0, *RED)
                cr.set_source(g)
                cr.rectangle(x, bot - frac * (bot - top), 5, frac * (bot - top))
                cr.fill()
            pf = (self.peaks[i] + 60) / 60
            if pf > 0:
                y = bot - min(1, pf) * (bot - top)
                cr.set_source_rgb(*(RED if self.peaks[i] > -0.5 else (0.9, 0.9, 0.9)))
                cr.rectangle(x, y - 1, 5, 2)
                cr.fill()


def _round(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


# --------------------------------------------------------------------------------------------
# Courbe d'EQ (biquads RBJ, mêmes types de filtres que le firmware)
# --------------------------------------------------------------------------------------------

def biquad(ftype: int, f0: float, gain_db: float, q: float, fs: float = 48000.0):
    A = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * min(f0, fs * 0.49) / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2 * max(q, 0.05))
    if ftype == 2:      # Peak
        b = (1 + alpha * A, -2 * cw, 1 - alpha * A); a = (1 + alpha / A, -2 * cw, 1 - alpha / A)
    elif ftype == 0:    # Low shelf
        s = 2 * math.sqrt(A) * alpha
        b = (A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - s))
        a = ((A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - s)
    elif ftype == 1:    # High shelf
        s = 2 * math.sqrt(A) * alpha
        b = (A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - s))
        a = ((A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - s)
    elif ftype == 3:    # Low cut (passe-haut)
        b = ((1 + cw) / 2, -(1 + cw), (1 + cw) / 2); a = (1 + alpha, -2 * cw, 1 - alpha)
    elif ftype == 4:    # High cut (passe-bas)
        b = ((1 - cw) / 2, 1 - cw, (1 - cw) / 2); a = (1 + alpha, -2 * cw, 1 - alpha)
    else:               # Notch
        b = (1, -2 * cw, 1); a = (1 + alpha, -2 * cw, 1 - alpha)
    return b, a


def response_db(bands, f, fs=48000.0):
    z = cmath.exp(-1j * 2 * math.pi * f / fs)
    total = 0.0
    for ftype, f0, g, q in bands:
        b, a = biquad(ftype, f0, g, q, fs)
        num = b[0] + b[1] * z + b[2] * z * z
        den = a[0] + a[1] * z + a[2] * z * z
        total += 20 * math.log10(max(abs(num / den), 1e-9))
    return total


class EqCurve(_Canvas):
    """Courbe de réponse de l'EQ 4 bandes (20 Hz – 20 kHz, ±20 dB comme le ResponseGraph officiel)."""

    def __init__(self, get_bands):
        super().__init__()
        self.get_bands = get_bands
        self.set_size_request(560, 180)
        self.set_hexpand(True)

    def _draw(self, area, cr, w, h):
        cr.set_source_rgb(0x1F / 255, 0x1E / 255, 0x1E / 255)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        def fx(f):
            return (math.log10(f) - math.log10(20)) / 3 * w

        def gy(db):
            return h / 2 - max(-20, min(20, db)) / 20 * (h / 2 - 8)

        cr.set_line_width(1)
        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            cr.set_source_rgb(0.22, 0.22, 0.22)
            cr.move_to(fx(f), 0)
            cr.line_to(fx(f), h)
            cr.stroke()
            _text(cr, fx(f) + 2, h - 3, f"{f // 1000}k" if f >= 1000 else str(f), 8, align="left")
        for db in (-15, -10, -5, 0, 5, 10, 15):
            cr.set_source_rgb(0.3, 0.3, 0.3) if db == 0 else cr.set_source_rgb(0.22, 0.22, 0.22)
            cr.move_to(0, gy(db))
            cr.line_to(w, gy(db))
            cr.stroke()
            _text(cr, 3, gy(db) - 2, f"{db:+d}" if db else "0", 8, align="left")
        bands, gain = self.get_bands()
        pts = [(x, gy(response_db(bands, 20 * 10 ** (3 * x / w)) + gain)) for x in range(0, w + 1, 2)]
        cr.move_to(0, gy(0))
        for p in pts:
            cr.line_to(*p)
        cr.line_to(w, gy(0))
        cr.close_path()
        cr.set_source_rgba(*LIME, 0.12)
        cr.fill()
        cr.move_to(*pts[0])
        for p in pts[1:]:
            cr.line_to(*p)
        cr.set_source_rgba(*LIME, 1)
        cr.set_line_width(2)
        cr.stroke()
        for i, (ft, f0, g, q) in enumerate(bands):
            cr.arc(fx(max(20, min(20000, f0))), gy(response_db(bands, f0) + gain), 6, 0, 2 * math.pi)
            cr.set_source_rgb(*LIME)
            cr.fill()
            _text(cr, fx(max(20, min(20000, f0))), gy(response_db(bands, f0) + gain) + 3, str(i + 1), 8,
                  (0, 0, 0), bold=True)


class HpfIcon(_Canvas):
    """Pictogramme du filtre passe-haut (pente puis plateau), couleur du texte du bouton."""

    def __init__(self, w=22, h=12):
        super().__init__()
        self.set_content_width(w)
        self.set_content_height(h)
        self.set_can_target(False)

    def _draw(self, area, cr, w, h):
        par = self.get_parent()
        on = isinstance(par, Gtk.ToggleButton) and par.get_active()
        cr.set_source_rgb(*(LIME if on else (0.74, 0.74, 0.74)))
        cr.set_line_width(1.6)
        cr.move_to(2, h - 2)
        cr.line_to(w * 0.38, 3)
        cr.line_to(w - 2, 3)
        cr.stroke()
