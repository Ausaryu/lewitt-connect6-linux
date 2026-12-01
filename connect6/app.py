"""Interface graphique (GTK4) de la LEWITT CONNECT 6 — port Linux de Control Center.

Style visuel calqué sur l'application officielle : fond anthracite, accent vert citron (#96be0d),
boutons à contour vert quand actifs, mutes rouges, potards à couronne, faders à curseur blanc.
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
import threading
import time
import traceback

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import audio  # noqa: E402
from . import protocol as P  # noqa: E402
from .device import (  # noqa: E402
    CHANNEL_LABELS, DUCKER_KEY_BITS, EQ_TYPES, GAIN_RANGE, INPUT12_SOURCES, MAXIMIZER_RANGE, INPUTS, LED_BRIGHTNESS,
    LOOPBACKS, MASTER_SLIDER_MAP, MIXER_SOURCES, OUTPUT_LABELS, OUTPUTS, STEREO_CHANNELS, Connect6,
    param_range,
)
from .widgets import EqCurve, Fader, HpfIcon, Knob, Meter, MeterScale  # noqa: E402

APP_ID = "io.github.connect6linux.ControlCenter"

CSS = b"""
window, .c6-root { background-color: #2b2b2b; color: #e6e6e6; }
.c6-top { background-color: #1f1e1e; border-bottom: 2px solid #000; padding: 6px 12px; min-height: 34px; }
.c6-bottom { background-color: #1f1e1e; border-top: 1px solid #000; padding: 5px 12px; }
.c6-brand { font-weight: 800; letter-spacing: 0.08em; color: #ffffff; }
.c6-brand-dev { font-weight: 800; letter-spacing: 0.08em; color: #96be0d; }
.c6-dim { color: #828282; font-size: 0.85em; }
.c6-strip { background-color: #232323; border: 1px solid #000; border-radius: 4px; padding: 6px 4px; }
.c6-strip-alt { background-color: #262626; }
.c6-strip-title { font-weight: 800; font-size: 0.85em; letter-spacing: 0.06em; color: #ffffff; }
.c6-section { font-weight: 800; letter-spacing: 0.14em; color: #828282; font-size: 0.75em; }
.c6-value { font-family: monospace; font-size: 0.8em; color: #bdbdbd; }

button.c6-btn, button.c6-btn:hover, button.c6-btn:active {
  background-image: none; background-color: #342f2f; color: #bdbdbd; border: 2px solid #000;
  border-radius: 4px; box-shadow: none; min-height: 22px; min-width: 0; padding: 0 6px;
  font-weight: 800; font-size: 0.78em; }
button.c6-btn:hover { background-color: #3c3636; }
button.c6-btn:checked { color: #96be0d; border-color: #96be0d; background-color: #2a2b22; }
button.c6-grey { background-color: #515151; color: #f0f0f0; }
button.c6-mute:checked { background-color: #ff0d01; border-color: #000; color: #ffffff; }
button.c6-tab { min-height: 30px; min-width: 70px; font-size: 0.9em; }
button.c6-tab:checked { background-color: #96be0d; color: #111; border-color: #96be0d; }
dropdown.c6-dd > button { background-image: none; background-color: #342f2f; border: 2px solid #000;
  border-radius: 4px; box-shadow: none; color: #e6e6e6; min-height: 22px; font-size: 0.8em; }
popover, popover > contents { background-color: #232323; color: #e6e6e6; }
.c6-grid { background-color: #000; }
.c6-head { background-color: #232222; color: #ffffff; font-weight: 800; font-size: 0.9em;
  letter-spacing: 0.04em; padding: 7px 0; border: 1px solid #000; }
.c6-cell { background-color: #2b2a2a; border: 1px solid #000; padding: 8px 5px; }
.c6-cell-title { color: #e6e6e6; font-size: 0.8em; letter-spacing: 0.04em; margin-bottom: 2px; }
.c6-sep { color: #96be0d; font-weight: 300; font-size: 1.2em; }
.c6-top-label { color: #e6e6e6; font-size: 0.8em; font-weight: 600; }
.c6-field { background-color: #342f2f; border: 2px solid #000; border-radius: 4px; padding: 2px 14px;
  font-size: 0.85em; min-width: 80px; }
.c6-hint { color: #e6e6e6; font-size: 0.85em; }
dropdown.c6-top-dd > button { min-width: 190px; }
.c6-cell dropdown.c6-dd > button { padding: 0 3px; min-width: 0; font-size: 0.74em; }
button.c6-wide { font-weight: 600; font-size: 0.74em; padding: 0 4px; }
button.c6-power { min-width: 22px; padding: 0 3px; }
.c6-maxi { font-weight: 600; font-size: 0.68em; color: #bdbdbd; background-color: #342f2f;
  border: 2px solid #000; border-radius: 4px; padding: 3px 1px; }
button.c6-power:checked { color: #96be0d; border-color: #96be0d; }
button.c6-flat, button.c6-flat:hover, button.c6-flat:checked { background-color: transparent; border-color: transparent; }
button.c6-flat:checked { color: #96be0d; }
"""

FADER_H = 150
PRESET_DIR = os.path.expanduser("~/.config/connect6-linux/presets")


def btn(label=None, icon=None, toggle=True, classes=("c6-btn",), tip=None, child=None):
    b = Gtk.ToggleButton() if toggle else Gtk.Button()
    if child is not None:
        b.set_child(child)
    elif icon and label:
        box = Gtk.Box(spacing=3, halign=Gtk.Align.CENTER)
        box.append(Gtk.Image.new_from_icon_name(icon))
        box.append(Gtk.Label(label=label))
        b.set_child(box)
    elif icon:
        b.set_icon_name(icon)
    else:
        b.set_label(label)
    for c in classes:
        b.add_css_class(c)
    if tip:
        b._hint = tip
    return b


def section(text):
    lab = Gtk.Label(label=text, xalign=0)
    lab.add_css_class("c6-section")
    return lab


def header(text):
    lab = Gtk.Label(label=text, hexpand=True)
    lab.add_css_class("c6-head")
    return lab


class Debouncer:
    """Regroupe les modifications rapides (glissement de fader) en une écriture USB."""

    def __init__(self, win, delay_ms=30):
        self.win, self.delay, self.pending, self.src = win, delay_ms, {}, 0

    def push(self, path, value):
        self.pending[path] = value
        if not self.src:
            self.src = GLib.timeout_add(self.delay, self._flush)

    def _flush(self):
        vals, self.pending, self.src = self.pending, {}, 0
        self.win.write(vals)
        return False


LEVEL_KEYS = {"Input1": "in/input1", "Input2": "in/input2", "AuxIn": "in/aux", "MobileIn": "in/mobile",
              "Out12": "in/out12", "Out34": "in/out34", "Out56": "in/out56", "Out78": "in/out78"}


class Cell(Gtk.Box):
    """Case de la grille, avec son titre (comme les panneaux de Control Center)."""

    def __init__(self, win, title, spacing=6, key=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        self.win = win
        self.add_css_class("c6-cell")
        self.toggles: dict[str, Gtk.ToggleButton] = {}
        t = Gtk.Label(label=title)
        t.add_css_class("c6-cell-title")
        ln = audio.linux_name(key) if key else None
        if ln:
            win.add_hint(t, f"Sous Linux : {ln[0]} audio « {ln[1]} »")
        self.append(t)

    def _toggle(self, label, path, tip=None, icon=None, classes=("c6-btn",), child=None):
        t = btn(label, icon=icon, tip=tip, classes=classes, child=child)
        t.connect("toggled", lambda w: self.win.ui_change(path, w.get_active()))
        self.toggles[path] = t
        self.win.add_hint(t)
        return t

    def sync_toggles(self, dev):
        for path, w in self.toggles.items():
            w.set_active(bool(dev.get(path)))


class ChannelStrip(Cell):
    """Voie du mixeur : entrée micro/instrument ou voie stéréo (Aux, Mobile, Out x/y)."""

    def __init__(self, win: "MainWindow", ch: str):
        super().__init__(win, CHANNEL_LABELS[ch].upper(), key=ch)
        self.ch, self.is_input = ch, ch in INPUTS
        if self.is_input:
            auto = btn("AUTO SETUP", toggle=False, classes=("c6-btn", "c6-wide"),
                       tip="Autosetup : assistant pas encore porté sous Linux")
            auto.set_sensitive(False)
            self.append(auto)
            self.gain = Knob(*GAIN_RANGE, size=66, lab_lo="-6 dB", lab_hi="72 dB", fmt="{:.0f}", step=0.5,
                             default=0.0, center_value=True)
            self.gain.set_halign(Gtk.Align.CENTER)
            self.gain.on_change = lambda v: win.ui_change(f"Main.{ch}.Volume", v)
            win.add_hint(self.gain, "Gain d'entrée (-6 … 72 dB) ; double-clic : 0 dB")
            self.append(self.gain)
            row = Gtk.Box(spacing=4, homogeneous=True)
            row.append(self._toggle("48V", f"Main.{ch}.PhantomPower", "Alimentation fantôme 48 V"))
            row.append(self._toggle(None, f"Main.{ch}.HighPassFilter", "Filtre passe-haut (coupe les grondements)",
                                    child=HpfIcon()))
            row.append(self._toggle("Ø", f"Main.{ch}.PhaseFlip", "Inversion de phase"))
            self.append(row)
            self.append(Gtk.Separator())
            for block in ("Expander", "Compressor", "Equalizer"):
                self.append(self._dsp(block))
            self.append(Gtk.Separator())
        else:
            self.append(self._dsp("Ducker"))

        lo, hi = param_range(f"Main.{ch}.FaderMixA")[:2]
        mid = Gtk.Box(spacing=2, halign=Gtk.Align.CENTER, vexpand=True)
        self.fa = Fader(lo, hi, height=FADER_H)
        self.fb = Fader(lo, hi, height=FADER_H)
        self.meter = Meter(1 if self.is_input else 2, FADER_H)
        for w, mix in ((self.fa, "A"), (MeterScale(FADER_H), None), (self.meter, None), (self.fb, "B")):
            mid.append(w)
            if mix:
                w.on_change = lambda v, m=mix: self._fader(m, v)
                win.add_hint(w, f"Niveau de {CHANNEL_LABELS[ch]} dans le Mix {mix} ({lo:g} … {hi:+g} dB)")
        self.append(mid)
        row = Gtk.Box(spacing=4, homogeneous=True)
        row.append(self._toggle("A", f"Main.{ch}.MixAMute", "Couper cette voie dans le Mix A",
                                classes=("c6-btn", "c6-mute")))
        self.link = self._toggle(None, f"Main.{ch}.MixABLinked", "Lier les faders Mix A et Mix B",
                                 icon="insert-link-symbolic", classes=("c6-btn", "c6-flat"))
        row.append(self.link)
        row.append(self._toggle("B", f"Main.{ch}.MixBMute", "Couper cette voie dans le Mix B",
                                classes=("c6-btn", "c6-mute")))
        self.append(row)

    def _dsp(self, block):
        box = Gtk.Box(spacing=3)
        path = f"Main.{self.ch}.{block}.Active"
        box.append(self._toggle(None, path, f"Activer / couper le {block.lower()}", icon="system-shutdown-symbolic",
                                classes=("c6-btn", "c6-power")))
        g = btn(block.upper(), toggle=False, classes=("c6-btn", "c6-wide"), tip=f"Ouvrir les réglages {block}")
        g.set_hexpand(True)
        g.connect("clicked", lambda *_: DspDialog(self.win, self.ch, block).present())
        self.win.add_hint(g)
        box.append(g)
        return box

    def _fader(self, mix, v):
        self.win.ui_change(f"Main.{self.ch}.FaderMix{mix}", v)
        if self.link.get_active() and not self.win.syncing:
            other = self.fb if mix == "A" else self.fa
            other.set_value(v)
            self.win.ui_change(f"Main.{self.ch}.FaderMix{'B' if mix == 'A' else 'A'}", v)

    def sync(self, dev: Connect6):
        self.sync_toggles(dev)
        if self.is_input:
            self.gain.animate_to(dev.get(f"Main.{self.ch}.Volume"))
        self.fa.animate_to(dev.get(f"Main.{self.ch}.FaderMixA"))
        self.fb.animate_to(dev.get(f"Main.{self.ch}.FaderMixB"))

    def levels(self, lv: dict):
        k = LEVEL_KEYS[self.ch]
        if self.is_input:
            self.meter.set_levels(lv[k] / 256)
        else:
            self.meter.set_levels(lv[k + "/L"] / 256, lv[k + "/R"] / 256)


class OutputStrip(Cell):
    """Sortie ou loopback : source (menu), vu-mètre stéréo + fader de volume, mute."""

    LV = {"Speakers": "out/speakers", "Headphone1": "out/headphone1", "Headphone2": "out/headphone2",
          "MobileOut": "out/mobile", "Loopback": "loopback/1", "Loopback2": "loopback/2", "Loopback3": "loopback/3"}

    def __init__(self, win, name, has_mute):
        super().__init__(win, OUTPUT_LABELS[name].upper(), key=name)
        self.name = name
        self.values = list(MIXER_SOURCES)
        self.src = Gtk.DropDown.new_from_strings([MIXER_SOURCES[k] for k in self.values])
        self.src.add_css_class("c6-dd")
        self.src.connect("notify::selected", self._src)
        self.src._hint = f"Signal envoyé vers {OUTPUT_LABELS[name]}"
        win.add_hint(self.src)
        self.append(self.src)
        mid = Gtk.Box(spacing=2, halign=Gtk.Align.CENTER, vexpand=True)
        self.meter = Meter(2, FADER_H)
        mid.append(MeterScale(FADER_H))
        mid.append(self.meter)
        self.fader = Fader(-60, 0, height=FADER_H)
        self.fader.on_change = lambda v: win.ui_change(f"Main.{name}.Volume", v)
        win.add_hint(self.fader, f"Volume {OUTPUT_LABELS[name]} (-60 … 0 dB)")
        mid.append(self.fader)
        self.append(mid)
        if has_mute:
            self.append(self._toggle("MUTE", f"Main.{name}.Mute", f"Couper {OUTPUT_LABELS[name]}",
                                     classes=("c6-btn", "c6-mute", "c6-wide")))

    def _src(self, w, *_):
        i = w.get_selected()
        if 0 <= i < len(self.values):
            self.win.ui_change(f"Main.{self.name}.Source", self.values[i])

    def sync(self, dev):
        self.sync_toggles(dev)
        s = int(dev.get(f"Main.{self.name}.Source"))
        if s not in self.values:
            self.values.append(s)
            self.src.get_model().append(f"Source {s}")
        self.src.set_selected(self.values.index(s))
        self.fader.animate_to(dev.get(f"Main.{self.name}.Volume"))

    def levels(self, lv):
        k = self.LV[self.name]
        self.meter.set_levels(lv[k + "/L"] / 256, lv[k + "/R"] / 256)


class MixCell(Cell):
    """Master mix : interrupteur + bouton Maximizer (0…10, anneau vert)."""

    def __init__(self, win, mix):
        super().__init__(win, "MIX A" if mix == "MixerA" else "MIX B", spacing=10, key=mix)
        self.mix = mix
        row = Gtk.Box(spacing=3)
        row.append(self._toggle(None, f"Main.{mix}.Maximizer.Enabled", "Activer / couper le maximizer",
                                icon="system-shutdown-symbolic", classes=("c6-btn", "c6-power")))
        lab = Gtk.Label(label="MAXIMIZER", hexpand=True)
        lab.add_css_class("c6-maxi")
        row.append(lab)
        self.append(row)
        self.knob = Knob(*MAXIMIZER_RANGE, size=74, lab_lo="0", lab_hi="10", fmt="{:.1f}", step=0.1, default=0.0,
                         arc=True)
        self.knob.set_halign(Gtk.Align.CENTER)
        self.knob.on_change = lambda v: win.set_maximizer(mix, v)
        win.add_hint(self.knob, "Maximizer : densité / volume perçu du mix (0 = désactivé)")
        self.append(self.knob)

    def sync(self, dev):
        self.sync_toggles(dev)
        self.knob.animate_to(dev.get_maximizer(self.mix))


class DspDialog(Adw.Window):
    """Éditeur d'un bloc DSP (paramètres identiques à Control Center)."""

    # Ordre et libellés des potards de Control Center ; plages : device.DSP_RANGES
    SPECS = {
        "Compressor": [("Threshold", "THRESHOLD"), ("Ratio", "RATIO"), ("Attack", "ATTACK"),
                       ("Release", "RELEASE"), ("Makeup", "MAKEUP")],
        "Expander": [("Threshold", "THRESHOLD"), ("Ratio", "RATIO"), ("Attack", "ATTACK"),
                     ("Release", "RELEASE"), ("Reduction", "RANGE")],
        "Ducker": [("Threshold", "THRESHOLD"), ("GainReduction", "GAIN REDUCTION"),
                   ("Attack", "ATTACK"), ("Release", "RELEASE")],
        "Equalizer": [("Gain", "OUTPUT GAIN")],
    }
    TITLES = {"Compressor": "COMPRESSOR", "Expander": "EXPANDER", "Ducker": "DUCKER", "Equalizer": "EQUALIZER"}

    def __init__(self, win: "MainWindow", ch: str, block: str):
        super().__init__(transient_for=win, modal=False, title=f"{CHANNEL_LABELS[ch]} — {block}")
        self.win, self.ch, self.block = win, ch, block
        self.base = f"Main.{ch}.{block}"
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.add_css_class("c6-root")
        hb = Adw.HeaderBar()
        tl = Gtk.Label()
        tl.set_markup(f"<b>{CHANNEL_LABELS[ch].upper()}</b>  <span foreground='#96be0d'><b>{self.TITLES[block]}</b></span>")
        hb.set_title_widget(tl)
        act = btn(None, icon="system-shutdown-symbolic", tip="Activer")
        act.set_active(bool(win.dev.get(f"{self.base}.Active")))
        act.connect("toggled", lambda w: win.ui_change(f"{self.base}.Active", w.get_active()))
        hb.pack_start(act)
        root.append(hb)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12,
                       margin_start=12, margin_end=12)
        root.append(body)

        if block == "Equalizer":
            self.curve = EqCurve(self._bands)
            body.append(self.curve)
            grid = Gtk.Grid(column_spacing=10, row_spacing=4)
            body.append(grid)
            types = list(EQ_TYPES)
            for b in range(4):
                kb = f"{self.base}.Channel{b + 1}"
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                col.add_css_class("c6-strip")
                en = btn(f"BAND {b + 1}")
                en.set_active(bool(win.dev.get(f"{kb}.Enabled")))
                en.connect("toggled", lambda w, k=kb: self._set(f"{k}.Enabled", w.get_active()))
                col.append(en)
                dd = Gtk.DropDown.new_from_strings([EQ_TYPES[t] for t in types])
                dd.add_css_class("c6-dd")
                cur = int(win.dev.get(f"{kb}.Type"))
                dd.set_selected(types.index(cur) if cur in types else 0)
                dd.connect("notify::selected", lambda w, _p, k=kb: self._set(f"{k}.Type", types[w.get_selected()]))
                col.append(dd)
                knobs = Gtk.Box(spacing=0)
                for key, fmt, lab in (("Frequency", "{:.0f} Hz", "FREQ"), ("Gain", "{:+.1f} dB", "GAIN"),
                                      ("Q", "Q {:.2f}", "Q")):
                    lo, hi, st, _u = param_range(f"{kb}.{key}")
                    kn = Knob(lo, hi, float(win.dev.get(f"{kb}.{key}")), size=40, fmt=fmt, step=st,
                              default={"Gain": 0.0, "Q": 0.71}.get(key))
                    kn.log = key in ("Frequency", "Q")
                    kn.set_tooltip_text(lab)
                    kn.on_change = lambda v, p=f"{kb}.{key}": self._set(p, v)
                    knobs.append(kn)
                col.append(knobs)
                grid.attach(col, b, 0, 1, 1)
        knobrow = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        body.append(knobrow)
        for key, title in self.SPECS[block]:
            path = f"{self.base}.{key}"
            lo, hi, st, unit = param_range(path)
            v = float(win.dev.get(path))
            if key == "GainReduction":
                v = abs(v)  # certains canaux sortent d'usine avec -20 ; l'appli officielle écrit +x dB
            fmt = ("{:.0f}:1" if st >= 1 else "{:.1f}:1") if unit == ":1" else \
                  ("{:.0f} " if st >= 1 else "{:.1f} ") + unit
            kn = Knob(lo, hi, v, size=60, lab_lo=f"{lo:g}", lab_hi=f"{hi:g}", fmt=fmt, step=st)
            kn.log = unit == "ms" and hi / lo >= 100  # temps : course logarithmique, plus précise en bas
            kn.on_change = lambda val, p=path: self._set(p, val)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            lab = Gtk.Label(label=title)
            lab.add_css_class("c6-section")
            col.append(lab)
            col.append(kn)
            knobrow.append(col)
        if block == "Ducker":
            body.append(section("DÉCLENCHÉ PAR"))
            keys = Gtk.Box(spacing=4, homogeneous=True)
            mask = int(win.dev.get(f"{self.base}.DuckerButtons"))
            for src, bit in DUCKER_KEY_BITS:
                b_ = btn(CHANNEL_LABELS[src].upper())
                b_.set_active(bool(mask >> bit & 1))
                b_.connect("toggled", self._key, bit)
                keys.append(b_)
            body.append(keys)
        self.set_content(root)
        self.set_default_size(620 if block == "Equalizer" else 420, -1)

    def _set(self, path, v):
        self.win.ui_change(path, v)
        if hasattr(self, "curve"):
            self.curve.queue_draw()

    def _bands(self):
        d, out = self.win.dev, []
        pend = self.win.deb.pending
        g = lambda p: pend.get(p, d.get(p))  # noqa: E731
        for b in range(1, 5):
            k = f"{self.base}.Channel{b}"
            if g(f"{k}.Enabled"):
                out.append((int(g(f"{k}.Type")), float(g(f"{k}.Frequency")), float(g(f"{k}.Gain")),
                            float(g(f"{k}.Q"))))
        return out, float(g(f"{self.base}.Gain"))

    def _key(self, w, bit):
        path = f"{self.base}.DuckerButtons"
        mask = int(self.win.deb.pending.get(path, self.win.dev.get(path)))
        mask = mask | (1 << bit) if w.get_active() else mask & ~(1 << bit)
        self.win.ui_change(path, mask)


def alsa_rate() -> str:
    for f in glob.glob("/proc/asound/card*/stream0"):
        try:
            txt = open(f).read()
        except OSError:
            continue
        if "CONNECT 6" in txt or "Lewitt" in txt:
            m = re.search(r"Momentary freq = (\d+)", txt)
            return f"{int(m.group(1)) / 1000:g} kHz" if m else "flux audio inactif"
    return "?"


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="CONNECT 6 — Control Center (Linux)")
        self.set_default_size(1480, 880)
        self.dev: Connect6 | None = None
        self.syncing = False
        self.deb = Debouncer(self)
        self.strips: list = []
        self.last_ui = 0.0  # dernière action de l'utilisateur (time.monotonic)
        # La relecture USB ne tourne que fenêtre ouverte et visible : en pause si réduite/cachée,
        # arrêtée à la fermeture. Rien ne tourne quand l'appli est fermée.
        self._stop = threading.Event()
        self._shown = threading.Event()
        self._shown.set()
        self.connect("notify::suspended", self._suspended_changed)
        self.connect("close-request", lambda *_: (self._stop.set(), False)[1])

        self.toast = Adw.ToastOverlay()
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.add_css_class("c6-root")
        self.toast.set_child(root)
        self.set_content(self.toast)

        # barre du haut : marque | PRESET | SAMPLE RATE | infos | réglages
        top = Gtk.WindowHandle()
        bar = Gtk.Box(spacing=10)
        bar.add_css_class("c6-top")
        for text, cls in (("CONTROL CENTER", "c6-brand"), ("|", "c6-sep"), ("CONNECT 6", "c6-brand-dev")):
            lab = Gtk.Label(label=text)
            lab.add_css_class(cls)
            bar.append(lab)
        bar.append(Gtk.Box(hexpand=True))
        bar.append(self._top_label("PRESET:"))
        self.preset_dd = Gtk.DropDown.new_from_strings(["—"])
        self.preset_dd.add_css_class("c6-dd")
        self.preset_dd.add_css_class("c6-top-dd")
        self.preset_dd.connect("notify::selected", self._preset_chosen)
        self.preset_dd._hint = f"Presets Control Center (*.main.preset) du dossier {PRESET_DIR}"
        self.add_hint(self.preset_dd)
        bar.append(self.preset_dd)
        bar.append(self._top_label("SAMPLE RATE:"))
        self.rate = Gtk.Label(label="?")
        self.rate.add_css_class("c6-field")
        self.rate._hint = "Fréquence d'échantillonnage en cours (fixée par PipeWire / ALSA sous Linux)"
        self.add_hint(self.rate)
        bar.append(self.rate)
        info = btn(icon="help-about-symbolic", toggle=False, tip="À propos")
        info.connect("clicked", self._about)
        self.add_hint(info)
        bar.append(info)
        self.settings_btn = Gtk.MenuButton(icon_name="emblem-system-symbolic")
        self.settings_btn.add_css_class("c6-btn")
        self.settings_btn._hint = "Réglages généraux, presets, relecture de l'état"
        self.add_hint(self.settings_btn)
        bar.append(self.settings_btn)
        bar.append(Gtk.WindowControls(side=Gtk.PackType.END))
        top.set_child(bar)
        root.append(top)

        self.stack = Gtk.Stack(vexpand=True)
        root.append(self.stack)
        bottom = Gtk.Box(spacing=16)
        bottom.add_css_class("c6-bottom")
        self.hint_lab = Gtk.Label(xalign=0, hexpand=True, ellipsize=3)
        self.hint_lab.add_css_class("c6-hint")
        bottom.append(self.hint_lab)
        self.audio_lab = Gtk.Label(xalign=1)
        self.audio_lab.add_css_class("c6-dim")
        self.audio_lab._hint = ("Périphériques audio nommés (PipeWire) : connect6-audio status pour le détail, "
                                "./install.sh pour les (ré)installer")
        self.add_hint(self.audio_lab)
        bottom.append(self.audio_lab)
        self.status = Gtk.Label(xalign=1)
        self.status.add_css_class("c6-dim")
        bottom.append(self.status)
        root.append(bottom)
        self._connect()

    def _top_label(self, text):
        lab = Gtk.Label(label=text)
        lab.add_css_class("c6-top-label")
        return lab

    def add_hint(self, w, text=None):
        """Texte d'aide affiché en bas de fenêtre au survol (comme Control Center)."""
        text = text or getattr(w, "_hint", None)
        if not text:
            return
        mc = Gtk.EventControllerMotion()
        mc.connect("enter", lambda *_: self.hint_lab.set_label(text))
        mc.connect("leave", lambda *_: self.hint_lab.set_label(""))
        w.add_controller(mc)

    # -- connexion ------------------------------------------------------------------------
    def _connect(self):
        try:
            self.dev = Connect6()
        except P.DeviceBusy as e:
            return self._status_page("dialog-information-symbolic", "CONNECT 6 déjà utilisée", str(e))
        except P.DeviceAccessError as e:
            return self._status_page("dialog-password-symbolic", "Accès USB refusé", str(e))
        except P.DeviceNotFound as e:
            return self._status_page("audio-card-symbolic", "CONNECT 6 introuvable", str(e) + "\nBranchez la carte.")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._status_page("dialog-error-symbolic", "Erreur de communication", str(e))
        self.fw = " ".join(self.dev.version_strings()[:1])
        self._check_audio()
        self._build()
        self._full_sync()
        self._update_status()
        GLib.timeout_add(1000, self._update_status)
        self._stop = threading.Event()
        threading.Thread(target=self._poller, args=(self.dev, self._stop), daemon=True).start()

    def _update_status(self):
        if self.dev:
            i = self.dev.usb.info
            self.status.set_label(f"S/N {i.get('serial', '?').rstrip('_')}  ·  firmware {self.fw}  ·  USB {i.get('node')}")
            self.rate.set_label(alsa_rate())
        return self.dev is not None

    def _status_page(self, icon, title, desc):
        sp = Adw.StatusPage(icon_name=icon, title=title, description=desc)
        b = Gtk.Button(label="Réessayer", halign=Gtk.Align.CENTER)
        b.add_css_class("pill")
        b.add_css_class("suggested-action")
        b.connect("clicked", lambda *_: (self.stack.remove(sp), self._connect()))
        sp.set_child(b)
        self.stack.add_child(sp)
        self.stack.set_visible_child(sp)
        GLib.timeout_add(2000, self._auto_retry, sp)

    def _auto_retry(self, sp):
        if self.dev is None and P.find_devices() and self.stack.get_visible_child() is sp:
            self.stack.remove(sp)
            self._connect()
        return self.dev is None and self.stack.get_visible_child() is sp

    def _build(self):
        # Grille de 24 colonnes : voies de la 1re rangée = 3 colonnes, cases de la 2e rangée = 2 colonnes
        g = Gtk.Grid(column_homogeneous=True, hexpand=True, vexpand=True)
        g.add_css_class("c6-grid")
        g.attach(header("HARDWARE INPUTS"), 0, 0, 12, 1)
        g.attach(header("SOFTWARE CHANNELS"), 12, 0, 12, 1)
        for i, ch in enumerate(INPUTS + STEREO_CHANNELS):
            s_ = ChannelStrip(self, ch)
            self.strips.append(s_)
            g.attach(s_, i * 3, 1, 3, 3 if ch in INPUTS else 1)
        g.attach(header("MASTER MIXES"), 6, 2, 4, 1)
        g.attach(header("LOOPBACK"), 10, 2, 6, 1)
        g.attach(header("OUTPUTS"), 16, 2, 8, 1)
        col = 6
        for mix in ("MixerA", "MixerB"):
            c = MixCell(self, mix)
            self.strips.append(c)
            g.attach(c, col, 3, 2, 1)
            col += 2
        for name, _v, mute, _m in LOOPBACKS + OUTPUTS:
            c = OutputStrip(self, name, mute is not None)
            self.strips.append(c)
            g.attach(c, col, 3, 2, 1)
            col += 2
        sc = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        sc.set_child(g)
        self.stack.add_child(sc)
        self.stack.set_visible_child(sc)
        self._build_settings()
        self._reload_presets()

    def _build_settings(self):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                      margin_start=10, margin_end=10)
        self.combo: dict[str, tuple[Gtk.DropDown, list[int]]] = {}
        for path, title, enum in (("Main.Input12Source", "Source envoyée sur USB 1/2", INPUT12_SOURCES),
                                  ("Main.MasterSliderMap", "Bouton master de la carte", MASTER_SLIDER_MAP),
                                  ("Main.LEDBrightness", "Luminosité des LED", LED_BRIGHTNESS)):
            box.append(section(title.upper()))
            keys = list(enum)
            dd = Gtk.DropDown.new_from_strings([enum[k] for k in keys])
            dd.add_css_class("c6-dd")
            dd.connect("notify::selected", lambda w, _p, p=path, ks=keys: self.ui_change(p, ks[w.get_selected()]))
            self.combo[path] = (dd, keys)
            box.append(dd)
        self.gtoggles: dict[str, Gtk.ToggleButton] = {}
        for path, label in (("Main.Input12StereoLinked", "INPUT 1/2 STEREO"), ("Main.Input12MonoMix", "INPUT 1/2 MONO MIX")):
            t = btn(label)
            t.connect("toggled", lambda w, p=path: self.ui_change(p, w.get_active()))
            self.gtoggles[path] = t
            box.append(t)
        box.append(Gtk.Separator())
        for label, cb in (("Charger un preset…", self._preset_load), ("Enregistrer un preset…", self._preset_save),
                          ("Ouvrir le dossier des presets", self._preset_dir),
                          ("Relire l'état du matériel", lambda *_: self._full_sync())):
            b_ = Gtk.Button(label=label)
            b_.add_css_class("flat")
            b_.connect("clicked", lambda w, f=cb: (pop.popdown(), f()))
            box.append(b_)
        pop.set_child(box)
        self.settings_btn.set_popover(pop)

    # -- synchronisation ------------------------------------------------------------------
    def _full_sync(self):
        if not self.dev:
            return
        self.syncing = True
        try:
            for path, t in self.gtoggles.items():
                t.set_active(bool(self.dev.get(path)))
            for path, (dd, keys) in self.combo.items():
                v = int(self.dev.get(path))
                if v in keys:
                    dd.set_selected(keys.index(v))
            for s in self.strips:
                s.sync(self.dev)
        finally:
            self.syncing = False

    # Lecture USB dans un fil séparé (une requête prend 4 à 6 ms) pour garder l'IHM fluide :
    # vu-mètres toutes les 40 ms, volumes/gains (settings) toutes les 80 ms, mixer + DSP chaque seconde.
    def _poller(self, dev, stop):
        tick = 0
        while not stop.is_set():
            if not self._shown.is_set():  # fenêtre réduite : aucune requête USB
                self._shown.wait(0.5)
                continue
            t0 = time.monotonic()
            try:
                lv = dev.read_levels().as_dict()
                GLib.idle_add(self._apply_levels, lv)
                tick += 1
                names = ("settings",) if tick % 2 == 0 else ()
                if tick % 25 == 0:
                    names += ("mixer", "dsp")
                if names and not self._user_busy():
                    if any([dev.refresh_struct(n) for n in names]):
                        GLib.idle_add(self._hw_changed)
            except OSError as e:
                GLib.idle_add(self._lost, e)
                return
            stop.wait(max(0.0, 0.04 - (time.monotonic() - t0)))

    def _suspended_changed(self, *_):
        if self.get_property("suspended"):
            self._shown.clear()
        else:
            self._shown.set()
            if self.dev:  # au retour, relire tout ce qui a pu changer sur la carte
                self.last_ui = 0.0
                self._check_audio()
                threading.Thread(target=self._resync, args=(self.dev,), daemon=True).start()

    def _check_audio(self):
        """État des périphériques PipeWire nommés (une fois au lancement et au retour de la fenêtre)."""
        def work():
            st = audio.status()
            GLib.idle_add(self._show_audio, sum(st.values()), len(st))
        threading.Thread(target=work, daemon=True).start()

    def _show_audio(self, ok, total):
        self.audio_lab.set_label(f"PipeWire {ok}/{total}  ·" if ok == total else
                                 f"⚠ PipeWire {ok}/{total} (connect6-audio status)  ·")
        return False

    def _resync(self, dev):
        try:
            if any([dev.refresh_struct(n) for n in ("settings", "mixer", "dsp")]):
                GLib.idle_add(self._hw_changed)
        except OSError as e:
            GLib.idle_add(self._lost, e)

    def _apply_levels(self, lv):
        if self.dev:
            for s_ in self.strips:
                if hasattr(s_, "levels"):
                    s_.levels(lv)
        return False

    def _user_busy(self) -> bool:
        return bool(self.deb.pending) or time.monotonic() - self.last_ui < 0.5

    def _hw_changed(self):
        if self.dev and not self._user_busy():
            self._full_sync()
        return False

    def _lost(self, e):
        if self.dev is None:
            return False
        self._stop.set()
        self.dev = None
        self.toast.add_toast(Adw.Toast(title=f"Connexion perdue : {e}"))
        self.strips.clear()
        for c in list(self.stack):
            self.stack.remove(c)
        self._status_page("audio-card-symbolic", "CONNECT 6 déconnectée", "Rebranchez la carte.")
        return False

    # -- écriture -------------------------------------------------------------------------
    def ui_change(self, path, value):
        if self.syncing or not self.dev:
            return
        self.last_ui = time.monotonic()
        self.deb.push(path, value)

    def write(self, vals: dict):
        if not self.dev:
            return
        try:
            self.dev.set_many(vals)
        except Exception as e:  # noqa: BLE001
            self.toast.add_toast(Adw.Toast(title=f"Écriture refusée : {e}"))
            self.dev.refresh()
            self._full_sync()

    def set_maximizer(self, mix, v):
        if self.syncing or not self.dev:
            return
        self.last_ui = time.monotonic()
        try:
            self.dev.set_maximizer(mix, v)
        except Exception as e:  # noqa: BLE001
            self.toast.add_toast(Adw.Toast(title=f"Écriture refusée : {e}"))

    # -- presets --------------------------------------------------------------------------
    def _file_dialog(self, save):
        d = Gtk.FileDialog(title="Preset Control Center")
        f = Gtk.FileFilter(name="Presets LEWITT (*.main.preset)")
        f.add_pattern("*.preset")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(f)
        d.set_filters(store)
        if save:
            d.set_initial_name("Mon preset.main.preset")
            os.makedirs(PRESET_DIR, exist_ok=True)
        d.set_initial_folder(Gio.File.new_for_path(PRESET_DIR))
        return d

    def _reload_presets(self):
        os.makedirs(PRESET_DIR, exist_ok=True)
        self.preset_files = sorted(glob.glob(os.path.join(PRESET_DIR, "*.main.preset")))
        names = ["—"] + [os.path.basename(f)[: -len(".main.preset")] for f in self.preset_files]
        self.syncing = True
        self.preset_dd.set_model(Gtk.StringList.new(names))
        self.preset_dd.set_selected(0)
        self.syncing = False

    def _preset_chosen(self, dd, *_):
        i = dd.get_selected()
        if self.syncing or not self.dev or i <= 0 or i > len(self.preset_files):
            return
        self._apply_preset_file(self.preset_files[i - 1])

    def _apply_preset_file(self, path):
        try:
            skipped = self.dev.apply_preset(json.load(open(path)))
            self.dev.refresh()
            self._full_sync()
            self.toast.add_toast(Adw.Toast(title="Preset appliqué" + (f" ({len(skipped)} clés ignorées)" if skipped else "")))
        except Exception as e:  # noqa: BLE001
            self.toast.add_toast(Adw.Toast(title=f"Preset invalide : {e}"))

    def _preset_dir(self, *_):
        os.makedirs(PRESET_DIR, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(PRESET_DIR)).launch(self, None, None)

    def _preset_load(self, *_):
        def done(dlg, res):
            try:
                self._apply_preset_file(dlg.open_finish(res).get_path())
            except GLib.Error:
                pass
        self._file_dialog(False).open(self, None, done)

    def _preset_save(self, *_):
        def done(dlg, res):
            try:
                f = dlg.save_finish(res)
                json.dump(self.dev.export_preset(f.get_basename().split(".")[0]), open(f.get_path(), "w"), indent=2)
                self.toast.add_toast(Adw.Toast(title="Preset enregistré"))
                self._reload_presets()
            except GLib.Error:
                pass
        self._file_dialog(True).save(self, None, done)

    def _about(self, *_):
        Adw.AboutDialog(
            application_name="CONNECT 6 Control (Linux)", version="0.3",
            comments="Port Linux non officiel du contrôle de la LEWITT CONNECT 6.\n"
                     "Protocole retrouvé par rétro-ingénierie d'interopérabilité.\n"
                     "Projet indépendant, sans lien avec LEWITT GmbH.",
            license_type=Gtk.License.GPL_3_0,
        ).present(self)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        (self.get_active_window() or MainWindow(self)).present()


def main() -> int:
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
